import { createFixtureClient } from './fixtures.js';

const API_BASE = (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE) || '';
const USE_FIXTURES = typeof import.meta !== 'undefined' && import.meta.env?.VITE_USE_FIXTURES === '1';

export const REQUEST_TIMEOUT_MS = 90_000;

function formatValidationEntry(item) {
  if (typeof item === 'string') return item;
  if (!item || typeof item !== 'object') return String(item ?? '');
  const loc = Array.isArray(item.loc)
    ? item.loc.filter((part) => part !== 'body' && part !== 'query' && part !== 'path')
    : [];
  const field = loc.length ? `${String(loc[loc.length - 1]).replace(/_/g, ' ')}: ` : '';
  const msg = item.msg || item.message || item.detail || 'Invalid value';
  return `${field}${msg}`;
}

export function formatApiError(data, status, rawText = '') {
  const detail = data?.detail ?? data?.error?.message ?? data?.message ?? data;
  if (Array.isArray(detail)) {
    const parts = detail.map(formatValidationEntry).filter(Boolean);
    if (parts.length) return parts.join('; ') + '.';
  }
  if (detail && typeof detail === 'object') {
    if (typeof detail.message === 'string' && detail.message.trim()) return detail.message;
    if (typeof detail.msg === 'string' && detail.msg.trim()) return detail.msg;
    try {
      return JSON.stringify(detail);
    } catch {
      return `Request failed (HTTP ${status}).`;
    }
  }
  if (typeof detail === 'string' && detail.trim()) {
    return detail.trim();
  }
  if (typeof rawText === 'string' && rawText.trim() && !rawText.trim().startsWith('<')) {
    return rawText.trim().slice(0, 240);
  }
  return `Request failed with status ${status}.`;
}

export function mapNetworkError(err) {
  if (err?.name === 'AbortError') {
    return new Error(
      'Request timed out after 90 seconds. Check your connection or retry.'
    );
  }
  if (err instanceof TypeError || /fetch|network|econnrefused/i.test(err?.message || '')) {
    return new Error(
      'Could not reach the server. Make sure the backend is running and try again.'
    );
  }
  return err instanceof Error ? err : new Error(String(err || 'Unexpected error.'));
}

async function request(path, options = {}) {
  const controller = new AbortController();
  const timeoutMs = options.timeoutMs ?? REQUEST_TIMEOUT_MS;
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const externalSignal = options.signal;
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort();
    else externalSignal.addEventListener('abort', () => controller.abort(), { once: true });
  }

  let res;
  try {
    const { timeoutMs: _t, signal: _s, ...fetchOpts } = options;
    res = await fetch(`${API_BASE}${path}`, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...fetchOpts,
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timer);
    throw mapNetworkError(err);
  }
  clearTimeout(timer);

  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const err = new Error(formatApiError(data, res.status, text));
    err.status = res.status;
    throw err;
  }
  return data;
}

const liveApi = {
  getHealth: () => request('/api/health'),
  getRules: () => request('/api/rules'),
  getMemoryStats: () => request('/api/memory/stats'),
  getCase: (caseId) => request(`/api/cases/${caseId}`),
  submitCase: (question, clientRequestId, includeNoMemory = false) =>
    request('/api/cases', {
      method: 'POST',
      body: JSON.stringify({
        question,
        client_request_id: clientRequestId,
        include_no_memory: includeNoMemory,
      }),
    }),
  retryCase: (caseId) => request(`/api/cases/${caseId}/retry`, { method: 'POST' }),
  compareNoMemory: (caseId) => request(`/api/cases/${caseId}/no-memory`, { method: 'POST' }),
  decideCase: (caseId, body) =>
    request(`/api/cases/${caseId}/decide`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  teachCase: (caseId, body) =>
    request(`/api/cases/${caseId}/teach`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getRuleBiography: (caseId) =>
    request(`/api/cases/${caseId}/biography`, {
      method: 'POST',
    }),
};

export const api = USE_FIXTURES ? createFixtureClient() : liveApi;
