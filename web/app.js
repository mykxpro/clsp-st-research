// The studio API owns experiment state. The browser remembers the draft and the selected step.
const $ = (q) => document.querySelector(q);
const all = (q) => [...document.querySelectorAll(q)];
function icon(name) {
  return '<svg aria-hidden="true"><use href="/vendor/icons.svg#' + name + '"></use></svg>';
}
function icons() {
  all('[data-icon]').forEach((el) => (el.outerHTML = icon(el.dataset.icon)));
}
icons();
let scene;
import('./scene.js')
  .then((m) => {
    scene = m.createScene($('#view'));
    scene.express($('#view').dataset.mood || 'idle');
  })
  .catch((err) => {
    console.error(err);
    $('#fallback').hidden = false;
  });
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const codeName = (r) => r.filename.replace('.json', '');
const formatModel = (id) =>
  id
    .split('/')
    .pop()
    .replace(/^gpt-oss-(\d+)b-/i, 'GPT-OSS $1B · ');
const fmt = (x, n = 2) =>
  x === '' || x == null ? '—' : Number(x).toLocaleString('en-US', { maximumFractionDigits: n });
const button = (action, label, symbol = '', style = 'secondary') =>
  '<button type="button" class="' +
  style +
  '" data-action="' +
  action +
  '">' +
  (symbol ? icon(symbol) : '') +
  esc(label) +
  '</button>';
const option = (id, title, selected) =>
  '<option value="' +
  esc(id) +
  '" ' +
  (id === selected ? 'selected' : '') +
  '>' +
  esc(title) +
  '</option>';
const status = (r) =>
  '<span class="status ' + esc(r.feasibility) + '">' + esc(r.feasibility) + '</span>';
const defaultsKey = 'agentic-or-1';
const initialPrompt = $('#prompt').value;
let data,
  rows = [],
  online = false,
  models = [],
  room = 0,
  selected,
  job = {},
  draft = {},
  effortOverrides = {},
  message = '',
  lastToast,
  historyOpen = false,
  checking = false,
  previewId = 0;
const dialog = $('#modal');
async function api(url, body) {
  const res = await fetch(
    '/api/' + url,
    body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
      : {},
  );
  const json = await res.json();
  if (!res.ok) throw Error(json.error || 'Local studio unavailable.');
  return json;
}
function toast(text) {
  $('#toast').textContent = text;
  $('#toast').hidden = false;
  clearTimeout(lastToast);
  lastToast = setTimeout(() => ($('#toast').hidden = true), 5500);
}
function warn(e) {
  toast(e.message || String(e));
}
function openModal(title, content) {
  dialog.innerHTML =
    '<div class="row"><h2 id="modal-heading">' +
    esc(title) +
    '</h2>' +
    button('close', '', 'x', 'icon') +
    '</div><div class="stack">' +
    content +
    '</div>';
  dialog.querySelector('.icon').setAttribute('aria-label', 'Close');
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}
dialog.addEventListener('click', (event) => {
  if (event.target === dialog) {
    const b = dialog.getBoundingClientRect();
    if (
      event.clientX < b.left ||
      event.clientX > b.right ||
      event.clientY < b.top ||
      event.clientY > b.bottom
    )
      dialog.close();
  }
});
function formData() {
  return {
    model: $('#model').value,
    products: Number($('#products').value),
    periods: Number($('#periods').value),
    prompt: $('#prompt').value,
  };
}
// Controlled requests share the model picker but never send the manual brief.
function designFields() {
  const [products, periods] = $('#size').value.split('x').map(Number);
  return {
    mode: 'controlled',
    model: $('#model').value,
    series: $('#series').value.trim(),
    phase: $('#phase').value,
    seed: $('#seed').valueAsNumber,
    replicate: Number($('#replicate').value),
    products,
    periods,
    pressure: $('#pressure').value,
  };
}
function generationFields() {
  return $('#mode').value === 'controlled' ? designFields() : formData();
}
function updateMode() {
  const controlled = $('#mode').value === 'controlled';
  $('#controlled').disabled = $('#controlled').hidden = !controlled;
  $('#manualSize').hidden = $('.prompt-field').hidden = controlled;
  for (const id of ['#products', '#periods', '#prompt']) $(id).disabled = controlled;
}
function replicates(current) {
  const count = data.protocol.blocks[$('#phase').value];
  $('#replicate').innerHTML = Array.from({ length: count }, (_, i) =>
    option(i + 1, i + 1 + ' of ' + count, current),
  ).join('');
}
function setupDesign() {
  const protocol = data.protocol;
  if (!protocol) {
    $('#mode option[value=controlled]').disabled = true;
    return;
  }
  const saved = draft.controlled || {};
  $('#size').innerHTML = protocol.sizes
    .map(([n, t]) => option(n + 'x' + t, n + ' × ' + t, saved.products + 'x' + saved.periods))
    .join('');
  $('#pressure').innerHTML = protocol.bands
    .map((b) => option(b, effortName(b), saved.pressure))
    .join('');
  $('#phase').innerHTML = Object.keys(protocol.blocks)
    .map((k) => option(k, effortName(k), saved.phase))
    .join('');
  $('#series').value = saved.series || '';
  $('#seed').value = saved.seed ?? protocol.seed;
  replicates(saved.replicate);
  if (draft.mode === 'controlled') $('#mode').value = 'controlled';
  updateMode();
}
async function planAction(key) {
  if (!$('#generation').reportValidity()) return;
  const fields = designFields();
  if (key === 'controlledPreview') {
    const result = await api('prompt', fields);
    openModal('Controlled v1 · User prompt', '<pre id="preview">' + esc(result.prompt) + '</pre>');
  } else {
    const next = await api('next', fields);
    $('#size').value = next.products + 'x' + next.periods;
    $('#pressure').value = next.pressure;
    $('#replicate').value = next.replicate;
    save();
    toast('Plan row selected. Click Generate when ready.');
  }
}
function generationReadout(r) {
  const m = r.metrics;
  if (!r.design || !m || Number(r.attempt) !== 0) return '';
  const measures = [
    ['Nominal utilisation', fmt(100 * m.nominal_ratio) + '%'],
    ['Lot-for-lot pressure', fmt(100 * m.lot_for_lot_ratio) + '% · ' + m.realised_pressure],
    ['Target possible', m.target_possible],
    ['Period 1 margin', fmt(m.first_margin)],
  ];
  return (
    '<details class="generation-readout" open><summary>' +
    esc(
      r.design.version +
        ' · ' +
        r.design.series +
        ' · ' +
        r.design.pressure +
        ' #' +
        r.design.replicate,
    ) +
    '</summary>' +
    measures
      .map(
        ([name, value]) =>
          '<div class="row"><small>' + name + '</small><span>' + esc(value) + '</span></div>',
      )
      .join('') +
    (m.reason ? '<small>' + esc(m.reason) + '</small>' : '') +
    '</details>'
  );
}

function save() {
  if (!data) return;
  try {
    localStorage.setItem(
      defaultsKey,
      JSON.stringify({
        ...formData(),
        effortOverrides,
        mode: $('#mode').value,
        controlled: designFields(),
      }),
    );
  } catch {}
}
function fillModels(id) {
  const list = [
    ...new Set([data.defaults.model, ...models, ...data.defaults.thinkingModels, id].filter(Boolean)),
  ];
  $('#model').innerHTML = list.map((name) => option(name, formatModel(name), id)).join('');
  $('#model').title = $('#model').value;
  renderReasoning('generation');
}
async function checkMLX() {
  if (checking) return;
  checking = true;
  try {
    const c = await api('connection');
    online = c.online;
    if (online && models.join() !== c.models.join()) {
      models = c.models;
      fillModels($('#model').value);
    }
    $('#led').className = online ? 'online' : 'offline';
    $('#connection').textContent = online ? 'MLX online' : 'MLX offline';
  } catch {
    $('#led').className = 'offline';
    $('#connection').textContent = 'Disconnected';
    online = false;
  } finally {
    checking = false;
  }
}
function connectionModal() {
  const cmd =
    '~/clsp-st-research/.venv/bin/python -m mlx_lm server --model ' +
    ($('#model').value || data.defaults.model).replace(/[^a-zA-Z0-9_./-]/g, '') +
    ' --host 127.0.0.1 --port 8080';
  openModal(
    'Local model server',
    '<p>' +
      (online ? 'Connected to ' : 'Start MLX in Terminal, then check the connection to ') +
      esc(data.defaults.endpoint) +
      '.</p>' +
      (online
        ? '<div class="notice">' + models.map(esc).join('<br>') + '</div>'
        : '<pre id="copyText">' + esc(cmd) + '</pre>' + button('copy', 'Copy command', 'copy')) +
      button('check', 'Check connection', 'refresh-cw', 'primary'),
  );
}
function effortName(value) {
  return value ? value[0].toUpperCase() + value.slice(1) : 'Template default';
}

// Keep GPT-OSS overrides from older drafts. Qwen uses separate keys so switching
// the model or the experiment step never reinterprets a saved choice.
function reasoningControl(stage, model) {
  const thinking = data.defaults.thinkingModels.includes(model);
  if (!thinking && !model.toLowerCase().includes('gpt-oss')) return null;
  const key = thinking ? 'thinking-' + stage : stage;
  const custom = key in effortOverrides;
  const fallback = thinking ? null : data.defaults[stage];
  return {
    key,
    thinking,
    custom,
    fallback,
    value: custom ? effortOverrides[key] : fallback,
    label: thinking ? 'Thinking' : 'Reasoning effort',
    choices: thinking ? ['on', 'off'] : ['low', 'medium', 'high'],
  };
}
function renderReasoning(stage) {
  const container = $('#' + stage + 'Reasoning');
  if (!container) return;
  const model = $(stage === 'generation' ? '#model' : '#repairModel').value;
  const control = reasoningControl(stage, model);
  container.hidden = !control;
  if (!control) {
    container.replaceChildren();
    return;
  }
  const { key, thinking, custom, fallback, value, label, choices } = control;
  const options = thinking ? ['', ...choices] : choices;
  const hint = thinking
    ? ''
    : custom
      ? '<button type="button" class="link" data-reset-effort="' +
        key +
        '">Reset to ' +
        effortName(fallback) +
        '</button>'
      : '<small>Project default</small>';
  container.innerHTML =
    '<div class="row"><strong>' +
    label +
    '</strong>' +
    hint +
    '</div>' +
    '<div class="reasoning-options" role="group" aria-label="' +
    stage +
    ' ' +
    label +
    '">' +
    options
      .map(
        (n) =>
          '<button type="button" data-effort="' +
          n +
          '" aria-pressed="' +
          (n === (value || '')) +
          '">' +
          (n ? effortName(n) : 'Default') +
          '</button>',
      )
      .join('') +
    '</div>' +
    (!thinking && !value ? '<small>Using the model template default.</small>' : '');
  container.onclick = (event) => {
    const target = event.target.closest('button');
    if (!target) return;
    if (target.dataset.effort) effortOverrides[key] = target.dataset.effort;
    else delete effortOverrides[key];
    save();
    renderReasoning(stage);
    if (!event.detail) container.querySelector('[aria-pressed=true]')?.focus();
  };
}
function settingsModal() {
  const field = (stage, title, tokens, model) => {
    const control = reasoningControl(stage, model);
    const info = '<small>' + esc(formatModel(model)) + ' · ' + fmt(tokens) + ' token limit</small>';
    if (!control)
      return '<div class="field"><strong>' + title + ' · Model default</strong>' + info + '</div>';
    const { key, custom, value, fallback, thinking, choices } = control;
    const selected = custom ? value || '' : 'project';
    const defaultLabel = thinking ? 'Model default' : 'Project default · ' + effortName(fallback);
    return (
      '<div class="field"><label for="' +
      stage +
      'Effort">' +
      title +
      (thinking ? ' thinking' : ' effort') +
      '</label><div class="select">' +
      icon('cpu') +
      '<select id="' +
      stage +
      'Effort" data-setting="' +
      key +
      '">' +
      option('project', defaultLabel, selected) +
      choices.map((n) => option(n, effortName(n), selected)).join('') +
      (thinking ? '' : option('', 'Template default', selected)) +
      '</select>' +
      icon('chevron-down') +
      '</div>' +
      info +
      '</div>'
    );
  };
  const model = $('#model').value;
  const repairModel = !$('#details').hidden && $('#repairModel') ? $('#repairModel').value : model;
  openModal(
    'Experiment settings',
    '<p>Choices are saved in this browser for each model family and step. Project defaults come from clsp/llm.py.</p>' +
      field('generation', 'Generation', data.defaults.generationTokens, model) +
      field('repair', 'Repair', data.defaults.repairTokens, repairModel) +
      '<div class="notice">Up to ' +
      data.defaults.limit +
      ' repairs per original. Saved proposals and token-limit failures count toward this budget.</div>' +
      button('saveSettings', 'Save settings', 'check', 'primary'),
  );
}
function syncDimensions(text) {
  for (const key of ['products', 'periods']) {
    const match = text.match(new RegExp('(\\d+)\\s+' + key.slice(0, -1) + 's?\\b', 'i'));
    if (match) $('#' + key).value = Number(match[1]);
  }
}
function syncText() {
  for (const key of ['products', 'periods']) {
    const count = Number($('#' + key).value);
    if (count > 0)
      $('#prompt').value = $('#prompt').value.replace(
        new RegExp('\\b\\d+\\s+' + key.slice(0, -1) + 's?\\b', 'gi'),
        count + ' ' + (count === 1 ? key.slice(0, -1) : key),
      );
  }
}
function editPrompt() {
  openModal(
    'User prompt',
    '<textarea aria-label="User prompt" id="editPrompt" maxlength="12000">' +
      esc($('#prompt').value) +
      '</textarea><p>Write dimensions as “3 products” and “5 periods” to update the controls. The app adds the benchmark rules and JSON format.</p><details><summary>Full request preview</summary><pre id="preview"></pre></details><div class="actions">' +
      button('resetPrompt', 'Reset', 'rotate-ccw') +
      button('savePrompt', 'Apply prompt', 'check', 'primary') +
      '</div>',
  );
  dialog.querySelector('details').ontoggle = () => {
    if ($('#preview')) preview();
  };
  $('#editPrompt').oninput = () => {
    if (dialog.querySelector('details').open) preview();
  };
}
async function preview() {
  const n = ++previewId,
    opts = formData();
  opts.prompt = $('#editPrompt').value;
  for (const k of ['products', 'periods']) {
    const number = opts.prompt.match(new RegExp('(\\d+)\\s+' + k.slice(0, -1) + 's?\\b', 'i'));
    if (number) opts[k] = Number(number[1]);
  }
  try {
    const r = await api('prompt', opts);
    if (n === previewId && $('#preview')) $('#preview').textContent = r.prompt;
  } catch (e) {
    if ($('#preview')) $('#preview').textContent = e.message;
  }
}
function showWorkspace() {
  historyOpen = false;
  $('#workspace').hidden = false;
  $('#history').hidden = true;
  $('#workspaceNav').setAttribute('aria-pressed', 'true');
  $('#historyNav').setAttribute('aria-pressed', 'false');
  window.scrollTo(0, 0);
}
const stepByAction = { generate: 0, solve: 1, repair: 2 };
function go(n) {
  showWorkspace();
  room = n;
  rememberStep();
  $('#room-number').textContent = 'STEP 0' + (n + 1);
  $('#heading').textContent = ['Generation', 'Solver', 'Repair'][n];
  all('[data-room]').forEach((el) =>
    el.setAttribute('aria-pressed', String(Number(el.dataset.room) === n)),
  );
  renderPanel();
}
function choose(index) {
  const candidate = rows[index];
  if (!candidate?.active) return toast('This saved version is no longer available on disk.');
  selected = candidate;
  message = '';
  go(resultStep());
}
function pickCandidate() {
  const candidates = rows.filter((r) => r.active);
  if (!candidates.length) return '';
  return (
    '<div class="field"><label for="candidate">Candidate</label><div class="select">' +
    icon('file-json') +
    '<select id="candidate">' +
    candidates.map((r) => option(rows.indexOf(r), codeName(r), rows.indexOf(selected))).join('') +
    '</select>' +
    icon('chevron-down') +
    '</div></div>'
  );
}
function metrics(r) {
  const pairs = [
    ['Utilisation', fmt(r.utilisation_pct) + '%'],
    ['Objective', fmt(r.objective)],
    ['Products', r.num_products],
    ['Periods', r.num_periods],
  ];
  return (
    '<div class="statgrid">' +
    pairs
      .map(([label, val]) => '<div><small>' + esc(label) + '</small><b>' + esc(val) + '</b></div>')
      .join('') +
    '</div>'
  );
}
// Keep the selected version across refreshes without re-running a request.
function rememberStep() {
  try {
    sessionStorage.setItem(
      'studio-step',
      JSON.stringify({
        room,
        jobId: job.running ? job.id : undefined,
        filename: selected?.filename,
        digest: selected?.input_sha256,
      }),
    );
  } catch {}
}
function resultStep() {
  return selected?.latest && selected?.feasibility === 'Infeasible' && selected.iis ? 2 : 1;
}
function express(mood, words) {
  const view = $('#view'),
    speech = $('#speech');
  view.dataset.mood = mood;
  if (speech.textContent !== words) speech.textContent = words;
  speech.classList.toggle('thinking', Boolean(job.running));
  scene?.express(mood);
}
function displayAssistant() {
  const r = selected;
  if (job.running) {
    const text = { generate: 'Thinking', solve: 'Checking feasibility', repair: 'Working on a repair' };
    return express(job.stage, text[job.stage]);
  }
  if (room === 0 || !r) return express('idle', 'Ready when you are!');
  if (r.feasibility === 'Feasible') return express('happy', 'Yes! It’s feasible!');
  if (r.feasibility === 'Infeasible') {
    if (!r.latest) return express('sad', 'Uh-oh! Try the latest version.');
    if (r.used >= data.defaults.limit) return express('sad', 'No attempts left. Let’s start fresh.');
    if (!r.iis) return express('sad', 'Let’s refresh the IIS.');
    return express('sad', 'Uh-oh! Let’s repair it.');
  }
  if (r.feasibility === 'Pending')
    return express(
      'ready',
      Number(r.attempt) ? 'Repair ready! Let’s test it.' : 'Ready! Let’s solve it.',
    );
  express('ready', 'Let’s check again.');
}
function repairOptions(r) {
  const limit = data.defaults.limit;
  const markers = Array.from(
    { length: limit },
    (_, i) => '<i class="' + (i < r.used ? 'spent' : '') + '"></i>',
  ).join('');
  let result =
    '<div class="attempts"><div class="row"><strong>Repair attempts</strong><small>' +
    r.used +
    ' of ' +
    limit +
    ' used</small></div><div class="marks">' +
    markers +
    '</div></div>';
  if (r.used >= limit)
    return (
      result +
      '<div class="notice">All ' +
      limit +
      ' attempts used. The result is recorded in History.</div>'
    );
  if (!r.iis) return result;
  const model = r.llm_model || $('#model').value;
  return (
    result +
    '<div class="field"><label for="repairModel">Repair model</label><div class="select">' +
    icon('cpu') +
    '<select id="repairModel">' +
    [
      ...new Set(
        [
          model,
          ...models,
          ...data.defaults.thinkingModels,
          data.defaults.model,
          $('#model').value,
        ].filter(Boolean),
      ),
    ]
      .map((id) => option(id, formatModel(id), model))
      .join('') +
    '</select>' +
    icon('chevron-down') +
    '</div><small>Use the raw IIS to adjust only the capacities.</small></div><div class="field" id="repairReasoning" hidden></div>'
  );
}
function renderPanel() {
  const busy = Boolean(job.running),
    panel = $('#details'),
    r = selected;
  displayAssistant();
  for (const btn of all('[data-room]')) {
    const n = +btn.dataset.room;
    btn.disabled = busy || (n > 0 && !r) || (n === 2 && r?.feasibility !== 'Infeasible');
  }
  $('#generation').hidden = room !== 0 || busy;
  panel.hidden = room === 0 || busy;
  $('#progress').hidden = !busy;
  if (busy) {
    renderProgress();
    return;
  }
  if (room === 0) return;
  if (!r) {
    panel.innerHTML = button('home', 'New instance', 'plus', 'primary');
    return;
  }
  const bad = r.feasibility === 'Infeasible',
    pending = r.feasibility === 'Pending',
    repaired = Number(r.attempt) > 0;
  const canRepair = bad && r.iis && r.latest && r.used < data.defaults.limit;
  const needsSolve =
    (!bad && r.feasibility !== 'Feasible') || (bad && !r.iis && r.used < data.defaults.limit);
  const title = pending
    ? repaired
      ? 'Repair saved'
      : 'Instance saved'
    : room === 2
      ? 'Capacity repair'
      : 'Solver result';
  let html = '<div class="panel-top"><h2>' + title + '</h2>' + status(r) + '</div>';
  if (message) html += '<div class="error">' + esc(message) + '</div>';
  html += pickCandidate() + generationReadout(r);
  if (room === 1) {
    html +=
      metrics(r) +
      '<div class="stack"><div class="row"><small>Model</small><span class="mono">' +
      esc(formatModel(r.llm_model || 'Unknown')) +
      '</span></div>' +
      '<div class="row"><small>Total tokens</small><span class="mono">' +
      fmt(r.total_tokens) +
      '</span></div>';
    if (!pending)
      html +=
        '<div class="row"><small>Gurobi time</small><span class="mono">' +
        (r.solve_seconds ? fmt(r.solve_seconds, 4) + ' s' : '—') +
        '</span></div>';
    if (repaired)
      html +=
        '<div class="row"><small>Repair attempt</small><span class="mono">' +
        r.attempt +
        ' / ' +
        data.defaults.limit +
        '</span></div>';
    html += '</div>';
  }
  if (!r.latest)
    html +=
      '<div class="notice">A newer version is available. You can repair only the latest version.</div>';
  else if (bad) html += repairOptions(r);
  if (needsSolve && !pending)
    html += '<div class="notice">Run Gurobi to update the result and diagnostics.</div>';
  html +=
    '<div class="actions">' +
    button('json', 'Instance', 'file-json') +
    (r.iis
      ? button('iis', 'Raw IIS', 'file-text')
      : r.feasibility === 'Feasible'
        ? button('solve', 'Solve again', 'refresh-cw')
        : '') +
    '</div>';
  if (!r.latest) html += button('latest', 'Open latest version', 'arrow-right', 'primary');
  else if (needsSolve)
    html += button(
      'solve',
      repaired ? 'Test repaired instance' : 'Solve instance',
      'scan-line',
      'primary',
    );
  else if (canRepair) html += button('repair', 'Repair instance', 'wrench', 'primary');
  else html += button('home', 'New instance', 'plus', 'primary');
  panel.innerHTML = html;
  renderReasoning('repair');
}
function renderProgress() {
  const stage = job.stage;
  const title =
    stage === 'solve'
      ? 'Solving instance'
      : stage === 'repair'
        ? 'Repairing capacity'
        : 'Generating instance';
  const info =
    stage === 'solve'
      ? 'Gurobi is checking feasibility.'
      : stage === 'repair'
        ? 'The model is using the raw IIS to propose new capacities.'
        : 'I’m building the instance. You can solve it once it’s saved.';
  $('#progress').innerHTML =
    '<div class="stack"><div class="row"><span class="spinner">' +
    icon('loader-circle') +
    '</span><span class="mono" id="timer"></span></div><div><h2>' +
    title +
    '</h2><p>' +
    info +
    '</p></div>' +
    (job.filename ? '<span class="mono">' + esc(job.filename) + '</span>' : '') +
    '<small>Results are recorded automatically. You can browse history while this runs.</small>' +
    button('history', 'View history', 'history') +
    '</div>';
  updateTimer();
}
function updateTimer() {
  if ($('#timer'))
    $('#timer').textContent = Math.max(0, Math.floor(Date.now() / 1000 - job.started)) + ' s';
}
function renderHistory(filter = '') {
  const query = filter.trim().toLowerCase();
  const found = rows.filter((r) =>
    [r.filename, r.llm_model, r.feasibility].join(' ').toLowerCase().includes(query),
  );
  const table = (headers, body) =>
    '<div class="sheet"><table><thead><tr>' +
    headers.map((h) => '<th>' + h + '</th>').join('') +
    '</tr></thead><tbody>' +
    body +
    '</tbody></table></div>';
  const body = found
    .map(
      (r) =>
        '<tr data-index="' +
        rows.indexOf(r) +
        '"><td><button>' +
        esc(codeName(r)) +
        icon('arrow-up-right') +
        '</button></td><td>' +
        status(r) +
        '</td><td>' +
        r.num_products +
        ' × ' +
        r.num_periods +
        '</td><td>' +
        fmt(r.utilisation_pct) +
        '%</td><td>' +
        fmt(r.objective) +
        '</td><td>' +
        esc(formatModel(r.llm_model || 'Unknown')) +
        '</td><td>' +
        esc(r.reasoning_effort || '—') +
        '</td><td>' +
        fmt(r.total_tokens) +
        '</td></tr>',
    )
    .join('');
  let html = body
    ? table(
        ['Instance', 'Result', 'Size', 'Utilisation', 'Objective', 'Model', 'Reasoning', 'Tokens'],
        body,
      )
    : '<p>No matching candidates.</p>';
  const failed = data.failures.filter((f) =>
    [f.input, f.model, 'token limit'].join(' ').toLowerCase().includes(query),
  );
  if (failed.length)
    html +=
      '<h3>Token-limit failures</h3><br>' +
      table(
        ['Input', 'Attempt', 'Model', 'Reasoning', 'Token limit'],
        failed
          .map(
            (f) =>
              '<tr><td>' +
              esc(f.input) +
              '</td><td>' +
              f.repair_attempt +
              '</td><td>' +
              esc(formatModel(f.model || 'Unknown')) +
              '</td><td>' +
              esc(f.reasoning_effort || '—') +
              '</td><td>' +
              fmt(f.max_tokens) +
              '</td></tr>',
          )
          .join(''),
      );
  $('#table').innerHTML = html;
}
async function historyView() {
  historyOpen = true;
  $('#workspace').hidden = true;
  $('#history').hidden = false;
  $('#workspaceNav').setAttribute('aria-pressed', 'false');
  $('#historyNav').setAttribute('aria-pressed', 'true');
  $('#history').innerHTML =
    '<div class="row"><h1>Experiment history</h1><div class="actions"><div class="search">' +
    icon('search') +
    '<input id="filter" type="search" aria-label="Search history" placeholder="Search history"></div><a class="secondary" id="csv" href="/api/results.csv" download="experiment_results.csv">' +
    icon('download') +
    'Export CSV</a></div></div><div id="table"></div>';
  $('#filter').oninput = (e) => renderHistory(e.target.value);
  await loadData();
  if (historyOpen) {
    $('#csv').hidden = !rows.length;
    renderHistory($('#filter').value);
  }
}
async function inspect(kind) {
  const r = selected;
  const result = await api('detail/' + encodeURIComponent(r.filename));
  if (result.digest !== r.input_sha256) throw Error('The saved file has changed. Refresh history.');
  const raw =
    kind === 'iis'
      ? result.iis
      : kind === 'savedPrompt'
        ? r.user_prompt
        : JSON.stringify(result.instance, null, 2);
  if (!raw) throw Error('No current report. Run the solver again.');
  openModal(
    kind === 'iis' ? 'Raw IIS' : kind === 'savedPrompt' ? 'Generation prompt' : 'Instance data',
    '<small>' +
      esc(r.filename) +
      ' · ' +
      esc(r.reasoning_effort || 'Default') +
      ' reasoning · ' +
      fmt(r.completion_tokens) +
      ' completion tokens</small><pre id="copyText">' +
      esc(raw) +
      '</pre><div class="actions">' +
      button('copy', 'Copy', 'copy') +
      (kind === 'json' && r.user_prompt ? button('savedPrompt', 'View prompt', 'file-text') : '') +
      '</div>',
  );
}
async function loadData(newName) {
  data = await api('state');
  rows = data.rows;
  selected =
    rows.find((r) => r.active && r.filename === (newName || selected?.filename)) ||
    rows.find((r) => r.active);
}
// A worker outlives the browser tab. Poll its current stage and reload the
// authoritative CSV and event history once it finishes.
let polling,
  timer,
  submitting = false;
async function poll() {
  if (polling || submitting) return;
  clearTimeout(timer);
  polling = true;
  try {
    const next = await api('job');
    if (submitting) return;
    if (next.running || job.running || next.id !== job.id) {
      const changed = job.stage !== next.stage || !job.running;
      if (next.running) {
        job = next;
        if (changed && !historyOpen) go(stepByAction[job.stage] ?? 0);
        else if (!historyOpen) updateTimer();
      } else {
        // Keep polling if the connection drops while fetching the saved result.
        await loadData(next.filename);
        job = next;
        message = job.error || '';
        const resultRoom = job.error && job.stage === 'generate' ? 0 : resultStep();
        room = resultRoom;
        rememberStep();
        if (historyOpen) {
          renderHistory($('#filter').value);
          $('#csv').hidden = !rows.length;
          toast(message || 'Experiment recorded.');
        } else if (job.error && job.stage === 'generate') {
          go(0);
          openModal(
            'Generation stopped',
            '<p>' + esc(message) + '</p>' + button('close', 'Return to prompt', '', 'primary'),
          );
        } else go(resultRoom);
      }
    }
  } catch (e) {
    if (job.running) toast('Reconnecting to the studio…');
  } finally {
    polling = false;
    timer = setTimeout(poll, job.running ? 850 : 3500);
  }
}
async function start(action) {
  if (job.running || !data) return;
  const opts = action === 'generate' ? generationFields() : formData();
  if (action !== 'solve' && !online) {
    await checkMLX();
    if (!online) return connectionModal();
  }
  if (job.running) return;
  if (action !== 'generate') {
    opts.filename = selected.filename;
    opts.digest = selected.input_sha256;
  }
  if (action === 'repair') opts.model = $('#repairModel').value;
  if (action !== 'solve') {
    const stage = action === 'generate' ? 'generation' : 'repair';
    const control = reasoningControl(stage, opts.model);
    // Omit inherited settings. A null override explicitly selects the template.
    if (control?.custom) opts[stage] = control.value;
  }
  message = '';
  job = { running: true, stage: action, started: Date.now() / 1000 };
  go(stepByAction[action]);

  submitting = true;
  try {
    job = await api('run', { ...opts, action });
    rememberStep();
  } catch (e) {
    job = { running: false };

    renderPanel();
    throw e;
  } finally {
    submitting = false;
    poll();
  }
}
async function action(key) {
  switch (key) {
    case 'home':
      message = '';
      go(0);
      break;
    case 'workspace':
      showWorkspace();
      go(job.running ? (stepByAction[job.stage] ?? 0) : room);
      break;
    case 'history':
      await historyView();
      break;
    case 'connection':
      connectionModal();
      break;
    case 'check':
      await checkMLX();
      connectionModal();
      break;
    case 'settings':
      settingsModal();
      break;
    case 'saveSettings':
      for (const field of dialog.querySelectorAll('[data-setting]')) {
        const key = field.dataset.setting;
        if (field.value === 'project') delete effortOverrides[key];
        else effortOverrides[key] = field.value || null;
      }
      save();
      renderReasoning('generation');
      renderReasoning('repair');
      dialog.close();
      toast('Settings saved');
      break;
    case 'close':
      dialog.close();
      break;
    case 'controlledPreview':
    case 'nextPlan':
      await planAction(key);
      break;
    case 'prompt':
      editPrompt();
      break;
    case 'resetPrompt':
      $('#editPrompt').value = initialPrompt;
      $('#editPrompt').oninput();
      break;
    case 'savePrompt':
      if (!$('#editPrompt').value.trim()) return $('#editPrompt').focus();
      $('#prompt').value = $('#editPrompt').value;
      syncDimensions($('#prompt').value);
      save();
      dialog.close();
      break;
    case 'copy':
      await navigator.clipboard.writeText($('#copyText').textContent);
      dialog.querySelector('[data-action=copy]').textContent = 'Copied';
      break;
    case 'json':
    case 'iis':
    case 'savedPrompt':
      await inspect(key);
      break;
    case 'solve':
    case 'repair':
      await start(key);
      break;
    case 'latest':
      choose(rows.findIndex((r) => r.active && r.latest && r.experiment === selected.experiment));
      break;

    case 'expand': {
      const full = $('#workspace').classList.toggle('expanded');
      $('#expand').innerHTML = icon(full ? 'minimize' : 'maximize');
      $('#expand').title = full ? 'Exit expanded view' : 'Expand scene';
      $('#expand').setAttribute('aria-label', $('#expand').title);
      break;
    }
    case 'reset':
      scene?.reset();
      break;
  }
}
document.addEventListener('click', (e) => {
  const target = e.target.closest('[data-action],[data-index],[data-room],[data-step]');
  if (!target || (!data && target.dataset.action !== 'close')) return;
  if (target.dataset.action) action(target.dataset.action).catch(warn);
  if (target.dataset.index != null) choose(+target.dataset.index);
  if (target.dataset.room != null) {
    const next = +target.dataset.room;
    message = '';
    go(next);
  }
  if (target.dataset.step) {
    const field = target.parentElement.querySelector('input');
    field.stepUp(Number(target.dataset.step));
    syncText();
    save();
  }
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !dialog.open && $('#workspace').classList.contains('expanded'))
    action('expand');
});
$('#generation').addEventListener('input', (e) => {
  if (e.target.id === 'mode') updateMode();
  if (e.target.id === 'phase') replicates(1);
  if (e.target.id === 'prompt') syncDimensions(e.target.value);
  else if (['periods', 'products'].includes(e.target.id)) syncText();
  if (e.target.id === 'model') {
    e.target.title = e.target.value;
    renderReasoning('generation');
  }
  save();
});
$('#generation').onsubmit = (e) => {
  e.preventDefault();
  start('generate').catch(warn);
};
$('#details').onchange = (e) => {
  if (e.target.id === 'repairModel') renderReasoning('repair');
  if (e.target.id === 'candidate') {
    selected = rows[Number(e.target.value)];
    message = '';
    go(resultStep());
  }
};
async function init() {
  await loadData();
  try {
    draft = JSON.parse(localStorage.getItem(defaultsKey)) || {};
  } catch {}
  for (const k of ['prompt', 'products', 'periods']) if (draft[k]) $('#' + k).value = draft[k];
  // Old drafts copied "low" automatically even on a simple prompt edit.
  // Preserve other intentional selections, including the template default.
  for (const stage of ['generation', 'repair']) {
    const value = draft.effortOverrides ? draft.effortOverrides[stage] : draft[stage];
    const key = 'thinking-' + stage;
    const thinking = draft.effortOverrides?.[key];
    if (['on', 'off'].includes(thinking)) effortOverrides[key] = thinking;
    if (!draft.effortOverrides && value === 'low') continue;
    if (['low', 'medium', 'high', null].includes(value)) effortOverrides[stage] = value;
  }
  setupDesign();
  fillModels(draft.model || data.defaults.model);
  await checkMLX();
  setInterval(checkMLX, 15000);
  job = await api('job');
  let prior;
  try {
    prior = JSON.parse(sessionStorage.getItem('studio-step'));
  } catch {}
  const saved = rows.find(
    (r) => r.active && r.filename === prior?.filename && r.input_sha256 === prior?.digest,
  );
  if (job.running) {
    go(stepByAction[job.stage] ?? 0);
  } else if (job.id && job.id === prior?.jobId) {
    // The request finished while this tab was reloading.
    await loadData(job.filename);
    message = job.error || '';
    if (job.error && job.stage === 'generate') {
      go(0);
      toast(message);
    } else go(resultStep());
  } else if (saved && prior.room) {
    selected = saved;
    go(resultStep());
  } else if (selected?.latest && selected.feasibility === 'Pending' && prior?.room !== 0) {
    go(1);
  } else go(0);
  poll();
}
init().catch(warn);
