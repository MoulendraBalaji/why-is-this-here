export const FIXTURE_RULES = [
  {
    id: 'R1',
    title: '30-second delay before retrying a failed payment',
    question: 'Can I remove the 30-second delay before retrying a payment?',
  },
  {
    id: 'R2',
    title: 'No Friday dispatch to Meridian FinServe (Madhapur)',
    question: 'Can I remove the no Friday dispatch rule for Meridian FinServe?',
  },
  {
    id: 'R3',
    title: 'Second approval required for vendor Annapurna Dairy',
    question: 'Can I remove the second approval for vendor Annapurna Dairy?',
  },
];

const NO_MEMORY_ANSWERS = {
  keep:
    'Removing a 30-second payment retry delay is generally risky unless your payment gateway calls are strictly idempotent. Check webhook latency and gateway retry policies first; if duplicates are impossible, a shorter backoff may be safe.',
  remove:
    'Before removing a day-of-week client dispatch exclusion, confirm with account operations that the client site receives deliveries on Fridays and update SLA schedules accordingly.',
  ask:
    'Dual approvals for a vendor usually guard against high-value invoice errors or fraud. Without knowing the threshold or audit history, confirm with finance before removing.',
};

function attachHindsightTrace(caseObj, extraUsage = []) {
  const payload = caseObj?.payload || {};
  const knots = payload.knots || [];
  const verified = payload.verified || {};
  const reasonSet = new Set(verified.reason_memory_ids || []);
  const expirySet = new Set(verified.expiry_memory_ids || []);
  const contradictionSet = new Set(verified.contradiction_memory_ids || []);

  const ranked = [...knots].sort((a, b) => (b.score || 0) - (a.score || 0));
  const results = ranked.map((k, idx) => {
    const roles = [];
    if (reasonSet.has(k.memory_id)) roles.push('reason');
    if (expirySet.has(k.memory_id)) roles.push('expiry');
    if (contradictionSet.has(k.memory_id)) roles.push('contradiction');
    return {
      rank: idx + 1,
      memory_id: k.memory_id,
      document_id: `tiffinly-${(k.source_id || 'rec').toLowerCase()}`,
      source_id: k.source_id,
      author: k.author,
      context: k.context || 'record',
      occurred_at: k.occurred_at,
      score: k.score ?? 0.9,
      fact: k.summary,
      source_text: k.source_text,
      cited: roles.length > 0,
      citation_roles: roles,
      tags: [],
    };
  });

  const citedCount = results.filter((r) => r.cited).length;
  caseObj.payload = {
    ...payload,
    hindsight: {
      bank_id: 'tiffinly-reasons',
      operation: 'recall',
      budget: 'mid',
      query: caseObj.question,
      latency_ms: 42,
      recalled_count: results.length,
      cited_count: citedCount,
      unavailable_reason: null,
      results,
      usage: [
        ...extraUsage,
        {
          operation: 'recall',
          target: 'bank:tiffinly-reasons',
          detail: `Recalled ${results.length} records from bank 'tiffinly-reasons' (budget=mid, include_chunks=True); cited ${citedCount}.`,
        },
      ],
    },
  };
  return caseObj;
}

function makeKeepCase(id = 'case_fix_keep_01') {
  return attachHindsightTrace({
    id,
    question: FIXTURE_RULES[0].question,
    status: 'completed',
    stage: 'done',
    stalled_step: null,
    error_message: null,
    room_id: 'room-fix-keep-01',
    room_url: 'https://app.band.ai/chats/room-fix-keep-01',
    verdict: 'Keep',
    machine_verdict: 'Keep',
    final_verdict: null,
    no_memory_answer: null,
    decisions: [],
    payload: {
      verified: {
        verdict: 'Keep',
        verdict_withheld_reason: null,
        reason_memory_ids: ['mem-dec-019', 'mem-mail-155'],
        expiry_memory_ids: [],
        contradiction_memory_ids: [],
        rejected_invented_ids: [],
        what_was_found:
          'Added after 147 subscribers were double-charged ₹299 during 22s Razorpay webhook delays; Razorpay still confirms up to 28s during breakfast rush and idempotency v3 was deferred to Q4.',
        what_is_missing: [],
        who_to_ask: ['Priya Nair (Payments Lead)', 'Karthik Reddy (Backend)'],
        fray_at_memory_id: null,
        guardrail_notes: [],
      },
      knots: [
        {
          memory_id: 'mem-inc-204',
          occurred_at: '2025-02-14T08:42:00Z',
          context: 'incident report',
          source_id: 'INC-204',
          author: 'Priya Nair',
          summary: '147 Madhapur subscribers charged twice (2x ₹299) when retry fired before 26s Razorpay webhook settled.',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | INC-204 (2025-02-14) by Priya Nair (Payments Lead): During 08:15 IST breakfast renewal batch, Razorpay UPI Collect confirmations arrived 19-26s after initial HTTP 504 timeout. Our retry job fired after 2 seconds and charged 147 Madhapur subscribers twice (2x ₹299 weekly plan = ₹43,953 extra debits).',
          role: 'incident',
          is_fray_point: false,
          score: 0.98,
        },
        {
          memory_id: 'mem-dec-019',
          occurred_at: '2025-02-15T16:30:00Z',
          context: 'decision note',
          source_id: 'DEC-019',
          author: 'Priya Nair',
          summary: 'Enabled mandatory PAYMENT_RETRY_DELAY_SECONDS=30; verified zero duplicate debits over 48h.',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | DEC-019 (2025-02-15) by Priya Nair: Added mandatory PAYMENT_RETRY_DELAY_SECONDS=30 before any subscription payment retry so slow gateway confirmation webhooks settle before re-attempting debit.',
          role: 'reason',
          is_fray_point: false,
          score: 0.99,
        },
        {
          memory_id: 'mem-mail-155',
          occurred_at: '2026-03-19T12:20:00Z',
          context: 'vendor email',
          source_id: 'MAIL-155',
          author: 'Razorpay Enterprise Support',
          summary: 'Peak 08:00-09:30 IST UPI callback SLA ceiling remains 28s; keep retry backoff >= 30s.',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | MAIL-155 (2026-03-19) from Razorpay Support to Priya Nair: Bank-side UPI mandate callbacks during peak 08:00-09:30 IST continue to have an SLA ceiling of 28 seconds. Keep retry backoff >= 30s unless synchronous idempotency v3 is migrated.',
          role: 'evidence',
          is_fray_point: false,
          score: 0.97,
        },
        {
          memory_id: 'mem-chat-402',
          occurred_at: '2026-07-28T10:15:00Z',
          context: 'chat excerpt',
          source_id: 'CHAT-402',
          author: 'Karthik Reddy',
          summary: 'Idempotency v3 migration pushed to Q4; worker still depends on the 30s retry delay.',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | CHAT-402 (2026-07-28) #eng-billing: Idempotency v3 migration was pushed to Q4 after ONDC work. Current payment worker still relies on the 30s retry delay to avoid double-charging during slow gateway confirmations.',
          role: 'evidence',
          is_fray_point: false,
          score: 1.0,
        },
      ],
      transcript: [
        { speaker: 'Intake', content: 'New case opened: "Can I remove the 30-second delay before retrying a payment?"' },
        { speaker: 'Historian', content: 'Recalled 4 records (INC-204, DEC-019, MAIL-155, CHAT-402). Double-billing reason confirmed.' },
        { speaker: 'Challenger', content: 'Verdict: Keep. Peak callback latency is still 28s and idempotency v3 was deferred.' },
      ],
      suggestions: [],
    },
  });
}

function makeRemoveCase(id = 'case_fix_remove_02') {
  return attachHindsightTrace({
    id,
    question: FIXTURE_RULES[1].question,
    status: 'completed',
    stage: 'done',
    stalled_step: null,
    error_message: null,
    room_id: 'room-fix-remove-02',
    room_url: 'https://app.band.ai/chats/room-fix-remove-02',
    verdict: 'Safe to remove',
    machine_verdict: 'Safe to remove',
    final_verdict: null,
    no_memory_answer: null,
    decisions: [],
    payload: {
      verified: {
        verdict: 'Safe to remove',
        verdict_withheld_reason: null,
        reason_memory_ids: ['mem-dec-034'],
        expiry_memory_ids: ['mem-mail-189', 'mem-dec-112'],
        contradiction_memory_ids: [],
        rejected_invented_ids: [],
        what_was_found:
          'Created when Meridian Tower-B receiving desk closed Fridays (₹18,400 spoilage in INC-112). Later email MAIL-189 and trial DEC-112 confirm Friday desk is now permanently staffed.',
        what_is_missing: [],
        who_to_ask: ['Meera Krishnan (Dispatch Lead)'],
        fray_at_memory_id: 'mem-mail-189',
        guardrail_notes: [],
      },
      knots: [
        {
          memory_id: 'mem-mail-041',
          occurred_at: '2025-04-04T14:00:00Z',
          context: 'vendor email',
          source_id: 'MAIL-041',
          author: 'Suresh Babu',
          summary: 'Meridian Tower-B receiving desk closed every Friday under hybrid schedule.',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | MAIL-041 (2025-04-04) from Suresh Babu (Meridian FinServe, Madhapur): Hi Tiffinly Ops, our Tower-B receiving desk is closed every Friday due to hybrid work schedule.',
          role: 'origin',
          is_fray_point: false,
          score: 0.96,
        },
        {
          memory_id: 'mem-inc-112',
          occurred_at: '2025-04-11T17:30:00Z',
          context: 'incident report',
          source_id: 'INC-112',
          author: 'Meera Krishnan',
          summary: '64 lunch boxes left at main gate in 38C heat and spoiled (₹18,400 write-off).',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | INC-112 (2025-04-11) by Meera Krishnan (Dispatch Lead): Rider delivered 64 corporate lunch boxes to Meridian FinServe Madhapur on Friday; receiving desk was locked. Write-off: ₹18,400.',
          role: 'incident',
          is_fray_point: false,
          score: 0.97,
        },
        {
          memory_id: 'mem-dec-034',
          occurred_at: '2025-04-14T09:30:00Z',
          context: 'decision note',
          source_id: 'DEC-034',
          author: 'Meera Krishnan',
          summary: 'Enabled skip_friday_dispatch=true for Meridian FinServe (ACCT-CORP-17).',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | DEC-034 (2025-04-14) by Meera Krishnan: Enabled skip_friday_dispatch=true for corporate client Meridian FinServe because their Madhapur receiving desk is closed on Fridays.',
          role: 'reason',
          is_fray_point: false,
          score: 1.0,
        },
        {
          memory_id: 'mem-mail-189',
          occurred_at: '2026-06-08T10:12:00Z',
          context: 'vendor email',
          source_id: 'MAIL-189',
          author: 'Suresh Babu',
          summary: 'Meridian moved to 5-day RTO; Tower-B receiving desk now staffed Fridays 08:00-17:00 IST.',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | MAIL-189 (2026-06-08) from Suresh Babu (Meridian FinServe, Madhapur): Meridian moved to 5-day return-to-office effective June 15, 2026. Tower-B receiving desk is now open and staffed every Friday 08:00 to 17:00 IST.',
          role: 'expiry',
          is_fray_point: true,
          score: 0.98,
        },
        {
          memory_id: 'mem-dec-112',
          occurred_at: '2026-06-19T15:00:00Z',
          context: 'decision note',
          source_id: 'DEC-112',
          author: 'Meera Krishnan',
          summary: 'Supervised Friday trial drop of 70 tiffins signed at 11:42 IST; constraint ended.',
          source_text:
            'SYNTHETIC TIFFINLY RECORD | DEC-112 (2026-06-19) by Meera Krishnan: Completed supervised Friday trial drop of 70 tiffins at Meridian FinServe Tower-B; signed receipt confirmed at 11:42 IST. The closed-desk constraint no longer applies.',
          role: 'expiry',
          is_fray_point: false,
          score: 0.99,
        },
      ],
      transcript: [
        { speaker: 'Intake', content: 'New case opened: "Can I remove the no Friday dispatch rule for Meridian FinServe?"' },
        { speaker: 'Historian', content: 'Recalled DEC-034 (desk closed) and later MAIL-189 / DEC-112 (desk reopened Fridays).' },
        { speaker: 'Challenger', content: 'Verdict: Safe to remove. Both original reason and later expiry confirmed; human sign-off required.' },
      ],
      suggestions: [],
    },
  });
}

function makeAskCase(id = 'case_fix_ask_03') {
  return attachHindsightTrace({
    id,
    question: FIXTURE_RULES[2].question,
    status: 'completed',
    stage: 'done',
    stalled_step: null,
    error_message: null,
    room_id: 'room-fix-ask-03',
    room_url: 'https://app.band.ai/chats/room-fix-ask-03',
    verdict: 'Ask someone',
    machine_verdict: 'Ask someone',
    final_verdict: null,
    no_memory_answer: null,
    decisions: [],
    payload: {
      verified: {
        verdict: 'Ask someone',
        verdict_withheld_reason: null,
        reason_memory_ids: [],
        expiry_memory_ids: [],
        contradiction_memory_ids: [],
        rejected_invented_ids: [],
        what_was_found: 'No relevant company history was found for Annapurna Dairy second approval.',
        what_is_missing: [
          'Why second approval was added for Annapurna Dairy',
          'Invoice threshold or audit trigger that still applies',
        ],
        who_to_ask: ['Finance Operations', 'Priya Nair'],
        fray_at_memory_id: null,
        guardrail_notes: ['No history never means safe.'],
      },
      knots: [],
      transcript: [
        { speaker: 'Intake', content: 'New case opened: "Can I remove the second approval for vendor Annapurna Dairy?"' },
        { speaker: 'Historian', content: 'Searched Hindsight; found zero matching records for Annapurna Dairy.' },
        { speaker: 'Challenger', content: 'Verdict: Ask someone. Missing recorded reason; invite human to teach.' },
      ],
      suggestions: FIXTURE_RULES,
    },
  });
}

function makeStalledCase(id = 'case_fix_stalled_04') {
  return {
    id,
    question: 'Can I remove the 30-second delay before retrying a payment?',
    status: 'stalled',
    stage: 'challenging',
    stalled_step: 'Challenger',
    error_message: 'Band room stalled at Challenger after 30s. Ensure the Challenger agent worker is online and retry.',
    room_id: 'room-fix-stall-04',
    room_url: 'https://app.band.ai/chats/room-fix-stall-04',
    verdict: 'Ask someone',
    machine_verdict: 'Ask someone',
    final_verdict: null,
    no_memory_answer: null,
    decisions: [],
    payload: {
      verified: {
        verdict: 'Ask someone',
        what_was_found: 'Band room stalled at Challenger after 30s.',
        what_is_missing: ['Challenger response inside Band room'],
        who_to_ask: ['Operator running Band agents'],
        guardrail_notes: ['Band handoff stalled at Challenger.'],
      },
      knots: [],
      transcript: [
        { speaker: 'Intake', content: 'New case opened.' },
        { speaker: 'Historian', content: 'Recalled 4 records and handed off to @Challenger.' },
      ],
      suggestions: [],
    },
  };
}

function makeErrorCase(id = 'case_fix_err_05') {
  return {
    id,
    question: 'Can I remove the midnight pause cutoff?',
    status: 'error',
    stage: 'recalling',
    stalled_step: null,
    error_message: `Internal evaluation error on case ${id}. Please retry or check server logs for details.`,
    room_id: null,
    room_url: null,
    verdict: 'Ask someone',
    machine_verdict: 'Ask someone',
    final_verdict: null,
    no_memory_answer: null,
    decisions: [],
    payload: {
      verified: {
        verdict: 'Ask someone',
        what_was_found: `Internal evaluation error on case ${id}. Please retry or check server logs for details.`,
        what_is_missing: ['Completed evaluation'],
        who_to_ask: ['Engineering on-call'],
        guardrail_notes: ['Service errors never yield Safe to remove.'],
      },
      knots: [],
      transcript: [],
      suggestions: FIXTURE_RULES,
    },
  };
}

export function createFixtureClient() {
  const store = new Map();
  const pollSteps = new Map();

  function pickFixtureCase(question) {
    const q = (question || '').toLowerCase();
    if (q.includes('friday') || q.includes('meridian')) return makeRemoveCase();
    if (q.includes('annapurna') || q.includes('second approval')) return makeAskCase();
    if (q.includes('stall')) return makeStalledCase();
    if (q.includes('error')) return makeErrorCase();
    return makeKeepCase();
  }

  return {
    async getHealth() {
      return {
        ok: true,
        hindsight: { ok: true, status: 'up', latency_ms: 42, bank_id: 'tiffinly-reasons' },
        model: { ok: true, status: 'configured', name: 'openai/gpt-oss-120b', latency_ms: 0 },
        band: { ok: true, status: 'configured', mode: 'websocket', latency_ms: 14 },
        band_dispatch_mode: 'websocket',
      };
    },
    async getRules() {
      if (typeof window !== 'undefined' && window.location.search.includes('fixture=offline')) {
        throw new Error('Could not reach the server. Make sure the backend is running and try again.');
      }
      return { rules: FIXTURE_RULES };
    },
    async submitCase(question, _reqId, includeNoMemory = false) {
      const base = pickFixtureCase(question);
      if (includeNoMemory) {
        const key = base.verdict === 'Safe to remove' ? 'remove' : base.verdict === 'Ask someone' ? 'ask' : 'keep';
        base.no_memory_answer = NO_MEMORY_ANSWERS[key];
      }
      store.set(base.id, base);
      pollSteps.set(base.id, 0);
      return {
        ...base,
        status: 'running',
        stage: 'room_opened',
        payload: { knots: [], transcript: [] },
      };
    },
    async getCase(caseId) {
      const base = store.get(caseId);
      if (!base) throw new Error('Case not found');
      const count = (pollSteps.get(caseId) || 0) + 1;
      pollSteps.set(caseId, count);
      if (count === 1) {
        return { ...base, status: 'running', stage: 'recalling', payload: { knots: [], transcript: [] } };
      }
      if (count === 2) {
        return { ...base, status: 'running', stage: 'challenging', payload: { knots: [], transcript: [] } };
      }
      return structuredClone(base);
    },
    async retryCase(caseId) {
      const recovered = makeKeepCase(caseId);
      store.set(caseId, recovered);
      return structuredClone(recovered);
    },
    async compareNoMemory(caseId) {
      const current = store.get(caseId);
      if (!current) throw new Error('Case not found');
      const key =
        current.verdict === 'Safe to remove' ? 'remove' : current.verdict === 'Ask someone' ? 'ask' : 'keep';
      current.no_memory_answer = NO_MEMORY_ANSWERS[key];
      return structuredClone(current);
    },
    async decideCase(caseId, body) {
      const current = store.get(caseId);
      if (!current) throw new Error('Case not found');
      const applied = body.action === 'approve' ? current.machine_verdict : body.override_verdict;
      const dec = {
        id: `dec_fix_${Date.now()}`,
        case_id: caseId,
        actor_name: body.actor_name,
        action: body.action,
        verdict: applied,
        reason: body.reason,
        supersedes_decision_id: body.supersedes_decision_id || null,
        retained_document_id: `doc_${Date.now()}`,
        created_at: new Date().toISOString(),
      };
      current.decisions = [...(current.decisions || []), dec];
      current.final_verdict = applied;
      if (current.payload?.hindsight) {
        current.payload = {
          ...current.payload,
          hindsight: {
            ...current.payload.hindsight,
            usage: [
              ...(current.payload.hindsight.usage || []),
              {
                operation: 'retain',
                target: dec.retained_document_id,
                detail: `Human ${body.action} (${applied}) by ${body.actor_name} retained as decision note.`,
              },
            ],
          },
        };
      }
      return structuredClone(current);
    },
    async teachCase(caseId, body) {
      const prev = store.get(caseId);
      const src = body.source_id || 'DEC-201';
      const taught = attachHindsightTrace(
        {
          id: `case_fix_taught_${Date.now()}`,
          question: prev?.question || FIXTURE_RULES[2].question,
          status: 'completed',
          stage: 'done',
          stalled_step: null,
          error_message: null,
          room_id: 'room-fix-taught',
          room_url: 'https://app.band.ai/chats/room-fix-taught',
          verdict: 'Keep',
          machine_verdict: 'Keep',
          final_verdict: null,
          no_memory_answer: prev?.no_memory_answer || null,
          decisions: [],
          payload: {
            previous_verdict: prev?.verdict || 'Ask someone',
            taught_status: 'indexed',
            taught_source_id: src,
            taught_document_id: `taught-${caseId}`,
            verified: {
              verdict: 'Keep',
              verdict_withheld_reason: null,
              reason_memory_ids: ['mem-taught-1'],
              expiry_memory_ids: [],
              contradiction_memory_ids: [],
              rejected_invented_ids: [],
              what_was_found: `Recorded reason (${src}) shows dual finance sign-off is still required: ${body.reason_text}`,
              what_is_missing: [],
              who_to_ask: [body.actor_name],
              fray_at_memory_id: null,
              guardrail_notes: [],
            },
            knots: [
              {
                memory_id: 'mem-taught-1',
                occurred_at: new Date().toISOString(),
                context: 'decision note',
                source_id: src,
                author: body.actor_name,
                summary: body.reason_text,
                source_text: `TAUGHT REASON | ${src} by ${body.actor_name}: ${body.reason_text}`,
                role: 'reason',
                is_fray_point: false,
                is_newly_taught: true,
                score: 1.0,
              },
            ],
            transcript: [
              { speaker: 'Intake', content: `Re-asked "${prev?.question || FIXTURE_RULES[2].question}"` },
              { speaker: 'Historian', content: `Recalled newly taught ${src} by ${body.actor_name}.` },
              { speaker: 'Challenger', content: 'Verdict: Keep. Recorded reason is active and unchallenged.' },
            ],
            suggestions: [],
          },
        },
        [
          {
            operation: 'retain+poll',
            target: `taught-${caseId}`,
            detail: `Retained ${src} by ${body.actor_name} and confirmed indexed via recall polling before re-run.`,
          },
        ]
      );
      store.set(taught.id, taught);
      return structuredClone(taught);
    },
    async getMemoryStats() {
      const completed = Array.from(store.values()).filter((c) => c.status === 'completed');
      const taughtCount = completed.filter((c) => c.payload?.taught_status).length;
      const decisionsCount = completed.reduce(
        (acc, c) => acc + (Array.isArray(c.decisions) ? c.decisions.length : 0),
        0
      );
      const lastVerdicts = {};
      for (const rule of FIXTURE_RULES) {
        const match = [...completed].reverse().find((c) => c.question === rule.question);
        lastVerdicts[rule.id] = match
          ? match.final_verdict || match.machine_verdict || match.verdict
          : null;
      }
      return {
        scope: 'this session',
        records_seeded: 40,
        reasons_taught: taughtCount,
        decisions_recorded: decisionsCount,
        cases_inspected: completed.length,
        last_verdicts: lastVerdicts,
      };
    },
    async getRuleBiography(caseId) {
      const current = store.get(caseId);
      if (!current) {
        const err = new Error('Case not found');
        err.status = 404;
        throw err;
      }
      const knots = current.payload?.knots || [];
      const text =
        knots.length === 0
          ? 'No dated records were found in Tiffinly memory explaining why this rule exists. Recording a reason will ground future biographies.'
          : current.verdict === 'Safe to remove'
            ? 'This dispatch exception began when Meridian Tower-B closed its receiving desk on Fridays, causing spoilage in INC-112. Later confirmation in MAIL-189 and the Friday trial in DEC-112 show the desk is now staffed, so the original reason has expired.'
            : 'This rule was introduced after 147 subscribers were double-charged during slow Razorpay webhook confirmations (INC-204). Because peak UPI callbacks can still take up to 28 seconds and idempotency v3 was deferred, the original reason still holds.';
      return {
        ok: true,
        empty: false,
        case_id: caseId,
        bank_id: 'tiffinly-reasons',
        text,
        based_on: knots.slice(0, 4).map((k) => ({
          id: k.memory_id,
          source_id: k.source_id,
          text: k.summary,
          context: k.context,
          occurred_at: k.occurred_at,
        })),
        latency_ms: 38,
        label: 'Synthesised by Hindsight, from these records',
        error: null,
      };
    },
  };
}
