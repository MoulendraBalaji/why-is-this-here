const API_BASE = import.meta.env.VITE_API_BASE || '';

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = data?.detail || text || `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return data;
}

export const api = {
  getRules: () => request('/api/rules'),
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
};
