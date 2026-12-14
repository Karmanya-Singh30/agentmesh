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

async function loadAgents() {
  try {
    const agents = await api("/api/agents");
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
    $("result").replaceChildren(el("p", "asked", trace.task), detail(trace));
    $("status").textContent = "";
    await Promise.all([loadAgents(), loadTraces()]);
  } catch (error) {
    $("status").textContent = "";
    $("error").textContent = error.message;
  } finally {
    busy = false;
    $("send").removeAttribute("aria-disabled");
  }
});

count();
loadAgents();
loadTraces();
