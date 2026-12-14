"use strict";
// Agent names, descriptions and replies are untrusted: they only ever reach textContent.

const $ = (id) => document.getElementById(id);
const percent = (x) => `${Math.round(x * 100)}%`;

function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children); // strings become text nodes, never markup
  return node;
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Cannot reach the server. Is the demo still running?");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    throw new Error(data?.detail ?? `Request failed (HTTP ${response.status}).`);
  }
  return data;
}

function meter(value, name) {
  const bar = el("meter");
  bar.value = value;
  bar.setAttribute("aria-label", `Reliability of ${name}`);
  return el("span", "reliability", bar, ` ${percent(value)} reliable`);
}

function outcome(trace) {
  return el("span", trace.success ? "stamp ok" : "stamp fail", trace.success ? "OK" : "FAILED");
}

function detail(trace) {
  const candidates = trace.candidates.map((c) => {
    const chosen = c.agent_id === trace.agent_id;
    return el("li", chosen ? "chosen" : "",
      el("strong", "", c.name), chosen ? el("span", "tag", "chosen") : "",
      el("span", "numbers", `match ${c.score.toFixed(3)} · reliability then ${percent(c.reliability)}`));
  });
  return el("div", "",
    el("p", "", outcome(trace), ` ${trace.agent_name} · ${Math.round(trace.latency_ms)} ms`),
    el("h3", "", "Candidates, best match first"),
    el("ol", "candidates", ...candidates),
    el("h3", "", trace.success ? "Reply" : "Error from agent"),
    el("pre", "", trace.reply || "(empty reply)"));
}

function fill(listId, items, emptyText) {
  $(listId).replaceChildren(...items);
  const note = $(`${listId}-note`);
  note.textContent = emptyText;
  note.hidden = items.length > 0;
}

// scene.js draws from this; the page works without it.
const mesh = (window.meshState = { agents: [], trace: null });
const publish = () => window.dispatchEvent(new Event("mesh:data"));

function showTrace(trace) {
  mesh.trace = trace;
  $("result").replaceChildren(el("p", "asked", trace.task), detail(trace));
  $("s1-live").textContent = `Task: ${trace.task}`;
  const rows = (text) => trace.candidates.map((c) =>
    el("li", c.agent_id === trace.agent_id ? "chosen" : "", `${c.name} · ${text(c)}`));
  $("s2-live").replaceChildren(...rows((c) => `match ${c.score.toFixed(3)}`));
  $("s3-live").replaceChildren(...rows((c) => `match ${c.score.toFixed(3)}, record ${percent(c.reliability)}`));
  publish();
}

async function loadAgents() {
  try {
    const agents = await api("/api/agents");
    mesh.agents = agents;
    $("stat-agents").textContent = agents.length;
    publish();
    fill("agents", agents.map((a) => el("li", "",
      el("strong", "", a.name), el("span", "tag", a.protocol),
      el("p", "", a.description), meter(a.reliability, a.name))), "No agents registered.");
  } catch (error) {
    fill("agents", [], error.message);
  }
}

async function loadTraces() {
  try {
    const traces = await api("/api/traces");
    $("stat-tasks").textContent = traces.length;
    $("stat-ok").textContent = traces.length ? percent(traces.filter((t) => t.success).length / traces.length) : "–";
    if (traces.length && !mesh.trace) showTrace(traces[traces.length - 1]);
    fill("traces", traces.reverse().map((t) => el("li", "",
      el("details", "",
        el("summary", "", outcome(t), ` ${t.task}`),
        el("p", "hint", new Date(t.timestamp).toLocaleString()),
        detail(t)))), "No tasks yet.");
  } catch (error) {
    fill("traces", [], error.message);
  }
}

const task = $("task");
const count = () => { $("count").textContent = task.value.length; };
task.addEventListener("input", count);
task.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    $("form").requestSubmit();
  }
});

let busy = false;
$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  $("error").textContent = "";
  if (!task.value.trim()) {
    $("error").textContent = "Type a task first.";
    task.focus();
    return;
  }
  busy = true; // a flag, not a disabled button, so keyboard focus is not lost
  $("send").setAttribute("aria-disabled", "true");
  $("status").textContent = "Dispatching. The first task also loads the model, so it takes longer.";
  try {
    const trace = await api("/api/tasks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ task: task.value }),
    });
    showTrace(trace);
    const link = el("a", "", "See how it was chosen ↓");
    link.href = "#step-1";
    $("status").replaceChildren(`${trace.success ? "Done" : "Failed"}: ${trace.agent_name} was called. `, link);
    await Promise.all([loadAgents(), loadTraces()]);
  } catch (error) {
    $("status").textContent = "";
    $("error").textContent = error.message;
  } finally {
    busy = false;
    $("send").removeAttribute("aria-disabled");
  }
});

// Success rates from docs/report.md (10 seeds): scenario, match only (top1), with track record.
const SCORES = [["clean", 0.715, 0.577], ["flaky", 0.494, 0.485], ["degrading", 0.457, 0.430], ["recovering", 0.512, 0.470],
  ["cold start", 0.548, 0.514], ["slow", 0.614, 0.570], ["lookalike", 0.578, 0.488]];
$("score-rows").replaceChildren(...SCORES.map(([name, ...values]) => {
  const head = el("th", "", name);
  head.scope = "row";
  return el("tr", "", head, ...values.map((value) => {
    const bar = el("span", "bar");
    bar.style.width = `${value * 70}%`;
    return el("td", "", bar, value.toFixed(3));
  }));
}));

// Motion: follows the system setting until the button is used, then the choice is remembered.
const root = document.documentElement;
let stored = null;
try { stored = localStorage.getItem("motion"); } catch { /* storage blocked: follow the system */ }
function setMotion(on) {
  root.dataset.motion = on ? "on" : "off";
  $("motion").setAttribute("aria-pressed", String(on));
  $("motion").textContent = `Motion: ${on ? "on" : "off"}`;
  window.dispatchEvent(new Event("mesh:motion"));
}
setMotion(stored ? stored === "on" : !matchMedia("(prefers-reduced-motion: reduce)").matches);
$("motion").addEventListener("click", () => {
  const on = root.dataset.motion !== "on";
  try { localStorage.setItem("motion", on ? "on" : "off"); } catch { /* not remembered */ }
  setMotion(on);
});

// Tendrils reach from the Dispatch button toward a nearby pointer.
const venom = $("venom").getContext("2d");
function tendrils(event) {
  const canvas = venom.canvas;
  const box = canvas.getBoundingClientRect();
  canvas.width = box.width;
  canvas.height = box.height;
  if (root.dataset.motion !== "on" || !event) return;
  const x = event.clientX - box.left;
  const y = event.clientY - box.top;
  const cx = box.width / 2;
  const cy = box.height / 2;
  const half = { x: $("send").offsetWidth / 2, y: $("send").offsetHeight / 2 };
  if (Math.hypot(x - cx, y - cy) > 190) return;
  venom.strokeStyle = "#ff7a45";
  venom.lineCap = "round";
  for (let i = -3; i <= 3; i++) {
    const angle = Math.atan2(y - cy, x - cx) + i * 0.28;
    const sx = cx + Math.cos(angle) * half.x * 0.85;
    const sy = cy + Math.sin(angle) * half.y * 0.85;
    const reach = 0.85 - Math.abs(i) * 0.17;
    const ex = sx + (x - sx) * reach;
    const ey = sy + (y - sy) * reach;
    venom.lineWidth = 7 - Math.abs(i) * 1.6;
    venom.beginPath();
    venom.moveTo(sx, sy);
    venom.quadraticCurveTo((sx + ex) / 2 - i * 9, (sy + ey) / 2 + i * 9, ex, ey);
    venom.stroke();
  }
}
window.addEventListener("pointermove", tendrils);
window.addEventListener("mesh:motion", () => tendrils());

count();
loadAgents();
loadTraces();
