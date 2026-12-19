import test from 'node:test';
import assert from 'node:assert/strict';
import { REQUEST_TIMEOUT_MS, formatApiError, mapNetworkError } from './api.js';
import { buildDecisionRecordMarkdown } from './decisionRecord.js';
import { createFixtureClient } from './fixtures.js';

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

test('fixture client covers Keep, Safe to remove, Ask someone, teach, stalled, and error', async () => {
  const fx = createFixtureClient();
  const c1 = await fx.submitCase('Can I remove 30s payment delay?');
  assert.equal(c1.status, 'running');
  assert.equal(c1.stage, 'room_opened');
  await fx.getCase(c1.id);
  await fx.getCase(c1.id);
  const done1 = await fx.getCase(c1.id);
  assert.equal(done1.verdict, 'Keep');

  const c2 = await fx.submitCase('Can I remove Friday dispatch for Meridian?');
  await fx.getCase(c2.id);
  await fx.getCase(c2.id);
  const done2 = await fx.getCase(c2.id);
  assert.equal(done2.verdict, 'Safe to remove');

  const c3 = await fx.submitCase('Can I remove second approval for Annapurna Dairy?');
  await fx.getCase(c3.id);
  await fx.getCase(c3.id);
  const done3 = await fx.getCase(c3.id);
  assert.equal(done3.verdict, 'Ask someone');

  const taught = await fx.teachCase(done3.id, {
    actor_name: 'Priya Nair',
    reason_text: 'Dual finance sign-off required above ₹50,000.',
  });
  assert.equal(taught.verdict, 'Keep');
  assert.equal(taught.payload.previous_verdict, 'Ask someone');

  const bio = await fx.getRuleBiography(done1.id);
  assert.equal(bio.ok, true);
  assert.equal(bio.label, 'Synthesised by Hindsight, from these records');

  const stats = await fx.getMemoryStats();
  assert.equal(stats.scope, 'this session');
  assert.equal(stats.records_seeded, 40);
  assert.equal(stats.last_verdicts.R1, 'Keep');
});

test('buildDecisionRecordMarkdown includes verdict, timeline, and footer', () => {
  const md = buildDecisionRecordMarkdown(
    {
      id: 'case_md_1',
      question: 'Can I remove the 30s delay?',
      machine_verdict: 'Keep',
      final_verdict: 'Keep',
      decisions: [
        {
          id: 'd1',
          actor_name: 'Priya Nair',
          action: 'approve',
          verdict: 'Keep',
          reason: 'Peak SLA still 28s.',
          created_at: '2026-12-19T12:00:00Z',
        },
      ],
      payload: {
        verified: {
          verdict: 'Keep',
          what_was_found: 'Double-charge risk remains active.',
          what_is_missing: [],
          who_to_ask: ['Priya Nair'],
        },
        knots: [
          {
            memory_id: 'm1',
            occurred_at: '2025-02-14T08:42:00Z',
            source_id: 'INC-204',
            role: 'incident',
            author: 'Priya Nair',
            summary: '147 subscribers double-charged.',
          },
        ],
      },
    },
    { generatedAt: '2026-12-19T16:50:00Z' }
  );
  assert.match(md, /# Decision Record:/);
  assert.match(md, /Machine verdict:\*\* \*\*Keep\*\*/);
  assert.match(md, /INC-204/);
  assert.match(md, /Advisory only\. Synthetic demo data\./);
});
