import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, '..');

const sources = [
  {
    key: 'thinking',
    jsonPath: 'logs/gpt-calls/Thinking step.json',
    outPath: 'docs/thinking-step-viewer.html',
    title: 'SATORI — Thinking Step Log',
    heading: 'SATORI · Thinking Step Log',
    label: 'Thinking step.json',
    accent: 'blue',
  },
  {
    key: 'fast',
    jsonPath: 'logs/gpt-calls/Fast step.json',
    outPath: 'docs/fast-step-viewer.html',
    title: 'SATORI — Fast Step Log',
    heading: 'SATORI · Fast Step Log',
    label: 'Fast step.json',
    accent: 'amber',
  },
];

function buildHtml({ title, heading, label, accent, doc }) {
  const embedded = JSON.stringify(doc).replace(/</g, '\\u003c');
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>${title}</title>
  <style>
    :root {
      --ink: #1c1917;
      --muted: #57534e;
      --line: #e7e5e4;
      --canvas: #fafaf9;
      --accent: ${accent === 'amber' ? '#b45309' : '#2563eb'};
      --accent-soft: ${accent === 'amber' ? '#fffbeb' : '#eff6ff'};
      --card: #fff;
      --code-bg: #1c1917;
      --code-fg: #e7e5e4;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "IBM Plex Sans", "Segoe UI", "Hiragino Sans", sans-serif;
      color: var(--ink);
      background: var(--canvas);
      min-height: 100vh;
    }
    .top {
      position: sticky; top: 0; z-index: 10;
      background: #fff; border-bottom: 1px solid var(--line);
      padding: 0.85rem 1.25rem;
      display: flex; flex-wrap: wrap; gap: 0.75rem; align-items: center;
    }
    .top h1 { margin: 0; font-size: 1.05rem; font-weight: 800; }
    .top .hint { color: var(--muted); font-size: 0.82rem; margin-right: auto; max-width: 48rem; }
    .pill {
      border: 1px solid var(--accent); background: var(--accent-soft); color: var(--accent);
      border-radius: 999px; padding: 0.35rem 0.95rem; font-size: 0.82rem; font-weight: 700;
    }
    .wrap { max-width: 1100px; margin: 0 auto; padding: 1.25rem; }
    .meta {
      background: #fff; border: 1px solid var(--line); border-radius: 14px;
      padding: 1rem 1.15rem; margin-bottom: 1rem;
    }
    .meta h2 { margin: 0 0 0.55rem; font-size: 1.05rem; }
    .meta dl {
      display: grid; grid-template-columns: 140px 1fr; gap: 0.35rem 0.75rem;
      margin: 0; font-size: 0.86rem;
    }
    .meta dt { color: var(--muted); font-weight: 650; }
    .meta dd { margin: 0; word-break: break-word; }
    .query {
      margin-top: 0.75rem; padding: 0.7rem 0.85rem; border-radius: 10px;
      background: #f5f5f4; font-size: 0.9rem; white-space: pre-wrap;
    }
    .calls { display: flex; flex-direction: column; gap: 0.85rem; }
    .call {
      background: var(--card); border: 1px solid var(--line); border-radius: 14px;
      overflow: hidden;
    }
    .call > summary {
      list-style: none; cursor: pointer;
      display: flex; flex-wrap: wrap; gap: 0.45rem 0.75rem; align-items: center;
      padding: 0.85rem 1rem; font-weight: 700; font-size: 0.92rem;
      background: linear-gradient(180deg, #fff, #fafaf9);
    }
    .call > summary::-webkit-details-marker { display: none; }
    .badge {
      font-size: 0.72rem; font-weight: 800; border-radius: 999px;
      padding: 0.12rem 0.55rem; background: #e2e8f0; color: #334155;
    }
    .badge.step { background: var(--accent-soft); color: var(--accent); }
    .at { font-size: 0.75rem; font-weight: 500; color: var(--muted); margin-left: auto; }
    .panels {
      display: grid; grid-template-columns: 1fr 1fr; gap: 0;
      border-top: 1px solid var(--line);
    }
    @media (max-width: 860px) { .panels { grid-template-columns: 1fr; } }
    .panel { min-width: 0; }
    .panel + .panel { border-left: 1px solid var(--line); }
    @media (max-width: 860px) {
      .panel + .panel { border-left: none; border-top: 1px solid var(--line); }
    }
    .panel h3 {
      margin: 0; padding: 0.55rem 0.9rem; font-size: 0.78rem; letter-spacing: .04em;
      text-transform: uppercase; color: var(--muted); background: #f5f5f4;
      border-bottom: 1px solid var(--line);
    }
    .panel pre {
      margin: 0; padding: 0.85rem 0.95rem;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 0.74rem; line-height: 1.45;
      white-space: pre-wrap; word-break: break-word;
      max-height: 420px; overflow: auto;
      background: var(--code-bg); color: var(--code-fg);
    }
    .keys {
      padding: 0.45rem 0.9rem; font-size: 0.72rem; color: var(--muted);
      border-top: 1px solid #292524; background: #0c0a09;
    }
    .keys code { color: #93c5fd; }
  </style>
</head>
<body>
  <div class="top">
    <h1>${heading}</h1>
    <p class="hint">Self-contained snapshot — open this HTML only.</p>
    <span class="pill">${label}</span>
  </div>
  <div class="wrap" id="root"></div>
  <script id="embedded-data" type="application/json">${embedded}</script>
  <script>
    const DOC = JSON.parse(document.getElementById('embedded-data').textContent);
    const FILE_NAME = ${JSON.stringify(label)};

    function escapeHtml(s) {
      return String(s)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
    }

    function topKeys(value) {
      if (!value || typeof value !== 'object') return [];
      if (Array.isArray(value)) return ['[array]'];
      return Object.keys(value);
    }

    function compactTools(tools, step) {
      if (!Array.isArray(tools)) return tools;
      const aggressive = Number(step) >= 2;
      return {
        _compacted: aggressive ? 'tools abbreviated (step≥2: names only)' : 'tools abbreviated (step1: name + short desc)',
        count: tools.length,
        tools: tools.map((tool) => {
          const fn = tool && typeof tool === 'object' ? (tool.function || tool) : null;
          const name = (fn && fn.name) || tool?.name || tool?.type || '(unnamed)';
          if (aggressive) return { name: String(name) };
          const desc = String(fn?.description || tool?.description || '');
          return {
            type: tool?.type || 'function',
            name: String(name),
            description: desc.length > 80 ? desc.slice(0, 80) + '…' : desc,
            parameters: fn?.parameters ? '{…}' : undefined,
          };
        }),
      };
    }

    function prepareRequestForDisplay(request, step) {
      if (!request || typeof request !== 'object' || Array.isArray(request)) return request;
      const out = { ...request };
      if ('tools' in out) out.tools = compactTools(out.tools, step);
      return out;
    }

    function panel(title, value) {
      const keys = topKeys(value);
      const json = JSON.stringify(value, null, 2);
      return \`
        <div class="panel">
          <h3>\${escapeHtml(title)}</h3>
          <pre>\${escapeHtml(json)}</pre>
          \${keys.length ? '<div class="keys">fields: ' + keys.map((k) => '<code>' + escapeHtml(k) + '</code>').join(' · ') + '</div>' : ''}
        </div>\`;
    }

    function renderDoc(doc, fileName) {
      const calls = Array.isArray(doc.calls) ? doc.calls : [];
      const callsHtml = calls.map((call) => \`
        <details class="call" open>
          <summary>
            <span class="badge step">#\${escapeHtml(call.step ?? '')}</span>
            <span>\${escapeHtml(call.label || '(no label)')}</span>
            <span class="at">\${escapeHtml(call.at || '')}</span>
          </summary>
          <div class="panels">
            \${panel('request', prepareRequestForDisplay(call.request, call.step))}
            \${panel('response', call.response)}
          </div>
        </details>
      \`).join('');

      return \`
        <section class="meta">
          <h2>\${escapeHtml(fileName || 'GPT call log')}</h2>
          <dl>
            <dt>mode</dt><dd>\${escapeHtml(doc.mode || '-')}</dd>
            <dt>startedAt</dt><dd>\${escapeHtml(doc.startedAt || '-')}</dd>
            <dt>finishedAt</dt><dd>\${escapeHtml(doc.finishedAt || '-')}</dd>
            <dt>chatSessionId</dt><dd>\${escapeHtml(doc.chatSessionId || '-')}</dd>
            <dt>conversationId</dt><dd>\${escapeHtml(doc.conversationId || '-')}</dd>
            <dt>calls</dt><dd>\${calls.length}</dd>
          </dl>
          <div class="query"><strong>query</strong><br>\${escapeHtml(doc.query || '')}</div>
        </section>
        <div class="calls">\${callsHtml || '<p>No calls recorded.</p>'}</div>
      \`;
    }

    document.getElementById('root').innerHTML = renderDoc(DOC, FILE_NAME);
  </script>
</body>
</html>
`;
}

for (const src of sources) {
  const doc = JSON.parse(fs.readFileSync(path.join(root, src.jsonPath), 'utf8'));
  const outPath = path.join(root, src.outPath);
  fs.writeFileSync(outPath, buildHtml({ ...src, doc }), 'utf8');
  console.log('wrote', outPath, fs.statSync(outPath).size, 'bytes');
}

const combined = path.join(root, 'docs/thinking-fast-step-viewer.html');
if (fs.existsSync(combined)) {
  fs.unlinkSync(combined);
  console.log('removed', combined);
}
