"use strict";
// The page shows a conversation and sends words. It has no way to act on the web page in use:
// "Yes" is a word like any other, and the agent decides what it answers.

const $ = (id) => document.getElementById(id);
const WHO = { agent: "Agent", you: "You", script: "Script", note: "Note" };

let state = null;
let shown = 0; // captions already on the page
let busy = false;
let playing = false;
let timer = 0;

function make(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}

// ----- announcing -----

// Captions are shown in an ordinary list and announced here, so each is spoken once. The region is
// emptied first, because a message equal to the last one would otherwise not be announced.
let spoken = 0;
function announce(text) {
  if (!text) return;
  const mine = ++spoken;
  $("announcer").textContent = "";
  setTimeout(() => { if (mine === spoken) $("announcer").textContent = text; }, 60);
}

// ----- drawing -----

function entryTable(entries, numbered) {
  const table = make("table");
  const head = table.createTHead().insertRow();
  const columns = ["Role", "Name", "Value and states", "Where"];
  for (const c of numbered ? ["Mark", ...columns] : columns) {
    const th = make("th", c);
    th.scope = "col";
    head.append(th);
  }
  const body = table.createTBody();
  entries.forEach((e, i) => {
    const row = body.insertRow();
    if (numbered) row.insertCell().textContent = String(i + 1);
    row.insertCell().textContent = e.role;
    const name = make("th", e.name);
    name.scope = "row";
    row.append(name);
    const target = e.href && `goes to ${e.href.split("/").pop() || e.href}`;
    row.insertCell().textContent = [e.value, ...e.states, target].filter(Boolean).join(", ") || "none";
    row.insertCell().textContent = [e.group, e.within].filter(Boolean).join(", ") || "page";
  });
  return table;
}

function drawCaptions() {
  const list = $("captions");
  if (shown === 0) list.replaceChildren();
  const fresh = state.captions.slice(shown);
  for (const c of fresh) {
    const li = make("li", undefined, c.who);
    li.append(make("span", `${WHO[c.who]}: `, "who"), make("span", c.text, "text"), " ");
    if (c.who === "agent") {
      const n = c.text.split(/\s+/).filter(Boolean).length;
      li.append(make("span", `${n} ${n === 1 ? "word" : "words"}`, "size"));
    }
    if (c.entries.length) {
      const details = make("details");
      const n = c.entries.length;
      details.append(make("summary", `${n} tree ${n === 1 ? "entry" : "entries"}`));
      details.append(entryTable(c.entries, false));
      li.append(details);
    }
    list.append(li);
  }
  shown = state.captions.length;
  $("empty").hidden = shown > 0;
  if (fresh.length) $("captions-box").scrollTop = $("captions-box").scrollHeight;
  return fresh;
}

function drawWaiting() {
  const w = state.waiting;
  $("waiting").classList.toggle("asked", Boolean(w));
  $("waiting-action").textContent = w ? `${w.actions.join(". ")}.` : "Nothing is waiting for a yes.";
  $("waiting-effect").textContent = w ? `If you say yes${w.needed === 1 ? "" : w.given ? " again" : " twice"}: ${w.effect}` : "";
  $("confirmations").hidden = !w;
  if (!w) return;
  $("first-yes").textContent = `First yes: ${w.given ? "given" : "waiting"}`;
  $("second-yes").textContent = `Second yes: ${w.needed === 1 ? "not needed" : w.given ? "waiting" : "needed after the first"}`;
}

function drawScript() {
  const task = state.tasks.find((t) => t.id === state.task);
  $("script-next").textContent = state.next
    ? `Next line: "${state.next}"`
    : task ? "The script has ended." : "No task is running.";
  $("play").textContent = playing ? "Pause" : "Play to the end";
  for (const id of ["step", "play"]) $(id).setAttribute("aria-disabled", String(!state.next));
  $("again").setAttribute("aria-disabled", String(!state.page));
}

function drawPage(entries, more) {
  $("page-name").textContent = state.page
    ? `${state.title || "Untitled page"} (${state.url.split("/").pop() || state.page})`
    : "No page is open.";
  const image = $("picture-image");
  for (const m of document.querySelectorAll(".mark")) m.remove();
  image.hidden = !state.picture;
  if (state.picture) {
    const { src, width, height, boxes } = state.picture;
    image.width = width;
    image.height = height;
    image.src = src;
    const waiting = new Set(state.waiting ? state.waiting.refs : []);
    let first = null;
    const outlined = [];
    entries.forEach((e, i) => {
      const box = boxes[e.ref];
      if (!box) return;
      const [x, y, w, h] = box;
      const mark = make("div", undefined, "mark");
      mark.classList.toggle("waiting", waiting.has(e.ref));
      mark.classList.toggle("inside", x < 40);
      mark.setAttribute("aria-hidden", "true");
      mark.style.left = `${(100 * x) / width}%`;
      mark.style.top = `${(100 * y) / height}%`;
      mark.style.width = `${(100 * w) / width}%`;
      mark.style.height = `${(100 * h) / height}%`;
      mark.append(make("span", String(i + 1)));
      $("picture").append(mark);
      outlined.push(e.name);
      first = first || mark;
    });
    image.alt = `Picture of ${state.title || "the page"}. Outlined: ${outlined.join(", ") || "nothing"}.`;
    const box = $("picture-box");
    box.scrollTop = first ? first.offsetTop - box.clientHeight / 3 : 0;
  }
  const behind = $("behind");
  if (!entries.length) behind.replaceChildren(make("p", "The last answer names no control on the page."));
  else behind.replaceChildren(entryTable(entries, true));
  if (more) behind.append(make("p", `${more} more are not listed.`));
}

function drawTasks() {
  const list = $("tasks");
  if (!list.children.length) {
    for (const t of state.tasks) {
      const button = make("button", t.goal);
      button.type = "button";
      button.dataset.task = t.id;
      button.append(make("span", "", "outcome"));
      button.addEventListener("click", () => start({ task: t.id }));
      const li = make("li");
      li.append(button);
      list.append(li);
    }
    for (const p of state.pages) $("page-choice").append(new Option(p, p));
  }
  for (const t of state.tasks) {
    const button = list.querySelector(`[data-task="${CSS.escape(t.id)}"]`);
    button.setAttribute("aria-current", String(t.id === state.task));
    button.querySelector(".outcome").textContent = t.outcome ? ` ${t.outcome}` : "";
    const above = button.offsetTop - list.offsetTop;
    if (t.id === state.task && (above < list.scrollTop || above + button.offsetHeight > list.scrollTop + list.clientHeight)) {
      list.scrollTop = above - list.clientHeight / 3;
    }
  }
}

function draw(next) {
  const another = !state || next.conversation !== state.conversation;
  if (another) shown = 0;
  state = next;
  $("about").textContent = `Answers by ${state.answers}. Local test pages. In a task, a script plays the user.`;
  $("count-words").textContent = state.words.toLocaleString("en");
  $("count-inputs").textContent = state.inputs.toLocaleString("en");
  drawTasks();
  if (another) $("page-choice").value = state.page;
  const fresh = drawCaptions();
  drawWaiting();
  const last = state.captions.findLast((c) => c.who === "agent");
  drawPage(last ? last.entries : [], last ? last.more : 0);
  problem(state.problem);
  if (!state.next) playing = false;
  drawScript();
  return fresh;
}

function problem(text) {
  if ($("problem").textContent !== text) $("problem").textContent = text;
}

// ----- talking to the server -----

async function ask(path, body) {
  if (busy) return null;
  busy = true;
  $("talk").setAttribute("aria-busy", "true");
  try {
    const reply = await fetch(path, body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await reply.json();
    if (reply.ok) return draw(data);
    stop();
    if (data.state) announceFresh(draw(data.state));
    problem(data.error);
  } catch {
    stop();
    problem("The agent does not answer. Check that the sra ui command is still running, then load this page again.");
  } finally {
    busy = false;
    $("talk").removeAttribute("aria-busy");
  }
  return null;
}

// What the visitor typed is not read back to them. What the script says is.
function announceFresh(fresh) {
  if (!fresh) return;
  const heard = fresh.filter((c) => c.who !== "you");
  announce(heard.map((c) => (c.who === "agent" && heard.length === 1 ? c.text : `${WHO[c.who]}: ${c.text}`)).join(" "));
}

async function start(what) {
  stop();
  const fresh = await ask("/api/start", what);
  if (fresh) {
    history.replaceState(null, "", `#${new URLSearchParams(what)}`);
  }
  announceFresh(fresh);
}

async function say(words) {
  stop();
  const fresh = await ask("/api/say", { words, turn: state.turn });
  announceFresh(fresh);
  return Boolean(fresh);
}

async function step() {
  if (!state || !state.next) return null;
  const fresh = await ask("/api/step", { turn: state.turn });
  announceFresh(fresh);
  return fresh;
}

// ----- replaying -----

function stop() {
  clearTimeout(timer);
  playing = false;
  if (state) drawScript();
}

// The next line waits until the answer has had time to be read or spoken.
async function play() {
  const fresh = await step();
  if (!playing || !fresh || !state.next) return;
  const words = fresh.reduce((n, c) => n + c.text.split(/\s+/).length, 0);
  timer = setTimeout(play, Math.min(12000, 1200 + 300 * words));
}

// ----- controls -----

for (const button of document.querySelectorAll("[data-say]")) {
  button.addEventListener("click", () => state && say(button.dataset.say));
}
$("step").addEventListener("click", () => { stop(); step(); });
$("play").addEventListener("click", () => {
  if (playing) return stop();
  if (!state || !state.next || busy) return;
  playing = true;
  drawScript();
  play();
});
$("again").addEventListener("click", () => {
  if (state && state.page) start(state.task ? { task: state.task } : { page: state.page });
});
$("say-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const words = $("words").value.trim();
  if (words && state && (await say(words))) $("words").value = "";
});
$("page-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (state) start({ page: $("page-choice").value });
});
$("filter").addEventListener("input", () => {
  const wanted = $("filter").value.toLowerCase().split(/\s+/);
  let left = 0;
  for (const li of $("tasks").children) {
    li.hidden = !wanted.every((w) => li.textContent.toLowerCase().includes(w));
    left += !li.hidden;
  }
  $("no-tasks").hidden = left > 0;
});
// A key held down repeats. Without this, one long press on "Yes" could give both confirmations.
document.addEventListener("keydown", (event) => {
  if (event.repeat && (event.key === "Enter" || event.key === " ") && event.target.closest("button, form")) {
    if (event.key === "Enter" || event.target.closest("button")) event.preventDefault();
  }
});

(async () => {
  await ask("/api/state");
  const wanted = Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
  const other = wanted.task ? wanted.task !== state?.task : wanted.page && (state?.task || wanted.page !== state?.page);
  if (state && other) await start(wanted.task ? { task: wanted.task } : { page: wanted.page });
})();
