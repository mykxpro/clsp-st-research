const $ = (s) => document.querySelector(s),
  page = $('#page');
const esc = (x) =>
  String(x ?? '').replace(
    /[<>&"']/g,
    (k) => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' })[k],
  );
const pre = (x) => `<pre>${esc(typeof x == 'string' ? x : JSON.stringify(x, null, 2))}</pre>`;
const details = (label, content, open = false) =>
  `<details ${open ? 'open' : ''}><summary>${esc(label)}</summary>${content}</details>`;
const icon = (id) => `<svg aria-hidden="true"><use href="/vendor/icons.svg#${id}"/></svg>`;
const link = (route, title, primary = false) =>
  `<a class="button ${primary ? 'primary' : ''}" href="#${route}">${esc(title)}</a>`;
const btn = (a, t, primary = false) =>
  `<button data-act="${a}" class="${primary ? 'primary' : ''}">${esc(t)}</button>`;
const opt = (k, v, t = k) =>
  `<option value="${esc(k)}" ${String(k) == String(v) ? 'selected' : ''}>${esc(t)}</option>`;
const pick = (id, label, o) => `<label>${label}<select id="${id}">${o}</select></label>`;
const num = (id, label, v) =>
  `<label>${label}<input type="number" step="${id.endsWith('temp') ? '0.1' : '1'}" id="${id}" value="${esc(v)}"></label>`;
const title = (t, sub = 'CLSP-ST · Studio') =>
  `<div class="eyebrow">${esc(sub)}</div><h1>${esc(t)}</h1>`;

const table = (heads, rows) =>
  `<div class="scroll"><table><thead><tr>${heads.map((k) => `<th>${esc(k)}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => `<tr>${row.map((k) => `<td>${esc(typeof k == 'object' ? JSON.stringify(k) : k)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const stats = (items) =>
  `<div class="row">${Object.entries(items)
    .map(([k, v]) => `<div class="stat"><b>${esc(v)}</b>${esc(k)}</div>`)
    .join('')}</div>`;
async function api(action, data = {}) {
  const res = await fetch('/api/studio', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...data, action }),
  });
  const v = await res.json();
  if (!res.ok) throw Error(v.error);
  return v;
}
let catalog,
  model,
  job = {},
  draft,
  preview,
  opened,
  robot,
  sceneId = 0,
  enabled = localStorage.scene != 'off';
const fail = (e) => {
  $('#error').textContent = e.message || String(e);
};
const workspace = $('#workspace');
const dialog = $('#connection-dialog');
const selected = () => catalog.models.find((p) => p.model === model);
const modelName = (id) =>
  id
    .split('/')
    .pop()
    .replace('gpt-oss-20b-MXFP4-Q4', 'GPT-OSS 20B · MXFP4-Q4')
    .replace('-4bit', ' · 4-bit');
const speech = $('#speech');
const textMode = () => ['', '#text', '#home'].includes(location.hash);
function pose() {
  const relevant = job.run && location.hash === '#open/' + job.run;
  const solved = relevant && !job.error && job.solver;
  const mood = job.running
    ? ['solve', 'repair'].includes(job.stage)
      ? job.stage
      : 'generate'
    : solved === 'infeasible'
      ? 'sad'
      : ['feasible', 'optimal', 'feasible_unproven'].includes(solved)
        ? 'happy'
        : 'idle';
  const words = job.running
    ? { text: 'Thinking', solve: 'Solving', repair: 'Repairing', generate: 'Generating' }[job.stage] ||
      'Working'
    : mood === 'sad'
      ? 'This one is infeasible.'
      : mood === 'happy'
        ? 'Feasible plan found!'
        : textMode()
          ? $('#answer')
            ? 'Your reply is ready!'
            : 'What would you like to do?'
          : location.hash === '#experiments'
            ? 'Pick an experiment.'
            : 'Ready when you are!';
  if (speech.textContent !== words) speech.textContent = words;
  speech.classList.toggle('thinking', Boolean(job.running));
  robot?.express(mood);
}
function dispose() {
  sceneId++;
  robot?.dispose();
  robot = null;
}
function toggleExpand() {
  const full = workspace.classList.toggle('expanded');
  $('#expand').innerHTML = icon(full ? 'minimize' : 'maximize');
  $('#expand').title = full ? 'Exit expanded view' : 'Expand scene';
  $('#expand').setAttribute('aria-label', $('#expand').title);
}
$('#expand').onclick = toggleExpand;
$('#reset').onclick = () => robot?.reset();
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !dialog.open && workspace.classList.contains('expanded')) toggleExpand();
});
async function scene() {
  const view = $('#view');
  $('#motion').setAttribute('aria-pressed', String(enabled));
  if (workspace.hidden) {
    dispose();
    return;
  }
  if (robot) {
    pose();
    return;
  }
  const id = ++sceneId;
  workspace.classList.toggle('flat', !enabled);
  const placeholder = (text) => {
    view.innerHTML = `<div class="placeholder"><img src="/mark.svg" width="72" alt="">${text}</div>`;
  };
  if (!enabled) {
    placeholder('3D off');
    return;
  }
  view.replaceChildren();
  try {
    const lib = await import('./scene.js');
    if (id !== sceneId || workspace.hidden) return;
    robot = lib.createScene(view);
    pose();
  } catch {
    workspace.classList.add('flat');
    placeholder('Static view · WebGL unavailable');
  }
}
$('#motion').onclick = () => {
  enabled = !enabled;
  localStorage.scene = enabled ? 'on' : 'off';
  dispose();
  scene();
};
window.addEventListener('pagehide', dispose);
window.addEventListener('pageshow', (e) => {
  if (e.persisted) scene();
});
const modes = [
  ['text', 'terminal', 'Test Pipeline'],
  ['experiments', 'layers', 'Experiments'],
  ['manual', 'box', 'Manual'],
];
const nav = [
  ['home', 'box', 'Workspace'],
  ['results', 'history', 'Results'],
  ['guide', 'file-text', 'Guide'],
];
// Keep the same WebGL canvas and camera while switching tasks. Release it for reading pages.
function layout(mode, heading, label = 'CLSP-ST  /  WORKSPACE') {
  const inRoom = Boolean(mode);
  if (workspace.classList.contains('expanded')) toggleExpand();
  workspace.hidden = !inRoom;
  $('#reader').hidden = inRoom;
  $('#motion').hidden = !inRoom;
  (inRoom ? $('#panel') : $('#reader')).append(page);
  if (inRoom) {
    $('#heading').textContent = heading;
    $('#room-number').textContent = label;
    $('.room-switch').innerHTML = modes
      .map(
        ([key, i, name]) =>
          `<button data-mode="${key}" aria-pressed="${key === mode}">${icon(i)}${name}</button>`,
      )
      .join('');
  }
  const active = inRoom ? 'home' : /^#(how|guide)/.test(location.hash) ? 'guide' : 'results';
  $('#links').innerHTML = nav
    .map(
      ([key, i, name]) =>
        `<a href="#${key}" aria-label="${name}" title="${name}" ${active === key ? 'class="active" aria-current="page"' : ''}>${icon(i)}${name}</a>`,
    )
    .join('');
  pose();
  scene();
}
$('.room-switch').onclick = (e) => {
  const mode = e.target.closest('button')?.dataset.mode;
  if (!mode) return;
  if (mode === 'manual') {
    location.href = '/index.html';
    return;
  }
  if (mode === 'text' && textMode()) return;
  location.hash = mode;
};
function wrongModel(p) {
  return p.served && p.served !== p.model;
}
function connectionInfo(p) {
  if (catalog.demo)
    return '<p>Synthetic demo. The workspace is read-only. Run Studio without --demo to connect a local model.</p>';
  const state = p.online
    ? 'Verified on ' + p.port
    : wrongModel(p)
      ? 'Serving ' + p.served
      : p.error || 'Offline';
  return `<p><b>${esc(p.model)}</b><br>${esc(state)} · 127.0.0.1:${p.port}</p>
  <p>Model context · ${p.context?.toLocaleString() || 'Unknown'} tokens<br>Study ceiling · 32,768 tokens<br>Revision · ${esc(p.revision || 'Unknown')}</p>
  <p>${p.decode_mode ? 'Single-request decoding · ' + esc(p.decode_mode) : p.serial ? 'Studio launcher' : 'Research runs require the Studio launcher.'}</p>
  <p>To switch, stop your own idle MLX server with Control+C. Keep active jobs running. In your project folder, use cached weights and run</p>${pre(p.command)}`;
}
function showConnection() {
  $('#profile').innerHTML = connectionInfo(selected());
  dialog.showModal();
  dialog.scrollTop = 0;
}
$('#server').onclick = showConnection;
$('#connection-dialog .icon').onclick = () => dialog.close();
function bar() {
  const p = selected();
  const status = catalog.demo
    ? 'Synthetic demo'
    : p.online
      ? 'MLX online'
      : wrongModel(p)
        ? 'Model mismatch'
        : p.served ? 'MLX unavailable' : 'MLX offline';
  $('#led').className = p.online ? 'online' : '';
  $('#connection').textContent = status;
  $('#server').title = catalog.demo
    ? status
    : `${p.model} · ${p.online ? 'Verified on ' + p.port : wrongModel(p) ? 'Serving ' + p.served : p.error}`;
  const strip = $('#job');
  strip.hidden = !job.running;
  if (job.running) {
    const progress = $('#live-progress');
    if (progress) {
      progress.max = job.planned || 1;
      progress.value = job.completed || 0;
      $('#live-stage').textContent = [
        job.stage,
        job.slot,
        job.planned ? job.completed + ' / ' + job.planned : '',
      ]
        .filter(Boolean)
        .join(' · ');
    }
    const target = job.run && job.planned ? 'open/' + job.run : job.stage === 'text' ? 'text' : '';
    strip.innerHTML = `${icon('activity')}${esc(job.stage)} ${esc(job.slot)} ${job.planned ? job.completed + '/' + job.planned : ''}${target ? `<a href="#${esc(target)}">View job</a>` : ''}`;
  }
  document.documentElement.style.setProperty('--job-height', strip.offsetHeight + 'px');
}
async function refresh() {
  catalog = await api('catalog');
  model ||= (catalog.models.find((p) => p.online) || catalog.models[0]).model;
  bar();
}
function experiments() {
  return (
    `<div class="stack"><div class="panel-top"><h2>Choose an experiment</h2>${icon('layers')}</div>` +
    Object.entries(catalog.experiments)
      .map(
        ([id, name]) => `
  <section class="study-option">
    <div class="section-label">Experiment ${esc(id)}</div><h3>${esc(name)}</h3>
    <p>${id === '01' ? 'Compare three ways to repair an infeasible production plan.' : 'Measure feasibility and how closely generated instances resemble an example.'}</p>
    <div class="row"><a href="#how/${id}">How it works</a><a href="#results/${id}">Past runs</a>${link('new/' + id, 'New run', true)}</div>
  </section>`,
      )
      .join('') +
    `<div class="earlier"><small>Earlier workflows</small><a href="/index.html">${icon('box')} Manual instance &amp; Controlled v1 ${icon('arrow-up-right')}</a>
  <a href="/pilot03.html">${icon('history')} Pilot 03 ${icon('arrow-up-right')}</a></div></div>`
  );
}

const prompts = (ps) =>
  Object.entries(ps)
    .map(([k, m]) =>
      details(
        k + ' · rendered messages',
        m.map((x) => `<small>${esc(x.role)}</small>${pre(x.content)}`).join(''),
      ),
    )
    .join('');
const equations = `<section class="panel"><h2>One machine, multiple products</h2><p>For product i and period t, x is production and I is end stock, both nonnegative continuous. Binary y activates the setup. Demand d is due by period end. Processing p and setup time s consume capacity C. The initial stock is given.</p><div class="math">min ∑ᵢₜ (fᵢ yᵢₜ + hᵢ Iᵢₜ)
Iᵢ,ₜ₋₁ + xᵢₜ = dᵢₜ + Iᵢₜ
∑ᵢ (pᵢ xᵢₜ + sᵢ yᵢₜ) ≤ Cₜ
xᵢₜ ≤ max(0, (Cₜ − sᵢ) / pᵢ) yᵢₜ</div><p>Minimise setup cost f and holding cost h. Only Experiment 02 adds Iᵢ,T = 0. Nominal utilisation divides demand workload W = ∑ᵢₜ pᵢ dᵢₜ by total capacity. Actual usage includes setups and uses scheduled production.</p></section>`;
const steps = {
  '01': [
    [
      'LLM · Generate',
      'G-A conversational, G-B structured or G-C mathematical, followed by shared rules and JSON specification',
      'Fill the nine fields for one machine',
      'Numerical instance',
      'No final or malformed data consumes the attempt',
      'clsp/pilot03/design.py',
    ],
    [
      'Python · Validate',
      'Returned object',
      'Check keys, numeric types, shapes, positive values and opening stock. Record domain and target compliance separately.',
      'Checked input and workload',
      'Invalid data cannot establish infeasibility',
      'clsp/instances.py',
    ],
    [
      'Gurobi · Solve',
      'Checked input',
      'Minimise setup and holding cost. Audit the schedule or compute the raw IIS on proven infeasibility.',
      'Feasible plan, infeasible proof or unresolved',
      'An unresolved case cannot open repair',
      'clsp/pilot03/solver.py',
    ],
    [
      'LLM + Python · Repair',
      'Proven infeasible original and branch history',
      'A receives status, B adds raw IIS, C adds prefix diagnostics and capacity interval. Replace only capacity and re-solve.',
      'Three independent branches, stopping at first feasible plan or three counted calls each',
      'Bad proposals consume attempts. A feasible repair can miss the target.',
      'clsp/pilot03/study.py',
    ],
    [
      'Gurobi + Python · Compare',
      'Feasible repairs and separate reference',
      'Minimise δ with |C′ₜ − Cₜ| ≤ δ Cₜ, positive integer capacities and ⌈W/0.91⌉ ≤ ∑ C′ₜ ≤ ⌊W/0.89⌋. Bound production by remaining demand.',
      'Recovery, utilisation, maximum change and excess over the reference',
      'Only a proven optimum establishes minimum distortion',
      'clsp/pilot03/analysis.py',
    ],
  ],
  '02': [
    [
      'Python · Configure',
      'Products N, variability, setup level s, time between orders τ and load u',
      'Set C = floor(90N(1 + s/(100τ))/u) for each of 20 periods',
      '10 products, s=11, τ=1 and u=75% give 1,332 units per period',
      'An invalid configuration blocks dispatch',
      'clsp/experiment02/design.py',
    ],
    [
      'LLM · Generate',
      'A direct, B with an example, C with that same example plus an originality instruction',
      'Produce one instance. Pilots use synthetic examples. Formal studies privately draw one of five per group.',
      'One response, no repairs',
      'Cutoffs remain in the denominator',
      'clsp/experiment02/engine.py',
    ],
    [
      'Python · Validate',
      'Final answer',
      'Check delivery, strict object, shape, domain and demand scorability separately',
      'Every solver-ready input advances, including out-of-spec inputs',
      'Unusable arrays skip the solver',
      'clsp/experiment02/parse.py',
    ],
    [
      'Gurobi · Verify',
      'Solver-ready numbers',
      'Use 6 seconds or 1.5 work units, then 35 seconds or 12 work units if unresolved. Verify schedules.',
      'Cost, bound, gap and proof status',
      'A limit without a plan is unresolved',
      'clsp/experiment02/solver.py',
    ],
    [
      'Python · Qualify and score',
      'All attempts and separately all scorable matrices',
      'Require delivery, structure, specification, verified feasibility and physical novelty against 540 records. Cost changes alone do not count. In formal runs match product rows against five candidates, keeping time fixed.',
      'Yield over all requests. Nearest example earns 1/k for a k-way tie, otherwise zero if not nearest. Compare B to 20% and B/C on joint coverage.',
      'Missing demand reduces coverage. A later offline cost solve cannot change qualification.',
      'clsp/experiment02/originality.py',
    ],
  ],
};
async function how(id) {
  const w = await api('walkthrough', { experiment: id });
  return (
    title(catalog.experiments[id], 'Experiment ' + id) +
    `<div class="row">${link('new/' + id, 'New run', true)}${link('results/' + id, 'Past runs')}</div>` +
    steps[id]
      .map(([label, input, op, out, bad, src], i) =>
        details(
          `${i + 1} · ${label}`,
          `<p><b>Input</b> · ${input}</p><p><b>Operation</b> · ${op}</p><p><b>Output</b> · ${out}</p><p><b>Failure</b> · ${bad}</p><code>${src}</code>`,
          i === 0,
        ),
      )
      .join('') +
    details(
      'Worked example · synthetic data',
      `<p>${id === '01' ? 'Generation messages use the real 3 × 5 design. This separate 2 × 2 teaching case needs 180/200 = 90% overall, but period 1 requires 95 and has 90. The IIS excerpt is illustrative. Changing to [95,105] costs 500, keeps 90% and changes capacity at most 5.56%. [110,110] also costs 500 but achieves only 81.82%.' : 'A deterministic engineering fixture is shown as a teaching response. Its schedule is checked without a solver. No historical comparison or qualification is implied.'}</p><h3>Reconstructed teaching output</h3>${pre(w.example)}<h3>Checks</h3>${pre(w.checks)}${pre(w.repair)}`,
      true,
    ) +
    (w.trace
      ? details(
          'Follow the 3 × 5 prompt through repair',
          '<p>Reconstructed teaching case. Period 1 needs 96 units and has 90. Python validates the replacement vector and verifies a feasible schedule costing 1,875 with zero stock. There is no live solver call or optimality claim. Expand the rendered messages to inspect the branch inputs.</p>' +
            pre(w.trace),
        )
      : '') +
    prompts(w.prompts) +
    equations
  );
}
function guide() {
  return (
    title('Guide') +
    `<section class="panel"><h2>Try a case</h2><p>Start with a synthetic walkthrough. Compare what the model sees with the checks performed by Python and Gurobi. No network or solver required.</p><div class="row">${link('how/01', '01 · Repair')}${link('how/02', '02 · Originality')}</div></section>${equations}<section class="panel"><h2>Setup & file map</h2><p>From the checkout use Python 3.11 or newer. Demo requires only Python. For real runs install requirements, activate a Gurobi licence and use the exact model command under Test the Pipeline. Experiment 02 also needs the private data and audit described in docs/studio/README.md.</p>${pre('python3 studio.py --demo\n.venv/bin/python studio.py')}<p>studio.py serves the interface. clsp/studio manages profiles and runs. clsp/pilot03 and clsp/experiment02 contain the research engines. Private results stay in research_runs and runs/experiment-02.</p><a href="/api/guide">Full pipeline guide and source map ↗</a></section>`
  );
}

function configForm(c) {
  const options = catalog.models.map((p) => opt(p.model, model, modelName(p.model))).join('');
  return (
    `<div class="model-setting"><div class="row"><label for="model">Model</label><button data-act="connection" class="link" id="deployment"></button></div>
    <div class="select">${icon('cpu')}<select id="model">${options}</select>${icon('chevron-down')}</div></div>` +
    ['generation', 'repair']
      .filter((k) => c[k])
      .map((k) => {
        const fields = `<div id="${k}effort"></div><div class="inline-settings">${num(k + 'tokens', 'Max completion tokens', c[k].tokens)}${num(k + 'temp', 'Temperature', c[k].temperature)}</div>`;
        return c.experiment
          ? `<fieldset class="settings"><h3>${k === 'repair' ? 'Repair' : 'Generation'}</h3>${fields}</fieldset>`
          : `<button class="link tune" aria-expanded="false" data-act="tune">${icon('sliders-horizontal')}Message settings ${icon('chevron-down')}</button><div class="stack sampling">${fields}</div>`;
      })
      .join('')
  );
}
function deployment(c) {
  const p = selected();
  const status = catalog.demo
    ? 'Demo'
    : !p.online
      ? wrongModel(p)
        ? 'Different model'
        : p.served ? 'Unavailable' : 'Offline'
      : c.experiment && !p.serial
        ? 'Reconnect for studies'
        : 'Verified on ' + p.port;
  $('#deployment').innerHTML = esc(status) + icon('info');
  $('#model').title = p.model;
  for (const k of ['generation', 'repair']) {
    if (!c[k]) continue;
    const effort = c[k].reasoning;
    const choices = p.options
      .map((v) =>
        opt(v, effort, ['on', 'off'].includes(v) ? 'Thinking ' + v : v[0].toUpperCase() + v.slice(1)),
      )
      .join('');
    $('#' + k + 'effort').innerHTML = pick(
      k + 'reason',
      'Reasoning',
      (p.options.includes(effort) ? '' : '<option value="">Choose reasoning</option>') + choices,
    );
  }
  bar();
}
function bindSettings(c) {
  deployment(c);
  $('#model').onchange = () => {
    model = $('#model').value;
    deployment(c);
    if ($('.tune') && !value('generationreason')) $('.tune').setAttribute('aria-expanded', 'true');
  };
}
const value = (k) => $('#' + k).value;
function settings(k) {
  if (!value(k + 'reason')) throw Error('Choose a reasoning mode for the selected model.');
  return {
    tokens: parseFloat(value(k + 'tokens')),
    temperature: parseFloat(value(k + 'temp')),
    reasoning: value(k + 'reason'),
  };
}
// The draft exists only in this tab, and automatic navigation never submits it.
let messageDraft;
function rememberMessage() {
  if (!$('#prompt')) return;
  messageDraft = {
    model,
    prompt: value('prompt'),
    generation: {
      reasoning: value('generationreason'),
      tokens: value('generationtokens'),
      temperature: value('generationtemp'),
    },
  };
}
function textPage() {
  const c = messageDraft || { generation: { tokens: 8192, reasoning: 'default', temperature: 0.6 } };
  if (c.model) model = c.model;
  page.innerHTML = `<div class="stack">
    <div class="panel-top"><h2>New message</h2><button class="link" data-act="clear">${icon('rotate-ccw')}Clear</button></div>
    ${configForm(c)}
    <div id="composer" class="stack">
      <button class="link" data-act="reopen" hidden>${icon('arrow-left')}View last reply</button>
      <label>Message<textarea id="prompt" rows="5"></textarea></label>
      <button class="primary send" data-act="send">${icon('play')}Send</button>
    </div>
    <div id="reply" aria-live="polite"></div></div>`;
  bindSettings(c);
  $('#prompt').value = c.prompt || '';
  $('#prompt').onkeydown = (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && !e.isComposing) {
      e.preventDefault();
      $('[data-act=send]').click();
    }
  };
  if (catalog.demo) {
    $('[data-act=send]').disabled = true;
    $('#reply').innerHTML = '<small>Demo only. Start Studio without --demo to send a message.</small>';
  } else if (job.stage === 'text') {
    if (job.response) reply(job.response);
    else if (job.running) waiting();
  }
}
function waiting() {
  if (!$('#composer')) return;
  $('#composer').hidden = true;
  $('[data-act=clear]').disabled = true;
  $('#reply').innerHTML =
    `<div class="waiting" role="status">${icon('loader-circle')}Waiting for the local model…</div>`;
  $('.waiting svg').classList.add('spinner');
}
function compose() {
  $('#reply').replaceChildren();
  $('#composer').hidden = false;
  $('[data-act=clear]').disabled = false;
  $('#page h2').textContent = 'New message';
  $('[data-act=reopen]').hidden = !job.response;
  pose();
}
function reply(v) {
  $('#composer').hidden = true;
  $('[data-act=clear]').disabled = false;
  $('#page h2').textContent = 'Reply received';
  $('#reply').innerHTML = `
  <div class="row"><div class="response-title">Model response<small>No solver validation</small></div>
  <button class="link" data-act="copy">${icon('copy')}Copy</button></div>
  ${v.finish === 'length' ? '<div class="notice">Truncated at completion limit.</div>' : ''}
  <div id="answer" tabindex="0"></div>
  <div class="usage"><b>${esc(v.model)}</b><br>${v.seconds.toFixed(2)} s · ${esc(v.finish)} · Tokens in ${v.prompt ?? 'unknown'} / out ${v.completion ?? 'unknown'} / total ${v.total ?? 'unknown'}</div>
  <button data-act="edit" class="primary">${icon('arrow-left')}Back to message</button>`;
  $('#answer').textContent = v.text?.trim() ? v.text : 'No final text received.';
  pose();
  $('#reply').scrollIntoView({ block: 'nearest' });
}

function results(exp = '') {
  const papers = !catalog.demo
    ? `<div class="panel"><h3>Paper evidence · local only</h3><div class="row">${Object.entries({
        addendum: 'Corrected Formal-01 interpretation',
        generation: 'Generation',
        outcomes: 'Repair outcomes',
        paired: 'Paired table',
        references: 'References',
        comparison: 'Matched pilot comparison',
      })
        .map(([k, t]) => `<a href="/api/paper/${k}">${t} ↗</a>`)
        .join('')}</div></div>`
    : '';
  return (
    title('Results') +
    `<div class="row">${link('results', 'All')}${Object.keys(catalog.experiments)
      .map((k) => link('results/' + k, 'Experiment ' + k))
      .join('')}<label>Search<input type="search" id="search"></label></div>` +
    (catalog.runs
      .filter((r) => !exp || exp === r.config.experiment)
      .map(
        (r) =>
          `<section class="run panel"><div><small>${r.config.experiment} · ${r.config.mode} · ${esc(r.state)}</small><h3>${esc(r.name || r.id)}</h3><div>${esc(r.config.model)} · ${r.planned} planned</div><div class="muted">${esc(r.location)}</div></div><div class="row">${actions(r)}</div></section>`,
      )
      .join('') || '<p>No saved studies here. Try a synthetic example in the Guide.</p>') +
    papers
  );
}
function actions(r, show = true) {
  return (
    (show ? link('open/' + r.id, 'Open') : '') +
    link('compare/' + r.id, 'Compare') +
    `<a class="button" download="${r.id}.json" href="/api/export/${r.id}">Export</a>` +
    (r.config.mode === 'historical' ? '' : link(`new/${r.config.experiment}/${r.id}`, 'Repeat', true))
  );
}
async function newPage(exp, parent) {
  draft = await api('draft', { experiment: exp, parent });
  draft.parent = parent;
  const c = draft.config;
  model = c.model;
  layout('experiments', 'Experiment ' + exp, parent ? 'CLSP-ST  /  REPEAT' : 'CLSP-ST  /  NEW RUN');
  page.innerHTML = `<section class="run-form">
    <a class="back" href="#experiments">${icon('arrow-left')}Experiments</a>
    <h2>${esc(catalog.experiments[exp])}</h2>
    ${parent ? `<small>Repeating ${esc(parent)}</small>` : ''}
    <div class="run-choices"><label>Run name (optional)<input id="name" maxlength="80"></label>
    ${parent ? `<b>${esc(c.mode)}</b>` : pick('mode', 'Study', ['pilot', 'formal'].map((m) => opt(m, c.mode)).join(''))}
    <div id="designControls"></div></div><div id="gate"></div>
    ${configForm(c)}</section><div id="preview"></div>
    <div class="actions review-bar">${btn('preview', 'Review changes', true)}<span id="launch"></span></div>`;
  bindSettings(c);
  const update = () => {
    const formal = ($('#mode')?.value || c.mode) === 'formal';
    $('#designControls').innerHTML =
      exp === '01' && formal
        ? `<div class="row">${pick('size', 'Products × periods', ['3x5', '6x15'].map((v) => opt(v, c.size?.join('x'))).join(''))}${num('reps', 'Rounds per prompt', c.size ? c.replications : 50)}</div>`
        : exp === '02' && formal
          ? '108 configurations · 7 matched rounds · fresh private seed'
          : exp === '01'
            ? '2 sizes · 3 rounds'
            : '9 configurations · 2 waves';
    $('#gate').innerHTML =
      exp === '02' && formal
        ? `<p>A freeze creates one private assignment. Generation requires a separate launch. Use a completed Studio pilot with documented review and identical model settings.</p>${pick(
            'pilot',
            'Reviewed pilot',
            '<option value="">Select a pilot</option>' +
              catalog.runs
                .filter((r) => r.review && r.config.mode === 'pilot')
                .map((r) => opt(r.id, null, r.name || r.id))
                .join(''),
          )}`
        : c.seed === 'recorded'
          ? 'Parent pilot schedule · private seed retained'
          : num('seed', 'Schedule seed', c.seed);
  };
  update();
  if ($('#mode')) $('#mode').onchange = update;
  page.oninput = () => {
    draft.revision = 1 + (draft.revision || 0);
    preview = null;
    $('#preview').replaceChildren();
    $('#launch').replaceChildren();
  };
}
async function preflight() {
  const c = { ...draft.config, model, generation: settings('generation') };
  if (c.repair) c.repair = settings('repair');
  c.mode = $('#mode')?.value || c.mode;
  c.seed = $('#seed') ? parseFloat(value('seed')) : c.mode === 'pilot' ? c.seed : null;
  if (c.experiment === '01') {
    c.size = $('#size') ? value('size').split('x').map(Number) : null;
    c.replications = $('#reps') ? parseFloat(value('reps')) : 3;
  } else c.replications = c.mode === 'pilot' ? 2 : 7;
  const body = {
    id: draft.id,
    config: c,
    parent: draft.parent,
    name: value('name'),
    pilot: $('#pilot')?.value,
  };
  const revision = draft.revision;
  const p = await api('preview', body);
  if (draft.id !== body.id || revision !== draft.revision || !$('#preview')) return;
  preview = { ...body, confirmation: p.confirmation };
  const freeze = c.mode === 'formal' && c.experiment === '02';
  const changed = Object.keys(p.changes);
  const kind = !changed.length
    ? 'Original settings'
    : changed.every((k) => ['model', 'revision'].includes(k))
      ? 'Model only'
      : 'Protocol or settings changed';
  $('#preview').innerHTML =
    `<div class="panel"><small>${kind} · ${esc(p.version)}</small><h2>Preflight</h2>${p.blockers.map((v) => `<p class="notice">${esc(v)}</p>`).join('')}<p>${esc(p.meta.config.model)}</p><p>${esc(p.conditions)}</p>${stats({ 'Products × periods': p.dimensions, Rounds: c.replications, Generations: p.planned, 'Possible repairs': p.repair_limit })}<p>${esc(p.meta.matching)} Estimated ${((p.planned * 150) / 3600).toFixed(1)} hours at 150 seconds per generation, excluding repairs and solver time. ${freeze ? 'Offline ceiling 189 hours at 300 seconds per job.' : ''}</p><p>${esc(p.location + '/' + draft.id)}</p>${
      changed.length
        ? table(
            ['Setting', 'Original', 'Draft'],
            changed.map((k) => [k, ...p.changes[k]]),
          )
        : ''
    }${details('Frozen settings', pre(p.meta))}<h3>Prompt preview · ${c.experiment === '02' ? 'synthetic only' : 'scheduled sizes'}</h3>${prompts(p.prompts)}</div>`;
  $('.run-form').hidden = true;
  $('#preview').scrollTop = 0;
  $('#launch').innerHTML = p.blockers.length
    ? ''
    : btn(freeze ? 'freeze' : 'start', freeze ? 'Freeze formal assignment' : 'Start new run', true);
  $('#launch').insertAdjacentHTML('afterbegin', btn('revise', 'Edit settings'));
  $('#preview').scrollIntoView({ block: 'nearest' });
}
function metrics(r) {
  const { cases, ...rest } = r.metrics || {};
  for (const k of ['max_sampled_server_rss', 'peak_server_rss']) {
    if (rest[k] != null) {
      rest[k + '_MiB'] = rest[k] / 1048576;
      delete rest[k];
    }
  }
  if (!cases) return '<p>Results will appear after the run finishes.</p>';
  const breakdown =
    rest.repair_cohort && r.config.mode !== 'pilot'
      ? table(
          ['Feedback', 'Infeasible originals', 'Repaired', 'Also in target'],
          ['A', 'B', 'C'].map((a, i) => [
            ['Basic', 'Raw IIS', 'Enhanced'][i],
            rest.repair_cohort,
            rest.repair_branches[a + ' feasible'] || 0,
            rest.feasible_in_target[a] || 0,
          ]),
        )
      : rest.arms
        ? table(
            ['Condition', 'Scheduled', 'Qualified', 'Yield'],
            Object.entries(rest.arms).map(([k, v]) => [
              k,
              v.planned,
              v.qualified,
              ((100 * v.qualified) / v.planned).toFixed(1) + '%',
            ]),
          )
        : '';
  const review = rest.verdict
    ? `<h3>${esc(rest.verdict)}</h3><p>${esc([...(rest.blocking || []), ...(rest.issues || [])].join(' · '))}</p>${rest.budget ? pre(rest.budget) : ''}`
    : '';
  return `${breakdown}${review}${stats({
    ...Object.fromEntries(
      Object.entries(rest)
        .filter(([, v]) => typeof v === 'number')
        .map(([k, v]) => [k.replaceAll('_', ' '), Math.round(v * 100) / 100]),
    ),
  })}${details('All reported metrics', pre(rest))}${cases ? details('Inspect solver records · ' + cases.length, pre(cases)) : ''}`;
}
async function openPage(id) {
  const r = (opened = await api('open', { id }));
  let controls = '';
  if (!r.historical) {
    const busy = job.running && job.run === id;
    if (busy) controls = btn('pause', 'Pause after current request');
    else if (r.recovery_blocker) controls = `<p class="notice">${esc(r.recovery_blocker)}</p>`;
    else if (r.state === 'frozen') controls = btn('launch', 'Start formal generation', true);
    else if (r.state === 'paused') controls = btn('resume', 'Resume', true);
    else if (['running', 'interrupted'].includes(r.state))
      controls =
        '<label>Reconciliation note (unknown deliveries count once and are never resent)<textarea id="reason"></textarea></label>' +
        btn('recover', 'Acknowledge and resume');
    else if (r.config.mode === 'formal')
      controls = `<p>${r.budget ? esc(r.budget.eligible + ' eligible · maximum ' + r.budget.hours.toFixed(2) + ' h · minimise cost with warm start') : 'Minimise capacity distortion at 89–91% utilisation'}</p>${r.state === 'complete' ? '' : '<label>Interrupted solver review<textarea id="reason"></textarea></label>'}${btn('reference', 'Run offline references')}`;
    else if (r.config.experiment === '02' && !r.review)
      controls =
        '<label>Document review of faults, slow forecast, disk and 189 h offline ceiling<textarea id="reason"></textarea></label>' +
        btn('review', 'Confirm review and compute budget');
  }
  const live = job.run === id && job.running;
  layout(live ? 'experiments' : null, 'Experiment ' + r.config.experiment, 'CLSP-ST  /  CURRENT RUN');
  if (live) {
    page.innerHTML = `<section class="stack"><div class="section-label">${esc(r.config.mode)} · In progress</div><h2>${esc(r.name || catalog.experiments[r.config.experiment])}</h2>
      <span>${esc(modelName(r.config.model))}</span><div><div id="live-stage"></div><progress id="live-progress" aria-label="Run progress"></progress></div>
      <small>${esc(r.location)}</small>${details('Settings & provenance', pre({ ...r, metrics: undefined }))}${controls}</section>`;
    bar();
    return;
  }
  const heading = title(r.name || r.id, `${r.config.experiment} · ${r.config.mode} · ${r.state}`);
  page.innerHTML = `${heading}<p>${esc(r.location)}</p><div class="row">${actions(r, false)}</div>
  <section class="panel"><h3>${esc(r.config.model)}</h3><p>${r.planned} scheduled · ${esc(r.completed ?? r.state)} ${esc(r.slot)}</p>
  ${r.error && !r.recovery_blocker ? `<p class="notice">${esc(r.error)}</p>` : ''}${details('Settings & provenance', pre({ ...r, metrics: undefined }))}${metrics(r)}</section><div class="actions">${controls}</div>`;
}

async function compare(id, other) {
  const r = catalog.runs.find((a) => a.id === id),
    choices = catalog.runs.filter(
      (a) =>
        a.id !== id && a.config.mode === r.config.mode && a.config.experiment === r.config.experiment,
    );
  page.innerHTML =
    title('Compare runs') +
    `<p>${id} · ${r.config.mode}. Compare denominators before outcomes. Repair cohorts vary across generators and are never paired by row.</p>` +
    (choices.length
      ? pick(
          'other',
          'Compare with',
          opt('', other, 'Choose a run') + choices.map((x) => opt(x.id, other, x.name || x.id)).join(''),
        )
      : '<p>No other runs of this phase yet.</p>');
  if (!choices.length) return;
  $('#other').onchange = () => (location.hash = 'compare/' + id + '/' + value('other'));
  if (other) {
    const [a, b] = await api('compare', { id, other });
    const field = (x) => ({
      ...x.config,
      revision: x.deployment?.revision || x.revision,
      planned: x.planned,
      completed: x.metrics?.generated ?? x.metrics?.requests,
      repairCohort: x.metrics?.repair_cohort,
    });
    const x = field(a),
      y = field(b);
    page.insertAdjacentHTML(
      'beforeend',
      table(
        ['Measure', a.id, b.id],
        Object.keys(x).map((k) => [k, x[k], y[k]]),
      ) +
        `<div class="grid">${[a, b].map((z) => `<div class="panel"><h3>${esc(z.name || z.id)}</h3>${metrics(z)}</div>`).join('')}</div>`,
    );
  }
}

async function render() {
  rememberMessage();
  page.oninput = null;
  preview = null;
  $('#error').textContent = '';
  const [key, id, extra] = (location.hash.slice(1) || 'home').split('/');
  if ([id, extra].some((x) => x && !/^[a-zA-Z0-9_-]+$/.test(x))) throw Error('Invalid route');
  if (!catalog || ['results', 'compare', 'new'].includes(key)) await refresh();
  if (['guide', 'how', 'results', 'compare'].includes(key)) layout(null);
  if (['home', 'text'].includes(key)) {
    layout('text', 'Test the Pipeline');
    textPage();
  } else if (key === 'new') await newPage(id, extra);
  else if (key === 'open') await openPage(id);
  else if (key === 'compare') await compare(id, extra);
  else if (key === 'how') page.innerHTML = await how(id);
  else if (key === 'experiments') {
    layout('experiments', 'Experiments');
    page.innerHTML = experiments();
  } else if (key === 'guide') page.innerHTML = guide();
  else if (key === 'results') {
    page.innerHTML = results(id);
    $('#search').oninput = (e) =>
      document
        .querySelectorAll('.run')
        .forEach(
          (x) =>
            (x.style.display = x.textContent.toLowerCase().includes(e.target.value.toLowerCase())
              ? ''
              : 'none'),
        );
  } else {
    location.hash = 'home';
    return;
  }
  if (!$('#answer')) window.scrollTo(0, 0);
  pose();
}
async function poll() {
  const next = await (await fetch('/api/job')).json();
  const changed = job.running && !next.running;
  job = next;
  bar();
  pose();
  if (changed) {
    if (job.run) {
      await refresh();
      if (catalog.runs.some((r) => r.id === job.run)) {
        if (location.hash === '#open/' + job.run) await openPage(job.run);
        else if (location.hash.startsWith('#new/')) location.hash = 'open/' + job.run;
      }
    }
    if (location.hash.startsWith('#results')) await render();
    if (job.error) {
      if (!job.run) await refresh();
      if (job.stage === 'text' && $('#composer')) compose();
      if ($('#launch') && job.run === draft?.id) $('#launch').innerHTML = btn('revise', 'Edit settings');
      fail(Error(job.error));
    }
    if (job.response && $('#reply')) reply(job.response);
  }
  if (
    job.run &&
    location.hash.startsWith('#results') &&
    !catalog.runs.some((r) => r.id === job.run) &&
    job.planned
  )
    await render();
  if (
    job.running &&
    job.run &&
    location.hash.startsWith('#new/') &&
    draft?.id === job.run &&
    job.planned
  )
    location.hash = 'open/' + job.run;
  if (job.running && job.run && location.hash === '#open/' + job.run && !$('#page [data-act="pause"]'))
    await openPage(job.run);
}
async function click(a) {
  if (a === 'tune') {
    const tune = $('.tune');
    tune.setAttribute('aria-expanded', String(tune.getAttribute('aria-expanded') !== 'true'));
    return;
  }
  if (a === 'reopen') {
    if (job.response) reply(job.response);
    else compose();
    return;
  }
  if (a === 'revise') {
    preview = null;
    $('#preview').replaceChildren();
    $('#launch').replaceChildren();
    $('.run-form').hidden = false;
    $('.run-form').scrollTop = 0;
    return;
  }
  if (a === 'connection') return showConnection();
  if (a === 'copy') {
    await navigator.clipboard.writeText($('#answer').textContent);
    $('[data-act=copy]').textContent = 'Copied';
    return;
  }
  if (a === 'edit' || a === 'clear') {
    if (a === 'clear') {
      $('#prompt').value = '';
      delete job.response;
      if (!catalog.demo) await api('clear');
    }
    if (!$('#composer')) return;
    compose();
    $('#prompt').focus();
    return;
  }
  if (a === 'preview') return preflight();
  if (a === 'pause') {
    await api(a, { id: opened.id });
    $('#job').textContent = 'Pausing after this request';
    return;
  }
  if (a === 'send') {
    if (!value('generationreason')) $('.tune').setAttribute('aria-expanded', 'true');
    if (!value('prompt').trim()) throw Error('Enter a message.');
    job = await api('text', { prompt: value('prompt'), generation: settings('generation'), model });
    waiting();
  } else if (['start', 'freeze'].includes(a)) {
    if (!preview) throw Error('Refresh preflight first');
    if (a === 'freeze' && !confirm('Draw and freeze the formal references? This cannot be undone.'))
      return;
    job = await api(a, preview);
    $('#launch').innerHTML = '<small>Preparing the run…</small>';
  } else {
    if (!confirm(`Confirm ${a} for ${opened.id}?`)) return;
    job = await api(a, {
      id: opened.id,
      seal: opened.seal,
      reason: $('#reason')?.value,
      budget: a === 'review' ? opened.metrics.budget : opened.budget,
    });
  }
  bar();
  pose();
}
page.onclick = async (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b) return;
  b.disabled = true;
  $('#error').textContent = '';
  try {
    await click(b.dataset.act);
  } catch (err) {
    fail(err);
  } finally {
    if (b.isConnected) b.disabled = false;
  }
};
$('#refresh').onclick = async () => {
  try {
    await refresh();
    if ($('#model')) {
      const c = { experiment: draft && !textMode() };
      for (const k of ['generation', 'repair'])
        if ($('#' + k + 'reason')) c[k] = { reasoning: value(k + 'reason') };
      deployment(c);
    }
    $('#profile').innerHTML = connectionInfo(selected());
  } catch (e) {
    fail(e);
  }
};
window.addEventListener('hashchange', () => render().catch(fail));
async function boot() {
  await refresh();
  await poll();
  await render();
  setInterval(() => poll().catch(fail), 1200);
}
boot().catch(fail);
