const $ = (id) => document.getElementById(id);
const labels = { A: "Basic", B: "Raw IIS", C: "Enhanced" };
const defaults = {
  historical: "p03-history",
  pilot: "p03-generation",
  formal: "formal-01",
};
const failed = ["invalid_json", "invalid_schema", "truncated"];
const pretty = (s) => s.replaceAll("_", " ");
const pct = (n) => (n == null ? "—" : n.toFixed(2) + "%");
const seconds = (n) => (n == null ? "—" : n.toFixed(1) + " s");
const ratio = (a, b) => a + " / " + b;
const dim = (s) => s.replace("x", " × ");
let data,
  config,
  busy = false;
function node(tag, text, cls) {
  const x = document.createElement(tag);
  x.textContent = text;
  if (cls) x.className = cls;
  return x;
}
function table(id, head, rows) {
  const t = $(id);
  t.replaceChildren();
  const header = t.createTHead().insertRow();
  for (const name of head) header.append(node("th", name));
  const body = t.createTBody();
  for (const fields of rows) {
    const tr = body.insertRow();
    for (const field of fields) tr.insertCell().append(field ?? "—");
  }
  if (!rows.length) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = head.length;
    cell.textContent = "No matching records yet.";
  }
}
function tab(work) {
  const jump = data.resume || data.next;
  $("resume").hidden = !jump || (work && jump === data.case);
  $("work").hidden = !work;
  $("results").hidden = work;
  $("workTab").setAttribute("aria-pressed", work);
  $("resultsTab").setAttribute("aria-pressed", !work);
}
function openCase(key) {
  load("view", key, null, true);
  $("content").scrollIntoView({ block: "start" });
}
function renderCases() {
  const filter = $("filter").value;
  const rows = data.slots.filter(
    (r) =>
      filter === "all" ||
      (filter === "failed"
        ? failed.includes(r.status)
        : filter === "needs_work"
          ? r.needs_work
          : r.status === filter),
  );
  const paired = config.kind !== "pilot";
  const heads = [
    "Case",
    "Source",
    "Original",
    "Nominal",
    ...(paired
      ? ["A · Basic", "B · Raw IIS", "C · Enhanced", "Reference"]
      : ["In band", "Pilot ranges", "P1 margin", "Time"]),
  ];
  table(
    "cases",
    heads,
    rows.map((r) => {
      const button = node("button", r.case + " ↗");
      button.onclick = () => openCase(r.case);
      const cells = [
        button,
        r.label
          ? r.label + " · " + r.products + "×" + r.periods
          : r.source_mode,
        pretty(r.status),
        pct(r.utilisation_pct),
      ];
      if (!paired) {
        const yesNo = (x) => (x == null ? "—" : x ? "Yes" : "No");
        return [
          ...cells,
          yesNo(r.target),
          yesNo(r.domain),
          r.first_margin,
          seconds(r.seconds),
        ];
      }
      for (const a of Object.keys(labels)) {
        const b = r.repairs[a];
        cells.push(
          !b
            ? "—"
            : b.status === "feasible"
              ? node(
                  "span",
                  pct(b.utilisation_pct) + (b.joint ? " · joint" : ""),
                  b.joint ? "hit" : "",
                )
              : pretty(b.status) + " · " + b.calls + "/3",
        );
      }
      return [...cells, r.reference];
    }),
  );
}
function renderGeneration(s) {
  const pilot = config.kind === "pilot";
  const groups = pilot ? s.generation_by_size : s.generation;
  $("groupTitle").textContent = pilot
    ? "Generation by size"
    : "Generation by prompt";
  $("bars").replaceChildren();
  for (const [label, r] of Object.entries(groups)) {
    const row = node("div", "", "barrow");
    const track = node("div", "", "track");
    const pending =
      r.planned -
      r.solved -
      failed.reduce((sum, key) => sum + (r.outcomes[key] || 0), 0);
    const counts = [
      r.feasible,
      r.infeasible,
      r.planned - r.solved - pending,
      pending,
    ];
    for (const [i, n] of counts.entries()) {
      const part = node("span", n > 0 && n / r.planned >= 0.07 ? n : "");
      part.style.width = (100 * n) / r.planned + "%";
      part.title =
        n +
        " " +
        ["feasible", "infeasible", "generation failed", "pending or unstarted"][
          i
        ];
      track.append(part);
    }
    row.append(
      node("strong", dim(label)),
      track,
      node("span", seconds(r.mean_seconds) + " avg"),
    );
    $("bars").append(row);
  }
  const lines = (groups) =>
    Object.entries(groups).map(([label, r]) => [
      dim(label),
      ratio(r.started, r.planned),
      r.structural,
      r.unique_physical,
      r.feasible,
      r.infeasible,
      r.target,
      r.joint,
      r.shortages,
      r.truncated,
      seconds(r.mean_seconds),
    ]);
  table(
    "overview",
    [
      "Group",
      "Started",
      "Valid",
      "Distinct",
      "Feasible",
      "Infeasible",
      "In band",
      "Joint",
      "P1 short",
      "Token stops",
      "Mean time",
    ],
    [...(pilot ? lines(s.generation_by_size) : []), ...lines(s.generation)],
  );
}
function renderRepairs(s) {
  table(
    "comparison",
    [
      "Feedback",
      "Eligible",
      "Resolved",
      "Recovered",
      "First call",
      "Joint",
      "Calls",
      "Token stops",
      "Mean deviation",
    ],
    Object.entries(s.rq1.all_requests).map(([a, r]) => {
      const dev = s.rq2_quality[a].deviation_pp.mean;
      return [
        a + " · " + labels[a],
        r.eligible,
        r.resolved,
        r.recovered,
        r.first_call,
        r.joint,
        r.calls,
        r.truncated,
        dev == null ? "—" : dev.toFixed(2) + " pp",
      ];
    }),
  );
  table(
    "pairs",
    [
      "Contrast",
      "Paired",
      "Both",
      "Left only",
      "Right only",
      "Neither",
      "Difference",
      "Exact p",
      "Holm p",
    ],
    Object.entries(s.rq3_representatives).map(([k, r]) => [
      k.replace("-", " vs "),
      r.n,
      r.both,
      r.left_only,
      r.right_only,
      r.neither,
      r.difference_pp == null ? "—" : r.difference_pp.toFixed(2) + " pp",
      r.exact_p?.toPrecision(3),
      r.holm_p?.toPrecision(3),
    ]),
  );
  $("inference").textContent =
    "Feasibility recovery, left minus right. C vs A is primary. " +
    (s.inference === "formal"
      ? "Secondary comparisons use Holm correction."
      : "Descriptive results only. Unresolved pairs are excluded.");
}
function dashboard(v) {
  const s = v.summary,
    g = s.generation_total,
    h = config.kind === "historical";
  const rs = Object.values(s.rq1.all_requests);
  const sum = (k) => rs.reduce((total, x) => total + x[k], 0);
  const n = h ? sum("resolved") : g.started,
    total = h ? s.planned_historical_branches : g.planned;
  $("heading").textContent = h
    ? "Historical repairs"
    : config.kind === "pilot"
      ? "Generation pilot"
      : "Formal experiment · " + dim(config.size);
  $("progressLabel").textContent =
    ratio(n, total) + (h ? " branches resolved" : " requests started");
  $("progress03").max = total || 1;
  $("progress03").value = n;
  const metrics = h
    ? [
        ["Recovered", ratio(sum("recovered"), n)],
        ["Joint success", ratio(sum("joint"), n)],
        ["Model calls", sum("calls")],
        ["Token stops", sum("truncated")],
        ["Optimal references", s.reference_counts.optimal || 0],
      ]
    : [
        ["Valid / started", ratio(g.structural, n)],
        ["Distinct inputs", g.unique_physical],
        ["Feasible / solved", ratio(g.feasible, g.solved)],
        ["In band / valid", ratio(g.target, g.structural)],
        ["Joint / started", ratio(g.joint, n)],
      ];
  $("metrics").replaceChildren(
    ...metrics.map(([k, val]) => {
      const block = node("div", "");
      block.append(node("span", k), node("strong", val));
      return block;
    }),
  );
  $("readout").textContent = h
    ? "A repair can restore feasibility and still miss the 89–91% target. The original keeps its infeasible status."
    : !n
      ? "Preview only. Open the case workspace to inspect the first prompt."
      : g.infeasible +
        " infeasible · " +
        g.unresolved_or_pending +
        " awaiting a conclusive solve · " +
        (g.saved - g.within_ranges) +
        " outside prompt ranges · " +
        g.truncated +
        (g.truncated === 1 ? " token stop. " : " token stops. ") +
        (config.kind === "pilot"
          ? "This pilot ends after generation and solving."
          : "Proven infeasible originals enter all three repair arms.");
  $("generation").hidden = h;
  $("repairs").hidden = config.kind === "pilot";
  if (!h) renderGeneration(s);
  if (config.kind !== "pilot") renderRepairs(s);
  renderCases();
  $("summary").textContent = JSON.stringify(s, null, 2);
}
function workspace(v) {
  const row = v.slots.find((x) => x.case === v.case),
    h = config.kind === "historical";
  $("case").replaceChildren(
    ...v.slots.map(
      (x) =>
        new Option(
          [x.case, x.label || x.source_mode, pretty(x.status)].join(" · "),
          x.case,
        ),
    ),
  );
  $("case").value = v.case;
  $("arm").value = v.arm;
  $("armField").hidden = !v.outcomes.length;
  $("title").textContent = "Original " + v.case + " · " + pretty(v.status);
  const parts = [];
  if (!h)
    parts.push(
      row.label +
        " · " +
        row.products +
        " × " +
        row.periods +
        " · Replicate " +
        row.replicate,
    );
  if (v.original_capacity)
    parts.push(
      "Capacity [" +
        v.original_capacity.join(", ") +
        "] · " +
        pct(row.utilisation_pct) +
        " nominal",
    );
  if (row.order.length)
    parts.push(
      "Repair order " + row.order.join(" → ") + " · Up to three calls per arm",
    );
  $("info").textContent = parts.join("\n");
  $("arms").replaceChildren(
    ...v.outcomes.map((r) => {
      const b = node("button", "");
      b.setAttribute("aria-pressed", r.arm === v.arm);
      b.append(
        node("strong", r.arm + " · " + labels[r.arm]),
        node("span", pretty(r.status) + " · " + r.calls + "/3 calls"),
      );
      if (r.recovered)
        b.append(
          node(
            "span",
            pct(r.utilisation_pct) +
              (r.joint ? " · joint success" : " · outside target"),
            r.joint ? "hit" : "",
          ),
          node("span", "Max change " + pct(100 * r.max_change)),
        );
      b.onclick = () => load("view", v.case, r.arm, true);
      return b;
    }),
  );
  $("next").hidden = !v.next || v.next === v.case;
  $("generate03").hidden = h || v.next !== v.case;
  $("generate03").textContent =
    config.kind === "formal" && !v.started
      ? "Review and start…"
      : "Generate once";
  $("solve03").hidden =
    !!row.error || !(v.status === "pending" || (h && v.status === "unstarted"));
  $("repair03").hidden = !v.active || v.active !== v.arm || !!v.error;
  $("repair03").textContent = "Repair " + v.arm + " once and solve";
  $("oracle").hidden =
    !v.outcomes.length || ["optimal", "impossible"].includes(row.reference);
  const ref = v.outcomes[0]?.minimum;
  let guide = "";
  if (row.error) guide = row.error;
  else if (row.message || failed.includes(row.status))
    guide =
      (row.message || "The completion reached its token limit.") +
      " This slot is recorded. No replacement request will be sent.";
  else if (!$("solve03").hidden)
    guide = "Solve the original with Gurobi. This step uses no model calls.";
  else if (v.outcomes.length) {
    guide = v.active
      ? "Next repair is arm " +
        v.active +
        ", call " +
        (v.outcomes.find((x) => x.arm === v.active).calls + 1) +
        " of 3. Each arm starts from the original."
      : v.outcomes.every((x) => x.recovered != null)
        ? "All three arms finished."
        : "Unresolved call or solve. Review the saved attempt before using CLI recovery.";
    if (ref != null)
      guide +=
        " Minimum possible maximum capacity change for an in-band repair is " +
        pct(100 * ref) +
        ".";
    else if (row.reference === "pending")
      guide += " Compute the reference separately with Gurobi.";
    else guide += " Reference status · " + row.reference + ".";
  } else if (row.status === "infeasible")
    guide = "Generation-only pilot. This infeasible result has been recorded.";
  else if (row.status === "feasible")
    guide =
      "Original solved. " +
      (row.target
        ? "Feasible and in band."
        : "Feasible but outside the target band.");
  else if (row.status === "unstarted")
    guide = "Inspect the prompt below. Generation uses one live MLX request.";
  else guide = "Check the saved result before using CLI recovery.";
  $("guidance").textContent = v.error || guide;
  $("past").hidden = !v.attempts.length;
  table(
    "attempts",
    [
      "Arm",
      "Call",
      "Proposed capacities",
      "Outcome",
      "Completion tokens",
      "Time",
    ],
    v.attempts.map((r) => [
      r.arm,
      r.attempt,
      (r.proposal || r.invalid_vector)?.join(", "),
      pretty(r.outcome),
      r.completion_tokens,
      seconds(r.seconds),
    ]),
  );
  $("previewLabel").textContent = v.preview.prompt
    ? (v.preview.request_id
        ? "Last submitted prompt · "
        : "Prompt preview · ") +
      (v.outcomes.length ? "Arm " + v.arm : row.label)
    : "Source and scheduled order";
  $("preview").textContent =
    v.error ||
    (v.preview.prompt
      ? v.preview.system + "\n\n" + v.preview.prompt
      : JSON.stringify(v.preview, null, 2));
}

// A preview is always read-only. Only a deliberate button click submits a single action.
async function post(payload) {
  const res = await fetch("/api/pilot03", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...config, ...payload }),
  });
  const body = await res.json();
  if (!res.ok)
    throw Error(
      res.status === 404
        ? "Restart Studio to load the latest research tools."
        : body.error,
    );
  return body;
}
async function load(
  action = "view",
  key,
  arm,
  work = false,
  confirmed = false,
) {
  if (busy) return;
  busy = true;
  const controls = document.querySelectorAll("button,select,input");
  controls.forEach((el) => (el.disabled = true));
  $("notice").textContent =
    action === "view"
      ? "Loading preview…"
      : "Running one action. Wait for the result before continuing.";
  try {
    let msg = "";
    if (action !== "view") {
      const result = await post({
        action,
        case: key,
        arm,
        attempt: (data.outcomes.find((x) => x.arm === arm)?.calls || 0) + 1,
        confirmed_design: confirmed ? data.design_id : undefined,
      });
      msg =
        (action === "repair" ? "Arm " + arm + " · " : "") +
        (result.error || result.outcome || result.status);
      arm = null;
    }
    const v = await post({ action: "view", case: key, arm });
    data = v;
    if (config.kind === "formal") {
      if (!v.design_id)
        throw Error("Restart Studio to enable formal controls.");
      $("design").textContent =
        designText() +
        " · " +
        (v.started ? "Frozen design" : "Preview only. Nothing has started.");
    }
    if (v.started)
      try {
        localStorage.setItem("clsp03-" + config.kind, JSON.stringify(config));
      } catch {}
    dashboard(v);
    workspace(v);
    $("export").hidden = !v.started;
    const jump = v.resume || v.next;
    history.replaceState(null, "", "?kind=" + config.kind);
    $("resume").textContent = (v.resume ? "Resume " : "Open ") + jump;
    $("resume").onclick = () => openCase(jump);
    tab(work);
    $("notice").textContent =
      msg ||
      (v.summary.model_mismatches
        ? "Model mismatch detected. Check the records before continuing."
        : "");
    $("content").hidden = false;
  } catch (e) {
    $("content").hidden = true;
    $("notice").textContent =
      e.message + " · Load the plan again to check saved progress.";
  } finally {
    controls.forEach((el) => (el.disabled = false));
    busy = false;
  }
}
function designText() {
  const n = $("reps").valueAsNumber;
  return Number.isInteger(n) && n > 0
    ? n + " blocks × 3 prompts = " + n * 3 + " generation requests"
    : "Enter a positive whole number of replications";
}
function changed() {
  $("content").hidden = true;
  $("notice").textContent = "Load the plan to preview these settings.";
  $("design").textContent = designText();
}
function choose(kind) {
  $("kind").value = kind;
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem("clsp03-" + kind));
  } catch {}
  $("study").value = saved?.study ?? defaults[kind];
  $("seed").value = saved?.seed ?? 20261217;
  const formal = kind === "formal";
  $("sizeField").hidden = $("repField").hidden = $("design").hidden = !formal;
  $("size").value = saved?.size ?? "3x5";
  $("reps").value = saved?.replications ?? 50;
  $("reps").required = formal;
  $("filter").value = "all";
  changed();
}
$("settings").onsubmit = (e) => {
  e.preventDefault();
  config = {
    kind: $("kind").value,
    study: $("study").value,
    seed: $("seed").valueAsNumber,
  };
  if (config.kind === "formal")
    Object.assign(config, {
      size: $("size").value,
      replications: $("reps").valueAsNumber,
    });
  $("filter").value = "all";
  load();
};
$("kind").onchange = () => choose($("kind").value);
for (const id of ["study", "seed", "size", "reps"]) $(id).oninput = changed;
$("resultsTab").onclick = () => tab(false);
$("workTab").onclick = () => tab(true);
$("filter").onchange = renderCases;
$("case").onchange = () => openCase($("case").value);
$("arm").onchange = () => load("view", data.case, $("arm").value, true);
$("next").onclick = () => openCase(data.next);
$("export").onclick = () =>
  load("export", data.case, data.arm, !$("work").hidden);
$("generate03").onclick = () => {
  if (config.kind === "formal" && !data.started) {
    $("review").textContent = [
      config.study,
      dim(config.size),
      "Seed " + config.seed,
      designText(),
      "First case " + data.case,
    ].join(" · ");
    $("confirm").returnValue = "cancel";
    $("confirm").showModal();
  } else load("generate", data.case, null, true);
};
$("confirm").onclose = () => {
  if ($("confirm").returnValue === "start")
    load("generate", data.case, null, true, true);
};
for (const [id, action] of Object.entries({
  solve03: "solve",
  oracle: "reference",
  repair03: "repair",
}))
  $(id).onclick = () => load(action, data.case, data.arm, true);
const requested = new URLSearchParams(location.search).get("kind");
choose(Object.hasOwn(defaults, requested) ? requested : "historical");
$("settings").requestSubmit();
