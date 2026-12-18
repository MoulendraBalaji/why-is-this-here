import test from 'node:test';
import assert from 'node:assert/strict';
import { REQUEST_TIMEOUT_MS, formatApiError, mapNetworkError } from './api.js';

test('formatApiError flattens FastAPI 422 array without [object Object]', () => {
  const msg = formatApiError(
    {
      detail: [
        { loc: ['body', 'question'], msg: 'String should have at least 3 characters', type: 'string_too_short' },
        { loc: ['body', 'actor_name'], msg: 'Field required', type: 'missing' },
      ],
    },
    422
  );
  assert.doesNotMatch(msg, /\[object Object\]/);
  assert.match(msg, /question: String should have at least 3 characters/);
  assert.match(msg, /actor name: Field required/);
});

test('formatApiError handles nested object detail cleanly', () => {
  const msg = formatApiError({ detail: { message: 'Band room stalled' } }, 502);
  assert.equal(msg, 'Band room stalled');
});

test('mapNetworkError turns AbortError and TypeError into plain language', () => {
  const abortErr = new Error('The operation was aborted');
  abortErr.name = 'AbortError';
  assert.match(mapNetworkError(abortErr).message, /timed out after 90 seconds/i);

  const netErr = new TypeError('Failed to fetch');
  assert.match(mapNetworkError(netErr).message, /Could not reach the server/i);
  assert.equal(REQUEST_TIMEOUT_MS, 90_000);
});
