import React, { useEffect, useRef, useState } from 'react';
import { api } from './api.js';
import { buildDecisionRecordMarkdown, downloadDecisionRecord } from './decisionRecord.js';
import {
  AlertIcon,
  ArrowLeftIcon,
  CheckCircleIcon,
  ChevronDownIcon,
  CloseIcon,
  CopyIcon,
  ExternalLinkIcon,
  RefreshIcon,
  SearchIcon,
  TagIcon,
  VerdictShape,
} from './icons.jsx';

const STAGES = [
  { key: 'room_opened', label: 'Room opened' },
  { key: 'recalling', label: 'Historian recalling' },
  { key: 'challenging', label: 'Challenger testing' },
];

function StageStepper({ stage }) {
  const idx = Math.max(
    0,
    STAGES.findIndex((s) => s.key === stage)
  );
  return (
    <div className="stage-stepper" role="status" aria-live="polite" aria-label="Evaluation progress">
      <ol className="stage-list">
        {STAGES.map((step, i) => {
          const state = i < idx ? 'done' : i === idx ? 'active' : 'pending';
          return (
            <li key={step.key} className={`stage-step is-${state}`}>
              <span className="stage-marker" aria-hidden="true">
                {state === 'done' ? '✓' : state === 'active' ? <span className="stage-pulse" /> : i + 1}
              </span>
              <span className="stage-label">{step.label}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function SkeletonCord() {
  return (
    <div className="story-columns skeleton-story" aria-hidden="true">
      <div className="cord-column">
        <div className="cord-anchor">
          <span className="cord-anchor-pin" />
          <span>Recalling company memory…</span>
        </div>
        <div className="cord-list">
          {[0, 1].map((n) => (
            <div key={n} className="knot-item">
              <span className="knot-segment" />
              <span className="knot-dot" />
              <div className="knot-skeleton-card">
                <span className="skeleton-line is-short" />
                <span className="skeleton-line" />
              </div>
            </div>
          ))}
        </div>
      </div>
      <div className="verdict-column">
        <div className="verdict-tag-wrap">
          <span className="verdict-tie" />
          <div className="verdict-tag is-skeleton">
            <span className="skeleton-line is-short" />
            <span className="skeleton-line" />
          </div>
        </div>
      </div>
    </div>
  );
}

const ROLE_LABELS = {
  origin: 'Origin',
  incident: 'Incident',
  reason: 'Reason recorded',
  expiry: 'Reason ended',
  contradiction: 'Conflict',
  decision: 'Decision',
};

function formatDate(iso) {
  if (!iso) return 'Undated';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso.slice(0, 10);
  return new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(parsed);
}

function FrayedCordSvg() {
  return (
    <svg className="frayed-cord-svg" width="28" height="44" viewBox="0 0 28 44" fill="none" aria-hidden="true">
      <path d="M14 0v14" stroke="var(--cord)" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M14 14C11 22 6 27 5 40" stroke="var(--cord)" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M14 14C14 23 15 30 13 42" stroke="var(--cord)" strokeWidth="2" strokeLinecap="round" />
      <path d="M14 14C17 22 22 28 23 39" stroke="var(--cord)" strokeWidth="1.6" strokeLinecap="round" />
      <path d="M14 15C18 19 21 21 25 24" stroke="var(--remove)" strokeWidth="1.5" strokeLinecap="round" strokeDasharray="2 3" />
    </svg>
  );
}

const REVIEWER_STORAGE_KEY = 'why_reviewer_name';

function readStoredReviewer() {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      return window.localStorage.getItem(REVIEWER_STORAGE_KEY) || '';
    }
  } catch {
    // Storage disabled or restricted
  }
  return '';
}

function saveStoredReviewer(name) {
  try {
    if (typeof window !== 'undefined' && window.localStorage) {
      window.localStorage.setItem(REVIEWER_STORAGE_KEY, name);
    }
  } catch {
    // Storage disabled or restricted
  }
}

function verdictClass(verdict) {
  if (verdict === 'Keep') return 'verdict-keep';
  if (verdict === 'Safe to remove') return 'verdict-remove';
  return 'verdict-ask';
}

function isNotFoundError(err) {
  return err?.status === 404 || /case .*not found/i.test(err?.message || '');
}

export default function App() {
  const [rules, setRules] = useState([]);
  const [rulesError, setRulesError] = useState('');
  const [rulesLoading, setRulesLoading] = useState(true);
  const [health, setHealth] = useState(null);
  const [healthError, setHealthError] = useState(false);
  const [question, setQuestion] = useState('');
  const [activeCase, setActiveCase] = useState(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');
  const [expandedKnotId, setExpandedKnotId] = useState(null);
  const [copiedId, setCopiedId] = useState('');

  const [compareMemoryOff, setCompareMemoryOff] = useState(false);
  const [comparingLoading, setComparingLoading] = useState(false);

  // Shared reviewer identity (persisted safely in localStorage)
  const [reviewerName, setReviewerName] = useState(readStoredReviewer);

  // Human decision state
  const [decisionReason, setDecisionReason] = useState('');
  const [overrideVerdict, setOverrideVerdict] = useState('Keep');
  const [overrideOpen, setOverrideOpen] = useState(false);
  const [decisionBusy, setDecisionBusy] = useState(false);
  const [decisionSavedNote, setDecisionSavedNote] = useState('');
  const [correctingId, setCorrectingId] = useState(null);

  // Teaching path state
  const [teachReason, setTeachReason] = useState('');
  const [teachSourceId, setTeachSourceId] = useState('');
  const [teachBusy, setTeachBusy] = useState(false);

  // Field-level validation & toast notifications
  const [questionError, setQuestionError] = useState('');
  const [teachError, setTeachError] = useState('');
  const [decisionError, setDecisionError] = useState('');
  const [toasts, setToasts] = useState([]);
  const [showAllHindsight, setShowAllHindsight] = useState(false);
  const [sessionReset, setSessionReset] = useState(false);

  // Task 4: Session memory stats & last verdict badges
  const [memoryStats, setMemoryStats] = useState(null);

  // Task 3: Optional Hindsight reflect narrative biography
  const [biography, setBiography] = useState(null);
  const [bioLoading, setBioLoading] = useState(false);
  const [bioError, setBioError] = useState('');

  const inFlightRef = useRef(false);
  const storyHeadingRef = useRef(null);
  const lastFocusedCaseKeyRef = useRef('');
  const ruleInputRef = useRef(null);
  const reviewerInputRef = useRef(null);
  const teachReasonRef = useRef(null);
  const decisionReasonRef = useRef(null);

  useEffect(() => {
    if (!activeCase || activeCase.status === 'running') return;
    const focusKey = `${activeCase.id}:${activeCase.status}:${activeCase.verdict || ''}`;
    if (lastFocusedCaseKeyRef.current !== focusKey) {
      lastFocusedCaseKeyRef.current = focusKey;
      requestAnimationFrame(() => {
        storyHeadingRef.current?.focus();
      });
    }
  }, [activeCase]);

  function pushToast(message, tone = 'info') {
    const id = `toast_${Date.now()}_${Math.random().toString(16).slice(2, 6)}`;
    setToasts((prev) => [...prev.slice(-2), { id, message, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4500);
  }

  function dismissToast(id) {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }

  function updateReviewerName(val) {
    setReviewerName(val);
    saveStoredReviewer(val);
    if (val.trim()) {
      setTeachError('');
      setDecisionError('');
    }
  }

  function loadHealth() {
    api
      .getHealth()
      .then((res) => {
        setHealth(res);
        setHealthError(false);
      })
      .catch(() => {
        setHealth(null);
        setHealthError(true);
      });
  }

  function loadRules() {
    setRulesLoading(true);
    setRulesError('');
    api
      .getRules()
      .then((res) => setRules(res.rules || []))
      .catch((err) => {
        setRules([]);
        setRulesError(err.message || 'Backend unavailable — could not load rules.');
      })
      .finally(() => setRulesLoading(false));
  }

  function loadMemoryStats() {
    if (typeof api.getMemoryStats !== 'function') return;
    api
      .getMemoryStats()
      .then((res) => setMemoryStats(res || null))
      .catch(() => {
        // Fail soft: keep stats strip neutral without surfacing an error
      });
  }

  function copyId(text) {
    if (!text) return;
    if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
    }
    setCopiedId(text);
    pushToast('Copied ID to clipboard', 'info');
    setTimeout(() => setCopiedId((prev) => (prev === text ? '' : prev)), 1800);
  }

  useEffect(() => {
    loadHealth();
    loadRules();
    loadMemoryStats();
  }, []);

  async function inspectRule(nextQuestion) {
    const q = nextQuestion.trim();
    if (!q) {
      setQuestionError('Enter a rule or setting you are thinking about removing.');
      ruleInputRef.current?.focus();
      return;
    }
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setQuestionError('');
    setTeachError('');
    setDecisionError('');
    setLoading(true);
    setErrorMsg('');
    setExpandedKnotId(null);
    setShowAllHindsight(false);
    setCorrectingId(null);
    setOverrideOpen(false);
    setDecisionSavedNote('');
    setSessionReset(false);
    setBiography(null);
    setBioError('');
    const reqId =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `req_${Date.now()}_${Math.random().toString(16).slice(2)}`;

    let created = false;
    try {
      let result = await api.submitCase(q, reqId, compareMemoryOff);
      created = true;
      setActiveCase(result);
      while (result && result.status === 'running') {
        await new Promise((r) => setTimeout(r, 600));
        result = await api.getCase(result.id);
        setActiveCase(result);
      }
      loadMemoryStats();
    } catch (err) {
      if (created && isNotFoundError(err)) {
        setSessionReset(true);
        pushToast('This session was reset on the host.', 'info');
      } else {
        const msg = err.message || 'Could not inspect this rule. Please retry.';
        setErrorMsg(msg);
        pushToast(msg, 'error');
      }
    } finally {
      setLoading(false);
      inFlightRef.current = false;
    }
  }

  async function handleToggleCompare() {
    const next = !compareMemoryOff;
    if (!next) {
      setCompareMemoryOff(false);
      return;
    }
    setCompareMemoryOff(true);
    if (activeCase && !activeCase.no_memory_answer) {
      setComparingLoading(true);
      try {
        const updated = await api.compareNoMemory(activeCase.id);
        setActiveCase(updated);
      } catch (err) {
        setCompareMemoryOff(false);
        if (isNotFoundError(err)) {
          setSessionReset(true);
          pushToast('This session was reset on the host.', 'info');
        } else {
          pushToast(err.message || 'Could not fetch without-memory comparison.', 'error');
        }
      } finally {
        setComparingLoading(false);
      }
    }
  }

  async function handleRetry() {
    if (!activeCase || loading) return;
    setLoading(true);
    setErrorMsg('');
    setSessionReset(false);
    try {
      let retried = await api.retryCase(activeCase.id);
      setActiveCase(retried);
      while (retried && retried.status === 'running') {
        await new Promise((r) => setTimeout(r, 600));
        retried = await api.getCase(retried.id);
        setActiveCase(retried);
      }
      if (retried.status === 'completed') {
        pushToast('Evaluation completed on retry.', 'success');
      }
    } catch (err) {
      if (isNotFoundError(err)) {
        setSessionReset(true);
        pushToast('This session was reset on the host.', 'info');
      } else {
        pushToast(err.message || 'Retry failed.', 'error');
      }
    } finally {
      setLoading(false);
    }
  }

  async function handleDecision(action) {
    if (!activeCase || decisionBusy) return;
    if (!reviewerName.trim()) {
      setDecisionError('Enter your name in "Reviewing as" first.');
      reviewerInputRef.current?.focus();
      return;
    }
    if (!decisionReason.trim()) {
      setDecisionError('Enter a one-line reason for your decision.');
      decisionReasonRef.current?.focus();
      return;
    }
    setDecisionBusy(true);
    setDecisionError('');
    setDecisionSavedNote('');
    try {
      const updated = await api.decideCase(activeCase.id, {
        actor_name: reviewerName.trim(),
        action,
        reason: decisionReason.trim(),
        override_verdict: action === 'approve' ? null : overrideVerdict,
        supersedes_decision_id: correctingId,
      });
      setActiveCase(updated);
      setDecisionReason('');
      setCorrectingId(null);
      setOverrideOpen(false);
      setDecisionSavedNote('Recorded in Hindsight');
      pushToast('Decision recorded in Hindsight.', 'success');
      loadMemoryStats();
    } catch (err) {
      if (isNotFoundError(err)) {
        setSessionReset(true);
        setDecisionError('This session was reset on the host.');
        pushToast('This session was reset on the host.', 'info');
      } else {
        const msg = err.message || 'Failed to record decision.';
        setDecisionError(msg);
        pushToast(msg, 'error');
      }
    } finally {
      setDecisionBusy(false);
    }
  }

  async function handleTeach(e) {
    e.preventDefault();
    if (!activeCase || teachBusy) return;
    if (!reviewerName.trim()) {
      setTeachError('Enter your name in "Reviewing as" first.');
      reviewerInputRef.current?.focus();
      return;
    }
    if (!teachReason.trim()) {
      setTeachError('Enter the missing reason before submitting.');
      teachReasonRef.current?.focus();
      return;
    }
    setTeachBusy(true);
    setTeachError('');
    setDecisionSavedNote('');
    try {
      const rerun = await api.teachCase(activeCase.id, {
        actor_name: reviewerName.trim(),
        reason_text: teachReason.trim(),
        source_id: teachSourceId.trim() || null,
      });
      setActiveCase(rerun);
      setTeachReason('');
      setTeachSourceId('');
      setExpandedKnotId(null);
      if (rerun?.payload?.taught_status === 'saved_still_indexing') {
        pushToast('Saved in Hindsight — still indexing. Re-check in a moment.', 'info');
      } else {
        pushToast('Reason saved and memory re-checked.', 'success');
      }
      loadMemoryStats();
    } catch (err) {
      if (isNotFoundError(err)) {
        setSessionReset(true);
        setTeachError('This session was reset on the host.');
        pushToast('This session was reset on the host.', 'info');
      } else {
        const msg = err.message || 'Could not retain the taught reason.';
        setTeachError(msg);
        pushToast(msg, 'error');
      }
    } finally {
      setTeachBusy(false);
    }
  }

  function handleDownloadRecord() {
    if (!activeCase) return;
    const res = downloadDecisionRecord(activeCase);
    if (res.ok) {
      pushToast(`Downloaded ${res.filename}`, 'success');
    } else {
      pushToast(res.error || 'Could not download decision record.', 'error');
    }
  }

  async function handleCopyPrComment() {
    if (!activeCase) return;
    const md = buildDecisionRecordMarkdown(activeCase);
    try {
      if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(md);
        pushToast('Copied decision record as PR comment.', 'success');
      } else {
        pushToast('Clipboard unavailable in this browser.', 'error');
      }
    } catch {
      pushToast('Could not copy to clipboard.', 'error');
    }
  }

  async function handleTellStory() {
    if (!activeCase || bioLoading) return;
    setBioLoading(true);
    setBioError('');
    try {
      const res = await api.getRuleBiography(activeCase.id);
      if (res?.ok && res?.text) {
        setBiography(res);
      } else {
        setBiography(null);
        setBioError(res?.error || 'Hindsight returned no narrative for this rule yet.');
      }
    } catch (err) {
      setBiography(null);
      if (isNotFoundError(err)) {
        setSessionReset(true);
        setBioError('This session was reset on the host.');
        pushToast('This session was reset on the host.', 'info');
      } else {
        setBioError(err.message || 'Hindsight story synthesis is unavailable right now.');
      }
    } finally {
      setBioLoading(false);
    }
  }

  const verified = activeCase?.payload?.verified || null;
  const knots = activeCase?.payload?.knots || [];
  const transcript = activeCase?.payload?.transcript || [];
  const suggestions = activeCase?.payload?.suggestions || [];
  const previousVerdict = activeCase?.payload?.previous_verdict || null;
  const taughtStatus = activeCase?.payload?.taught_status || null;
  const taughtSourceId = activeCase?.payload?.taught_source_id || null;
  const hindsightTrace = activeCase?.payload?.hindsight || null;
  const hindsightResults = hindsightTrace?.results || [];
  const hindsightUsage = hindsightTrace?.usage || [];
  const visibleHindsightResults = showAllHindsight ? hindsightResults : hindsightResults.slice(0, 4);
  const frayIndex = knots.findIndex((k) => k.is_fray_point);

  const bandMode = health?.band?.mode || health?.band_dispatch_mode || 'unknown';
  const hindsightUp = Boolean(health?.hindsight?.ok);
  const modelUp = Boolean(health?.model?.ok);
  const bandUp = Boolean(health?.band?.ok);

  const liveStatusText = !activeCase
    ? loading
      ? 'Opening Band room and checking memory.'
      : ''
    : activeCase.status === 'running'
      ? `Evaluation running: stage ${(activeCase.stage || 'room_opened').replace('_', ' ')}.`
      : `Inspection ${activeCase.status}: verdict ${verified?.verdict || activeCase.verdict || 'Ask someone'}.`;

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <div className="sr-only" aria-live="polite">
        {liveStatusText}
      </div>
      <header className="top-bar">
        <div className="brand-block">
          <div className="brand-title-row">
            <span className="brand-emblem" aria-hidden="true">
              <TagIcon size={17} />
            </span>
            <h1 className="brand-title">Why Is This Here?</h1>
            <span className="dataset-badge">Synthetic data: Tiffinly</span>
          </div>
          <p className="brand-pitch">It remembers why, and it notices when why has expired.</p>
        </div>

        <div className="top-controls">
          <div
            className="health-strip"
            aria-label="Service connection status"
            title={
              health
                ? `Hindsight ${health.hindsight?.status || 'down'} (${health.hindsight?.latency_ms ?? '-'} ms) · Model ${health.model?.name || ''} · Band mode: ${bandMode}`
                : 'Checking backend services'
            }
          >
            <span className="health-item">
              <span className={`health-dot ${healthError ? 'is-down' : hindsightUp ? 'is-up' : 'is-warn'}`} aria-hidden="true" />
              <span>Memory</span>
            </span>
            <span className="health-sep" aria-hidden="true">·</span>
            <span className="health-item">
              <span className={`health-dot ${healthError ? 'is-down' : modelUp ? 'is-up' : 'is-warn'}`} aria-hidden="true" />
              <span>Model</span>
            </span>
            <span className="health-sep" aria-hidden="true">·</span>
            <span className="health-item">
              <span className={`health-dot ${healthError ? 'is-down' : bandUp ? 'is-up' : 'is-warn'}`} aria-hidden="true" />
              <span>Band: {healthError ? 'offline' : bandMode}</span>
            </span>
          </div>

          <button
            type="button"
            className={`switch-pill ${compareMemoryOff ? 'is-active' : ''}`}
            aria-pressed={compareMemoryOff}
            onClick={handleToggleCompare}
          >
            <span className="switch-dot" aria-hidden="true" />
            <span>Compare without memory</span>
          </button>

          {activeCase && (
            <button
              type="button"
              className="btn-ghost"
              onClick={() => {
                setActiveCase(null);
                setErrorMsg('');
                setExpandedKnotId(null);
                setSessionReset(false);
                setBiography(null);
                setBioError('');
                loadMemoryStats();
              }}
            >
              <ArrowLeftIcon size={16} />
              <span>Ask another rule</span>
            </button>
          )}
        </div>
      </header>

      {errorMsg && (
        <div className="alert-box" role="alert" style={{ marginTop: '1rem' }}>
          <AlertIcon size={18} />
          <div>{errorMsg}</div>
        </div>
      )}

      {!activeCase ? (
        <main id="main-content" tabIndex={-1} className="screen-ask">
          <div className="ask-intro">
            <h2 className="ask-heading">What are you about to remove?</h2>
            <p className="ask-subtitle">
              Ask before deleting an unfamiliar rule. Historian recalls dated Tiffinly records; Challenger tests if the reason still holds.
            </p>
          </div>

          <form
            className="ask-form"
            onSubmit={(e) => {
              e.preventDefault();
              inspectRule(question);
            }}
          >
            <label htmlFor="rule-input" className="sr-only">
              Rule you are thinking of removing
            </label>
            <input
              ref={ruleInputRef}
              id="rule-input"
              name="question"
              autoComplete="off"
              className={`ask-input ${questionError ? 'is-invalid' : ''}`}
              type="text"
              placeholder="e.g. Can I remove the 30-second delay before retrying a payment?"
              value={question}
              onChange={(e) => {
                setQuestion(e.target.value);
                if (questionError) setQuestionError('');
              }}
              aria-invalid={Boolean(questionError)}
              aria-describedby={questionError ? 'question-error' : undefined}
              disabled={loading}
            />
            <button type="submit" className={`btn-primary ${loading ? 'is-loading' : ''}`} disabled={loading}>
              {loading ? <span className="btn-spinner" aria-hidden="true" /> : <SearchIcon size={17} />}
              <span>{loading ? 'Opening room…' : 'Inspect tag'}</span>
            </button>
          </form>

          {questionError && (
            <p id="question-error" className="field-error" role="alert">
              {questionError}
            </p>
          )}

          {loading && (
            <div className="loading-stage-wrap">
              <StageStepper stage="room_opened" />
            </div>
          )}

          <section className="rail-section" aria-label="Sample rules on inspection tags">
            <div className="rail-header">
              <p className="rail-label">Tiffinly rule tags</p>
              <span className="rail-hint">Select a tag to inspect its history</span>
            </div>
            {rulesError ? (
              <div className="offline-card" role="alert">
                <div className="offline-card-body">
                  <AlertIcon size={20} />
                  <div>
                    <h3 className="offline-title">Backend offline</h3>
                    <p className="offline-text">{rulesError}</p>
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => {
                    loadRules();
                    loadHealth();
                  }}
                  disabled={rulesLoading}
                >
                  {rulesLoading ? <span className="btn-spinner" aria-hidden="true" /> : <RefreshIcon size={16} />}
                  <span>{rulesLoading ? 'Retrying…' : 'Retry connection'}</span>
                </button>
              </div>
            ) : rulesLoading ? (
              <div className="rail-bar" aria-hidden="true">
                {[0, 1, 2].map((n) => (
                  <div key={n} className="hanging-sample is-skeleton">
                    <span className="sample-cord" />
                    <span className="sample-tag-skeleton" />
                  </div>
                ))}
              </div>
            ) : (
              <div className="rail-bar">
                {rules.map((rule) => {
                  const lastVerdict = memoryStats?.last_verdicts?.[rule.id] || null;
                  return (
                    <button
                      key={rule.id}
                      type="button"
                      className="hanging-sample"
                      disabled={loading}
                      onClick={() => {
                        setQuestion(rule.question);
                        inspectRule(rule.question);
                      }}
                    >
                      <span className="sample-cord" aria-hidden="true" />
                      <span className="sample-tag" data-impeccable-ignore="hard-offset-shadow">
                        <span className="sample-tag-top">
                          <span className="tag-grommet" aria-hidden="true" />
                          <span className="sample-code">{rule.id}</span>
                        </span>
                        <span className="sample-title">{rule.title}</span>
                        <span
                          className={`sample-last-verdict ${lastVerdict ? verdictClass(lastVerdict) : 'is-none'}`}
                        >
                          {lastVerdict ? `Last: ${lastVerdict}` : 'Not inspected yet'}
                        </span>
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          <section className="how-it-works-section" aria-label="How Why Is This Here works">
            <div className="rail-header">
              <p className="rail-label">How it works</p>
              <span className="rail-hint">Four steps before removing a rule</span>
            </div>
            <ol className="how-steps-row">
              <li>
                <span className="how-step-num">01</span>
                <strong>Recall</strong>
                <span>Historian pulls dated records from Hindsight.</span>
              </li>
              <li>
                <span className="how-step-num">02</span>
                <strong>Challenge</strong>
                <span>Challenger checks if the reason still holds.</span>
              </li>
              <li>
                <span className="how-step-num">03</span>
                <strong>Decide</strong>
                <span>A named human approves or overrides with a reason.</span>
              </li>
              <li>
                <span className="how-step-num">04</span>
                <strong>Remember</strong>
                <span>The decision is retained so the next answer improves.</span>
              </li>
            </ol>

            <div className="memory-stats-strip" aria-label="Memory statistics for this session">
              <div className="stats-strip-header">
                <span className="stats-strip-label">Memory activity</span>
                <span className="stats-strip-scope">this session</span>
              </div>
              <dl className="stats-grid">
                <div>
                  <dt>Records seeded</dt>
                  <dd>{memoryStats?.records_seeded ?? 0}</dd>
                </div>
                <div>
                  <dt>Reasons taught</dt>
                  <dd>{memoryStats?.reasons_taught ?? 0}</dd>
                </div>
                <div>
                  <dt>Decisions recorded</dt>
                  <dd>{memoryStats?.decisions_recorded ?? 0}</dd>
                </div>
                <div>
                  <dt>Cases inspected</dt>
                  <dd>{memoryStats?.cases_inspected ?? 0}</dd>
                </div>
              </dl>
            </div>
          </section>

          <section className="hindsight-usage-panel" aria-label="How Hindsight memory is used">
            <div className="rail-header">
              <p className="rail-label">How Hindsight powers every check</p>
              <span className="rail-hint">
                Bank: <code>{health?.hindsight?.bank_id || 'tiffinly-reasons'}</code>
              </span>
            </div>
            <ol className="usage-ledger">
              <li>
                <span className="usage-op-chip">recall</span>
                <div>
                  <strong>Evidence &amp; chunk retrieval</strong>
                  <p>
                    Historian calls <code>client.recall(..., include_chunks=True)</code> to fetch dated incidents, emails, and decision notes with relevance scores before reasoning.
                  </p>
                </div>
              </li>
              <li>
                <span className="usage-op-chip">retain + poll</span>
                <div>
                  <strong>Live teaching on missing reasons</strong>
                  <p>
                    When memory returns <em>Ask someone</em>, recording a reason retains a <code>decision note</code> and polls recall until Hindsight indexes it before re-asking.
                  </p>
                </div>
              </li>
              <li>
                <span className="usage-op-chip">retain</span>
                <div>
                  <strong>Human sign-off &amp; superseding audit</strong>
                  <p>
                    Every <em>Approve</em>, <em>Override</em>, or <em>Correct</em> writes a dated decision back to Hindsight so future questions inherit the latest ruling.
                  </p>
                </div>
              </li>
            </ol>
          </section>
        </main>
      ) : (
        <main id="main-content" tabIndex={-1} className="screen-story">
          <div className="story-header">
            <div className="story-header-main">
              <div className="story-meta-row">
                <button
                  type="button"
                  className="case-id-pill"
                  onClick={() => copyId(activeCase.id)}
                  title="Copy case ID"
                >
                  <span>Case {activeCase.id.slice(0, 14)}</span>
                  <CopyIcon size={13} />
                  {copiedId === activeCase.id && <span className="copied-note">Copied</span>}
                </button>
              </div>
              <h2 ref={storyHeadingRef} tabIndex={-1} className="story-question">
                {activeCase.question}
              </h2>
            </div>

            <div className="reviewer-bar">
              <label htmlFor="reviewer-name-input" className="reviewer-label">
                Reviewing as
              </label>
              <input
                ref={reviewerInputRef}
                id="reviewer-name-input"
                name="reviewer_name"
                autoComplete="name"
                className="reviewer-input"
                type="text"
                placeholder="Your name (e.g. Priya Nair)"
                value={reviewerName}
                onChange={(e) => updateReviewerName(e.target.value)}
              />
            </div>
          </div>

          {sessionReset && (
            <div className="alert-box" role="alert" style={{ marginBottom: '1.25rem' }}>
              <AlertIcon size={18} />
              <div className="alert-body">
                <strong>This session was reset on the host</strong>
                <span>
                  Storage on this serverless instance was cleared before your action completed. Re-run the question to inspect it fresh.
                </span>
              </div>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => inspectRule(activeCase.question)}
                disabled={loading}
              >
                <RefreshIcon size={15} />
                <span>Re-run this question</span>
              </button>
            </div>
          )}

          {previousVerdict && taughtStatus === 'saved_still_indexing' && (
            <div className="learning-banner is-indexing" role="status">
              <div className="learning-banner-body">
                <p className="learning-eyebrow">Saved in Hindsight — still indexing</p>
                <p className="learning-text">
                  Record {taughtSourceId || 'note'} was retained, but Hindsight recall is still indexing it. Wait a few seconds and re-check to see the updated verdict.
                </p>
              </div>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => inspectRule(activeCase.question)}
                disabled={loading}
              >
                <RefreshIcon size={15} />
                <span>Re-check now</span>
              </button>
            </div>
          )}

          {previousVerdict && taughtStatus !== 'saved_still_indexing' && (
            <div className="learning-banner is-updated" role="status">
              <div className="learning-banner-body">
                <p className="learning-eyebrow">Memory updated from live teaching</p>
                <div className="learning-transition">
                  <span className={`verdict-chip ${verdictClass(previousVerdict)}`}>{previousVerdict}</span>
                  <span className="learning-arrow" aria-hidden="true">→</span>
                  <span className={`verdict-chip ${verdictClass(verified?.verdict || activeCase.verdict)}`}>
                    {verified?.verdict || activeCase.verdict}
                  </span>
                  {taughtSourceId && <span className="knot-source">{taughtSourceId}</span>}
                </div>
                <p className="learning-text">
                  Newly retained evidence is highlighted on the cord and immediately evaluated by Historian and Challenger.
                </p>
              </div>
            </div>
          )}

          {activeCase.status === 'running' ? (
            <div className="running-case-view">
              <StageStepper stage={activeCase.stage || 'room_opened'} />
              <SkeletonCord />
            </div>
          ) : (
            <>
              {activeCase.status !== 'completed' && (
                <div className="alert-box" role="alert" style={{ marginBottom: '1.5rem' }}>
                  <AlertIcon size={18} />
                  <div className="alert-body">
                    <strong>
                      {activeCase.stalled_step
                        ? `Stalled at ${activeCase.stalled_step}`
                        : 'Evaluation incomplete'}
                    </strong>
                    <span>{activeCase.error_message || 'The agent handoff did not complete.'}</span>
                  </div>
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={handleRetry}
                    disabled={loading}
                  >
                    {loading ? <span className="btn-spinner" aria-hidden="true" /> : <RefreshIcon size={15} />}
                    <span>{loading ? 'Retrying…' : 'Retry handoff'}</span>
                  </button>
                </div>
              )}

              {compareMemoryOff && (
            <section className="compare-strip" aria-label="Memory OFF vs Memory ON comparison">
              <article className="compare-card is-off">
                <p className="panel-eyebrow">Memory OFF · Same model, recall disabled</p>
                {comparingLoading ? (
                  <div className="skeleton-lines" aria-live="polite">
                    <span className="skeleton-line" />
                    <span className="skeleton-line is-short" />
                  </div>
                ) : (
                  <p className="no-memory-text">
                    {activeCase.no_memory_answer || 'No baseline answer generated yet.'}
                  </p>
                )}
              </article>
              <article className="compare-card is-on">
                <p className="panel-eyebrow">Memory ON · Hindsight + Challenger</p>
                <p className="no-memory-text">
                  <strong>{verified?.verdict || 'Pending verdict'}:</strong>{' '}
                  {verified?.verdict_withheld_reason ||
                    verified?.what_was_found ||
                    'Checking Hindsight records.'}
                </p>
              </article>
            </section>
          )}

          <div className="story-columns">
            <section className="cord-column" aria-label="Rule history timeline">
              <div className="cord-stage">
                <div className="cord-anchor">
                  <span className="cord-anchor-pin" aria-hidden="true" />
                  <span>Oldest recorded event at top</span>
                </div>

                {knots.length === 0 ? (
                  <div className="cord-list">
                    <div className="knot-item">
                      <span className="knot-segment" aria-hidden="true" />
                      <span className="knot-dot" aria-hidden="true" />
                      <div className="empty-cord-card">
                        <p className="empty-cord-eyebrow">No relevant records recalled</p>
                        <h3 className="empty-cord-title">Nothing relevant found in company memory</h3>
                        <p className="empty-cord-copy">
                          Hindsight returned no matching history for this rule. When no reason is on file, the safest verdict is Ask someone — or teach the missing reason directly.
                        </p>
                      </div>
                    </div>
                  </div>
                ) : (
                  <ol className="cord-list">
                    {knots.map((knot, idx) => {
                      const expanded = expandedKnotId === knot.memory_id;
                      const frayedHere = frayIndex !== -1 && idx >= frayIndex;
                      const roleLabel = ROLE_LABELS[knot.role] || knot.role || 'Record';
                      return (
                        <li
                          key={knot.memory_id}
                          className={`knot-item ${knot.is_newly_taught ? 'is-newly-taught' : ''}`}
                        >
                          <span
                            className={`knot-segment ${frayedHere ? 'is-frayed' : ''}`}
                            aria-hidden="true"
                          />
                          <span
                            className={`knot-dot role-${knot.role}`}
                            aria-hidden="true"
                          />
                          {knot.is_fray_point && (
                            <div className="fray-strand-anchor" aria-hidden="true">
                              <FrayedCordSvg />
                            </div>
                          )}
                          <button
                            type="button"
                            className={`knot-btn ${knot.is_fray_point ? 'is-fray-node' : ''}`}
                            aria-expanded={expanded}
                            aria-controls={`source-drawer-${knot.memory_id}`}
                            onClick={() =>
                              setExpandedKnotId(expanded ? null : knot.memory_id)
                            }
                          >
                            <div className="knot-top">
                              <div className="knot-meta">
                                <span className="knot-date">{formatDate(knot.occurred_at)}</span>
                                <span className="knot-source">{knot.source_id}</span>
                                <span className={`knot-role-chip role-${knot.role}`}>
                                  {roleLabel}
                                </span>
                                {knot.is_newly_taught && (
                                  <span className="knot-new-badge">Just taught</span>
                                )}
                              </div>
                              <ChevronDownIcon size={16} rotated={expanded} />
                            </div>
                            <p className="knot-summary">{knot.summary}</p>
                            {knot.is_fray_point && (
                              <div className="fray-callout">
                                Cord frays here — later record shows the original reason ended.
                              </div>
                            )}
                            {!knot.is_fray_point && frayedHere && (
                              <div className="fray-callout">Post-expiry confirmation</div>
                            )}
                          </button>

                          <div
                            className={`source-drawer-wrap ${expanded ? 'is-open' : ''}`}
                            inert={!expanded}
                          >
                            <div className="source-drawer-inner">
                              <div
                                id={`source-drawer-${knot.memory_id}`}
                                className="source-drawer"
                                role="region"
                                aria-label={`Source ${knot.source_id}`}
                              >
                                <p className="source-serif">{knot.source_text}</p>
                                <div className="source-details-row">
                                  <span className="source-footnote">
                                    By {knot.author || 'Unknown'} · {knot.context || 'record'}
                                  </span>
                                  <button
                                    type="button"
                                    className="btn-copy-id"
                                    onClick={() => copyId(knot.memory_id)}
                                    title={`Copy memory ID ${knot.memory_id}`}
                                  >
                                    <CopyIcon size={12} />
                                    <span>
                                      {copiedId === knot.memory_id
                                        ? 'Copied'
                                        : `ID ${knot.memory_id.slice(0, 10)}`}
                                    </span>
                                  </button>
                                </div>
                              </div>
                            </div>
                          </div>
                        </li>
                      );
                    })}
                  </ol>
                )}

                <div className="cord-end-cap">
                  <span className={`cord-end-tie ${frayIndex !== -1 ? 'is-frayed' : ''}`} aria-hidden="true" />
                  <span>{frayIndex !== -1 ? 'Cord frayed · tied to inspection tag' : 'Tied to verdict inspection tag'}</span>
                </div>
              </div>

              {/* Band room exchange */}
              <div className="detail-block band-exchange-block">
                <div className="band-header">
                  <h3>Band room exchange</h3>
                  {activeCase.room_url && (
                    <a className="btn-ghost btn-sm" href={activeCase.room_url} target="_blank" rel="noreferrer">
                      <span>Open Band room</span>
                      <ExternalLinkIcon size={13} />
                    </a>
                  )}
                </div>
                {transcript.length === 0 ? (
                  <p className="muted-note">No Band room messages recorded for this run.</p>
                ) : (
                  <ul className="band-log">
                    {transcript.map((item, idx) => (
                      <li key={item.id || idx}>
                        <span className="speaker-tag">{item.speaker}</span>
                        <span>{item.content}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Result-wise Hindsight recall results & usage */}
              <section className="detail-block hindsight-trace-block" aria-label="Hindsight recall results and usage">
                <div className="band-header">
                  <h3>Hindsight results &amp; usage</h3>
                  <div className="hindsight-metrics">
                    <span className="hindsight-metric-chip">
                      Bank {hindsightTrace?.bank_id || health?.hindsight?.bank_id || 'tiffinly-reasons'}
                    </span>
                    <span className="hindsight-metric-chip">
                      Recalled {hindsightTrace?.recalled_count ?? knots.length}
                    </span>
                    <span className="hindsight-metric-chip">
                      Cited {hindsightTrace?.cited_count ?? 0}
                    </span>
                    {hindsightTrace?.latency_ms != null && (
                      <span className="hindsight-metric-chip">{hindsightTrace.latency_ms} ms</span>
                    )}
                  </div>
                </div>

                {hindsightUsage.length > 0 && (
                  <ol className="hindsight-usage-list" aria-label="Hindsight operations on this case">
                    {hindsightUsage.map((u, idx) => (
                      <li key={`${u.operation}-${u.target}-${idx}`}>
                        <span className="usage-op-chip">{u.operation}</span>
                        <span className="usage-detail">{u.detail}</span>
                        <span className="usage-target">{u.target}</span>
                      </li>
                    ))}
                  </ol>
                )}

                {hindsightResults.length === 0 ? (
                  <p className="muted-note">
                    {hindsightTrace?.unavailable_reason
                      ? `Hindsight recall did not complete: ${hindsightTrace.unavailable_reason}`
                      : 'Hindsight returned 0 matching records for this query.'}
                  </p>
                ) : (
                  <>
                    <ol className="hindsight-result-list" aria-label="Records returned by Hindsight">
                      {visibleHindsightResults.map((item) => {
                        const roleTag = item.citation_roles?.length
                          ? item.citation_roles.map((r) => ROLE_LABELS[r] || r).join(', ')
                          : item.cited
                            ? 'Cited'
                            : 'Context only';
                        return (
                          <li
                            key={item.memory_id}
                            className={`hindsight-result-row ${item.cited ? 'is-cited' : ''}`}
                          >
                            <div className="hindsight-result-top">
                              <div className="hindsight-result-meta">
                                <span className="hindsight-rank">#{item.rank}</span>
                                <span className="hindsight-score">
                                  score {Number(item.score || 0).toFixed(2)}
                                </span>
                                <span className="knot-source">{item.source_id}</span>
                                <span className="knot-date">{formatDate(item.occurred_at)}</span>
                              </div>
                              <span className={`hindsight-cite-chip ${item.cited ? 'is-cited' : ''}`}>
                                {item.cited ? `Cited · ${roleTag}` : 'Context only'}
                              </span>
                            </div>
                            <p className="hindsight-fact">{item.fact}</p>
                            <div className="source-details-row">
                              <span className="source-footnote">
                                {item.context || 'record'} · By {item.author || 'Unknown'}
                                {item.document_id ? ` · Doc ${item.document_id}` : ''}
                              </span>
                              <button
                                type="button"
                                className="btn-copy-id"
                                onClick={() => copyId(item.memory_id)}
                                title={`Copy memory ID ${item.memory_id}`}
                              >
                                <CopyIcon size={12} />
                                <span>
                                  {copiedId === item.memory_id
                                    ? 'Copied'
                                    : `ID ${item.memory_id.slice(0, 10)}`}
                                </span>
                              </button>
                            </div>
                          </li>
                        );
                      })}
                    </ol>
                    {hindsightResults.length > 4 && (
                      <div style={{ marginTop: 'var(--space-3)' }}>
                        <button
                          type="button"
                          className="btn-ghost btn-sm"
                          onClick={() => setShowAllHindsight((prev) => !prev)}
                        >
                          {showAllHindsight
                            ? 'Show top 4 Hindsight results'
                            : `Show all ${hindsightResults.length} Hindsight results`}
                        </button>
                      </div>
                    )}
                  </>
                )}
              </section>
            </section>

            <aside className="verdict-column" aria-label="Inspection verdict and sign-off">
              <div className="verdict-sticky">
                {/* Verdict tag tied by cord */}
                <div className="verdict-tag-wrap">
                  <span
                    className={`verdict-tie ${frayIndex !== -1 ? 'is-frayed' : ''}`}
                    aria-hidden="true"
                  />
                  <div className="verdict-tag" data-impeccable-ignore="hard-offset-shadow" key={activeCase.id + (verified?.verdict || '')}>
                    <div className="verdict-header">
                      <span className="tag-grommet" aria-hidden="true" />
                      <span className={`verdict-stamp ${verdictClass(verified?.verdict)}`}>
                        <VerdictShape verdict={verified?.verdict} />
                        <span>
                          {verified?.verdict ? verified.verdict : 'Verdict withheld (rate limit)'}
                        </span>
                      </span>
                    </div>
                    <p className="verdict-summary">
                      {verified?.verdict_withheld_reason ||
                        verified?.what_was_found ||
                        'Inspection completed.'}
                    </p>
                  </div>
                </div>

                {/* Under the tag */}
                <div className="under-tag">
                  <div className="record-action-bar" aria-label="Decision record and story actions">
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      onClick={handleDownloadRecord}
                    >
                      <span>Download decision record</span>
                    </button>
                    <button
                      type="button"
                      className="btn-ghost btn-sm"
                      onClick={handleCopyPrComment}
                    >
                      <CopyIcon size={13} />
                      <span>Copy as PR comment</span>
                    </button>
                    <button
                      type="button"
                      className="btn-ghost btn-sm"
                      disabled={bioLoading}
                      onClick={handleTellStory}
                    >
                      {bioLoading && <span className="btn-spinner" aria-hidden="true" />}
                      <span>{bioLoading ? 'Synthesising…' : 'Tell me the story'}</span>
                    </button>
                  </div>

                  {(biography || bioError) && (
                    <section className="biography-panel" aria-label="Rule biography from Hindsight">
                      <div className="biography-header">
                        <span className="biography-label">
                          {biography?.label || 'Synthesised by Hindsight, from these records'}
                        </span>
                        {biography?.latency_ms != null && (
                          <span className="hindsight-metric-chip">{biography.latency_ms} ms</span>
                        )}
                      </div>
                      {bioError ? (
                        <p className="muted-note" style={{ marginBottom: 0 }}>
                          {bioError}
                        </p>
                      ) : (
                        <>
                          <p className="biography-text">{biography.text}</p>
                          {biography.based_on?.length > 0 && (
                            <div className="biography-sources">
                              {biography.based_on.map((src, idx) => (
                                <span key={src.id || idx} className="knot-source">
                                  {src.source_id || src.context || `Record ${idx + 1}`}
                                </span>
                              ))}
                            </div>
                          )}
                        </>
                      )}
                    </section>
                  )}

                  {verified?.guardrail_notes?.length > 0 && (
                    <div className="alert-box">
                      <AlertIcon size={17} />
                      <div>
                        <strong>Guardrails applied:</strong>
                        <ul className="detail-list">
                          {verified.guardrail_notes.map((note, i) => (
                            <li key={i}>{note}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  )}

                  <div className="detail-block">
                    <h3>What is missing &amp; who to ask</h3>
                    <dl className="facts-dl">
                      <div>
                        <dt>Missing</dt>
                        <dd>
                          {verified?.what_is_missing?.length
                            ? verified.what_is_missing.join('; ')
                            : 'No missing evidence flagged.'}
                        </dd>
                      </div>
                      <div>
                        <dt>Who to ask</dt>
                        <dd>
                          {verified?.who_to_ask?.length
                            ? verified.who_to_ask.join(', ')
                            : 'Rule owner / operations lead'}
                        </dd>
                      </div>
                    </dl>
                  </div>

                  {suggestions.length > 0 && (
                    <div className="detail-block">
                      <h3>Closest known rules</h3>
                      <div className="suggestion-list">
                        {suggestions.map((s) => (
                          <button
                            key={s.id}
                            type="button"
                            className="btn-secondary btn-sm"
                            onClick={() => {
                              setQuestion(s.question);
                              inspectRule(s.question);
                            }}
                          >
                            {s.id}: {s.title}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Teaching path on Ask someone */}
                  {(verified?.verdict === 'Ask someone' || !verified?.verdict) && (
                    <div className="detail-block">
                      <h3>Teach the missing reason</h3>
                      <p className="muted-note">
                        Know why this rule exists? Record it into Hindsight as{' '}
                        <strong>{reviewerName.trim() || 'your reviewer name'}</strong> and immediately re-run the same check.
                      </p>
                      <form className="inline-form" onSubmit={handleTeach}>
                        <label htmlFor="teach-source-input" className="sr-only">
                          Source ID (optional)
                        </label>
                        <input
                          id="teach-source-input"
                          name="source_id"
                          autoComplete="off"
                          spellCheck={false}
                          className="field"
                          type="text"
                          placeholder="Source ID (optional, e.g. DEC-201)"
                          value={teachSourceId}
                          onChange={(e) => setTeachSourceId(e.target.value)}
                          disabled={teachBusy}
                        />
                        <label htmlFor="teach-reason-input" className="sr-only">
                          Missing reason for this rule
                        </label>
                        <textarea
                          ref={teachReasonRef}
                          id="teach-reason-input"
                          name="reason_text"
                          autoComplete="off"
                          className={`field ${teachError ? 'is-invalid' : ''}`}
                          rows={2}
                          placeholder="Why does this rule exist (or why has that reason ended)?"
                          value={teachReason}
                          onChange={(e) => {
                            setTeachReason(e.target.value);
                            if (teachError) setTeachError('');
                          }}
                          aria-invalid={Boolean(teachError)}
                          aria-describedby={teachError ? 'teach-error' : undefined}
                          disabled={teachBusy}
                        />
                        {teachError && (
                          <p id="teach-error" className="field-error" role="alert">
                            {teachError}
                          </p>
                        )}
                        <div>
                          <button type="submit" className="btn-primary" disabled={teachBusy}>
                            {teachBusy && <span className="btn-spinner" aria-hidden="true" />}
                            <span>{teachBusy ? 'Retaining & re-checking…' : 'Record reason & re-ask'}</span>
                          </button>
                        </div>
                      </form>
                    </div>
                  )}

                  {/* Human Approve / Override / Correct */}
                  <div className="detail-block">
                    <div className="signoff-heading-row">
                      <h3>Human sign-off</h3>
                      {decisionSavedNote && (
                        <span className="recorded-badge" role="status">
                          <CheckCircleIcon size={14} />
                          <span>{decisionSavedNote}</span>
                        </span>
                      )}
                    </div>

                    {activeCase.decisions?.length > 0 && (
                      <ol className="decision-ledger" aria-label="Decision ledger">
                        {activeCase.decisions.map((dec) => (
                          <li key={dec.id} className="ledger-entry">
                            <span className="ledger-dot" aria-hidden="true" />
                            <div className="ledger-content">
                              <div className="ledger-top">
                                <strong>{dec.actor_name}</strong>
                                <span className="ledger-action-chip">
                                  {dec.action} → {dec.verdict}
                                </span>
                                {dec.created_at && (
                                  <span className="ledger-date">{formatDate(dec.created_at)}</span>
                                )}
                                <span className="ledger-hindsight-chip">Recorded in Hindsight</span>
                              </div>
                              <p className="ledger-reason">{dec.reason}</p>
                              <div className="ledger-actions">
                                {dec.supersedes_decision_id && (
                                  <span className="muted-inline">
                                    Supersedes {dec.supersedes_decision_id.slice(0, 12)}
                                  </span>
                                )}
                                <button
                                  type="button"
                                  className="btn-ghost btn-sm"
                                  onClick={() => {
                                    setCorrectingId(dec.id);
                                    setOverrideOpen(true);
                                  }}
                                >
                                  Correct
                                </button>
                              </div>
                            </div>
                          </li>
                        ))}
                      </ol>
                    )}

                    <div className="inline-form">
                      <label htmlFor="decision-reason-input" className="sr-only">
                        One-line reason for this decision
                      </label>
                      <input
                        ref={decisionReasonRef}
                        id="decision-reason-input"
                        name="decision_reason"
                        autoComplete="off"
                        className={`field ${decisionError ? 'is-invalid' : ''}`}
                        type="text"
                        placeholder="One-line reason for this decision"
                        value={decisionReason}
                        onChange={(e) => {
                          setDecisionReason(e.target.value);
                          if (decisionError) setDecisionError('');
                        }}
                        aria-invalid={Boolean(decisionError)}
                        aria-describedby={decisionError ? 'decision-error' : undefined}
                        disabled={decisionBusy}
                      />
                      {decisionError && (
                        <p id="decision-error" className="field-error" role="alert">
                          {decisionError}
                        </p>
                      )}

                      {!correctingId ? (
                        <div className="signoff-action-row">
                          <button
                            type="button"
                            className="btn-primary"
                            disabled={decisionBusy}
                            onClick={() => handleDecision('approve')}
                          >
                            {decisionBusy && <span className="btn-spinner" aria-hidden="true" />}
                            <span>{decisionBusy ? 'Saving…' : 'Approve verdict'}</span>
                          </button>
                          <button
                            type="button"
                            className="btn-ghost btn-sm"
                            aria-expanded={overrideOpen}
                            onClick={() => setOverrideOpen((prev) => !prev)}
                          >
                            <ChevronDownIcon size={14} rotated={overrideOpen} />
                            <span>Override</span>
                          </button>
                        </div>
                      ) : (
                        <div className="alert-box">
                          <AlertIcon size={16} />
                          <div>
                            Correcting decision <code>{correctingId.slice(0, 12)}</code>
                          </div>
                        </div>
                      )}

                      {(overrideOpen || correctingId) && (
                        <div className="override-panel">
                          <label className="override-label" htmlFor="override-verdict-select">
                            {correctingId ? 'Corrected verdict' : 'Select override verdict'}
                          </label>
                          <div className="form-row">
                            <select
                              id="override-verdict-select"
                              className="field"
                              value={overrideVerdict}
                              onChange={(e) => setOverrideVerdict(e.target.value)}
                              disabled={decisionBusy}
                            >
                              <option value="Keep">Keep</option>
                              <option value="Safe to remove">Safe to remove</option>
                              <option value="Ask someone">Ask someone</option>
                            </select>
                            {!correctingId ? (
                              <button
                                type="button"
                                className="btn-secondary"
                                disabled={decisionBusy}
                                onClick={() => handleDecision('override')}
                              >
                                {decisionBusy ? 'Saving…' : 'Record override'}
                              </button>
                            ) : (
                              <>
                                <button
                                  type="button"
                                  className="btn-primary"
                                  disabled={decisionBusy}
                                  onClick={() => handleDecision('correct')}
                                >
                                  {decisionBusy ? 'Saving…' : 'Record correction'}
                                </button>
                                <button
                                  type="button"
                                  className="btn-ghost"
                                  onClick={() => {
                                    setCorrectingId(null);
                                    setOverrideOpen(false);
                                  }}
                                >
                                  Cancel
                                </button>
                              </>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            </aside>
          </div>
            </>
          )}
        </main>
      )}

      {toasts.length > 0 && (
        <div className="toast-stack" aria-live="polite" aria-label="Notifications">
          {toasts.map((t) => (
            <div key={t.id} className={`toast-item is-${t.tone}`}>
              <span>{t.message}</span>
              <button
                type="button"
                className="toast-close"
                aria-label="Dismiss notification"
                onClick={() => dismissToast(t.id)}
              >
                <CloseIcon size={14} />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
