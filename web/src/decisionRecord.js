/**
 * Client-side decision record generator and download helper.
 * Works purely in the browser from the active case object, so it still works
 * even if a serverless host resets SQLite after the case completes.
 */

function formatIsoDate(iso) {
  if (!iso) return 'Undated';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return d.toISOString().slice(0, 10);
}

function safeSlug(text) {
  return String(text || 'decision-record')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48) || 'decision-record';
}

export function buildDecisionRecordMarkdown(activeCase, options = {}) {
  const generatedAt = options.generatedAt || new Date().toISOString();
  const verified = activeCase?.payload?.verified || {};
  const knots = Array.isArray(activeCase?.payload?.knots) ? activeCase.payload.knots : [];
  const decisions = Array.isArray(activeCase?.decisions) ? activeCase.decisions : [];

  const question = activeCase?.question || 'Unknown rule question';
  const ruleTitle = options.ruleTitle || question;
  const machineVerdict =
    activeCase?.machine_verdict || verified?.verdict || activeCase?.verdict || 'Ask someone';
  const finalVerdict = activeCase?.final_verdict || null;
  const summary =
    verified?.verdict_withheld_reason ||
    verified?.what_was_found ||
    activeCase?.error_message ||
    'No summary recorded.';
  const missing = Array.isArray(verified?.what_is_missing) ? verified.what_is_missing : [];
  const whoToAsk = Array.isArray(verified?.who_to_ask) ? verified.who_to_ask : [];

  const lines = [
    `# Decision Record: ${ruleTitle}`,
    '',
    `- **Case ID:** \`${activeCase?.id || 'unknown'}\``,
    `- **Question:** ${question}`,
    `- **Machine verdict:** **${machineVerdict}**`,
    `- **Final human decision:** ${finalVerdict ? `**${finalVerdict}**` : 'Pending human sign-off'}`,
    `- **Generated at:** ${generatedAt}`,
  ];

  if (activeCase?.room_url) {
    lines.push(`- **Band room:** ${activeCase.room_url}`);
  }

  lines.push('', '## Summary', '', summary);

  if (decisions.length > 0) {
    lines.push('', '## Human Sign-Off History', '');
    for (const dec of decisions) {
      const dateStr = formatIsoDate(dec.created_at);
      const supersede = dec.supersedes_decision_id
        ? ` (supersedes \`${dec.supersedes_decision_id}\`)`
        : '';
      lines.push(
        `- **${dateStr} — ${dec.actor_name}:** \`${dec.action}\` → **${dec.verdict}**${supersede} — ${dec.reason}`
      );
    }
  }

  lines.push('', '## Evidence Timeline', '');
  if (knots.length === 0) {
    lines.push('- No dated source records recalled.');
  } else {
    for (const knot of knots) {
      const dateStr = formatIsoDate(knot.occurred_at);
      const src = knot.source_id || knot.memory_id || 'record';
      const role = knot.role ? ` [${knot.role}]` : '';
      const author = knot.author ? ` (${knot.author})` : '';
      const fray = knot.is_fray_point ? ' — **reason ended here**' : '';
      lines.push(`- **${dateStr}** \`${src}\`${role}${author}: ${knot.summary || ''}${fray}`);
    }
  }

  lines.push('', '## What Is Missing', '');
  if (missing.length === 0) {
    lines.push('- Nothing flagged as missing.');
  } else {
    for (const item of missing) {
      lines.push(`- ${item}`);
    }
  }

  lines.push('', '## Who to Ask', '');
  if (whoToAsk.length === 0) {
    lines.push('- No specific owner identified.');
  } else {
    for (const person of whoToAsk) {
      lines.push(`- ${person}`);
    }
  }

  lines.push('', '---', '', '*Advisory only. Synthetic demo data.*');
  return lines.join('\n') + '\n';
}

export function downloadDecisionRecord(activeCase, options = {}) {
  const filename = `${safeSlug(activeCase?.id || activeCase?.question)}-decision-record.md`;
  try {
    const markdown = buildDecisionRecordMarkdown(activeCase, options);
    const blob = new Blob([markdown], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return { ok: true, filename, markdown };
  } catch (err) {
    return { ok: false, filename, error: err?.message || 'Could not trigger file download.' };
  }
}
