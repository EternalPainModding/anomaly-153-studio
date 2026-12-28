/**
 * index.json + CAPTURE.md writers.
 */
import fs from 'node:fs';
import path from 'node:path';

function escapeCell(text) {
  return String(text || '').replace(/\|/g, '\\|').replace(/\n/g, ' ');
}

export function writeReport({
  outDir,
  run,
  viewport,
  generatedAt,
  tabs,
  secondPass,
  extras,
  baseUrl,
  quick,
  isolated,
}) {
  const indexPath = path.join(outDir, 'index.json');
  const index = {
    run,
    viewport,
    generated_at: generatedAt,
    tabs,
  };
  if (secondPass) index.second_pass = secondPass;
  if (extras) index.extras = extras;
  fs.writeFileSync(indexPath, `${JSON.stringify(index, null, 2)}\n`, 'utf8');

  const passed = tabs.filter((t) => t.status === 'pass').length;
  const failed = tabs.filter((t) => t.status !== 'pass');
  const lines = [
    '# Vision Review Capture',
    '',
    `- Run: \`${run}\``,
    `- Generated at: ${generatedAt}`,
    `- Viewport: ${viewport.width}x${viewport.height}`,
    `- Server: ${baseUrl} (${isolated ? 'isolated sandbox' : 'external base URL'})`,
    `- Mode: ${quick ? '--quick (first 2 tabs)' : 'full requested tab set'}`,
    `- Result: ${passed}/${tabs.length} tabs captured`,
    '',
    '## Captured tabs',
    '',
    '| Tab | ID | Status | Screenshot | DOM snapshot | Console errors | Failed requests |',
    '| --- | --- | --- | --- | --- | ---: | ---: |',
  ];
  for (const tab of tabs) {
    lines.push(
      `| ${escapeCell(tab.label)} | \`${tab.id}\` | ${tab.status} | ${tab.screenshot ? `\`${tab.screenshot}\`` : '-'} | ${tab.dom ? `\`${tab.dom}\`` : '-'} | ${tab.errors.length} | ${tab.failed_requests.length} |`,
    );
  }
  lines.push('', '## Failures', '');
  if (!failed.length) {
    lines.push('No tab captures failed.');
  } else {
    for (const tab of failed) {
      lines.push(`### ${tab.label} (\`${tab.id}\`)`, '', 'Reasons:', '');
      const reasons = [...tab.errors, ...tab.failed_requests];
      if (!reasons.length) lines.push('- Unknown failure (no error recorded)');
      else for (const reason of reasons.slice(0, 12)) lines.push(`- ${reason}`);
      lines.push('');
    }
  }
  if (tabs.some((t) => t.errors.length || t.failed_requests.length)) {
    lines.push('## Non-fatal errors observed', '');
    for (const tab of tabs) {
      if (!tab.errors.length && !tab.failed_requests.length) continue;
      lines.push(`- \`${tab.id}\`: ${tab.errors.length} console error(s), ${tab.failed_requests.length} failed request(s) — see \`index.json\``);
    }
    lines.push('');
  }
  if (secondPass) {
    lines.push('', `## Second viewport pass (${secondPass.viewport.width}x${secondPass.viewport.height})`, '');
    lines.push('| Tab | ID | Status | Screenshot | DOM snapshot | Console errors | Failed requests |');
    lines.push('| --- | --- | --- | --- | --- | ---: | ---: |');
    for (const tab of secondPass.tabs) {
      lines.push(
        `| ${escapeCell(tab.label)} | \`${tab.id}\` | ${tab.status} | ${tab.screenshot ? `\`${tab.screenshot}\`` : '-'} | ${tab.dom ? `\`${tab.dom}\`` : '-'} | ${tab.errors.length} | ${tab.failed_requests.length} |`,
      );
    }
    lines.push('');
  }
  if (extras) {
    lines.push('', '## Extra UI states', '');
    lines.push('| State | ID | Status | Screenshot | DOM snapshot | Console errors | Failed requests |');
    lines.push('| --- | --- | --- | --- | --- | ---: | ---: |');
    for (const extra of extras) {
      lines.push(
        `| ${escapeCell(extra.label)} | \`${extra.id}\` | ${extra.status} | ${extra.screenshot ? `\`${extra.screenshot}\`` : '-'} | ${extra.dom ? `\`${extra.dom}\`` : '-'} | ${extra.errors.length} | ${extra.failed_requests.length} |`,
      );
    }
    const failedExtras = extras.filter((e) => e.status !== 'pass');
    if (failedExtras.length) {
      lines.push('', '### Extra state failures', '');
      for (const extra of failedExtras) {
        lines.push(`- \`${extra.id}\`: ${extra.errors.join('; ')}`);
      }
    }
    lines.push('');
  }
  fs.writeFileSync(path.join(outDir, 'CAPTURE.md'), `${lines.join('\n')}\n`, 'utf8');

  return { indexPath, index };
}
