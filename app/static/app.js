// Runs the page. Text from the notes or the AI is always added with textContent,
// so nothing inside someone's notes can run as code.

const $ = (id) => document.getElementById(id);
let current = null; // the analysis on screen
let currentPath = ""; // where it came from, such as /analyses/5 or /example/1
let sampleReplies = ""; // filled in when someone loads the sample replies

const GROUPS = [
  { status: "clash", heading: "Contradictions", one: "Contradiction", many: "Contradictions" },
  { status: "ask", heading: "Needs an answer", one: "Needs an answer", many: "Need an answer" },
  { status: "ready", heading: "Ready to build", one: "Ready to build", many: "Ready to build" },
  { status: "dropped", heading: "Dropped by the client" },
];

function statusOf(requirement) {
  if (requirement.dropped) return "dropped";
  if (requirement.has_conflict) return "clash";
  return requirement.ready ? "ready" : "ask";
}

// Makes an element in one line: el("p", { className: "hint" }, "Hello")
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

// ---------- Talking to the server ----------

async function api(path, options) {
  let reply;
  try {
    reply = await fetch(path, options);
  } catch {
    throw new Error("Can't reach the app. Check that it is still running, then try again.");
  }
  const data = await reply.json().catch(() => null);
  if (!reply.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : "Something went wrong. Try again.");
  }
  return data;
}

function post(path, data) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

// ---------- Highlighting the notes ----------

// Finds a quote in the notes even if spacing, capitals or quote marks differ slightly.
function findQuote(quote, notes) {
  const trimmed = quote.trim().replace(/^["'“”‘’. ]+|["'“”‘’. ]+$/g, "");
  if (!trimmed) return null;
  const pattern = trimmed
    .replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
    .replace(/\s+/g, "\\s+")
    .replace(/['‘’]/g, "['‘’]")
    .replace(/["“”]/g, '["“”]');
  const match = new RegExp(pattern + "[.?!]?", "i").exec(notes);
  return match && { start: match.index, end: match.index + match[0].length };
}

// Marks every quote that appears in the text. Used for the notes and for the client's replies.
function drawText(box, text, requirements) {
  const spans = [];
  requirements.forEach((r, index) => {
    for (const quote of [r.source_quote, ...r.more_quotes, ...r.answers.map((a) => a.quote)]) {
      const place = findQuote(quote, text);
      if (place) spans.push({ ...place, index, status: statusOf(r) });
    }
  });

  // Two requirements can share a sentence, so cut the notes wherever any highlight starts or ends.
  const cuts = [...new Set([0, text.length, ...spans.flatMap((s) => [s.start, s.end])])].sort((a, b) => a - b);
  const pieces = [];
  for (let i = 0; i < cuts.length - 1; i++) {
    const piece = text.slice(cuts[i], cuts[i + 1]);
    const here = spans.filter((s) => s.start <= cuts[i] && s.end >= cuts[i + 1]);
    if (!here.length) {
      pieces.push(piece);
      continue;
    }
    // The most urgent color wins.
    const status = GROUPS.find((g) => here.some((s) => s.status === g.status)).status;
    const mark = el("mark", { className: status, tabIndex: 0 }, piece);
    mark.setAttribute("role", "button");
    mark.dataset.for = here.map((s) => s.index).join(" ");
    mark.onclick = () => select(here[0].index, "card");
    mark.onkeydown = (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        mark.click();
      }
    };
    pieces.push(mark);
  }
  box.replaceChildren(...pieces);
}

function scrollToView(target, block = "nearest") {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  target?.scrollIntoView({ block, behavior: calm ? "auto" : "smooth" });
}

// Outlines a requirement and its line in the notes, then scrolls to the other one.
function select(index, scrollTo) {
  const marks = [...document.querySelectorAll(".paper mark")];
  marks.forEach((m) => m.classList.toggle("on", m.dataset.for.split(" ").includes(String(index))));
  document.querySelectorAll("[data-req]").forEach((c) => c.classList.toggle("on", c.dataset.req === String(index)));
  if (scrollTo === "notes") {
    toggleNotes(true);
    scrollToView(marks.find((m) => m.classList.contains("on")));
    return;
  }
  const target = document.querySelector(`[data-req="${index}"]`);
  if (target?.matches("details")) target.open = true;
  scrollToView(target);
}

// On phones the notes stay hidden until asked for. On wide screens they are always visible.
function toggleNotes(open) {
  $("notes-panel").classList.toggle("open", open);
  $("show-notes").setAttribute("aria-expanded", open);
  $("show-notes").textContent = open ? "Hide notes" : "Show notes";
}

$("show-notes").onclick = () => toggleNotes(!$("notes-panel").classList.contains("open"));

// ---------- Drawing the results ----------

function listBlock(label, items) {
  return el("div", {}, el("strong", {}, label), el("ul", {}, ...items.map((i) => el("li", {}, i))));
}

function quoteButton(r, index, quote = r.source_quote) {
  const source = el("button", { className: "source", type: "button" }, `“${quote}”`);
  source.setAttribute("aria-label", `Show in notes: ${quote}`);
  source.onclick = () => select(index, "notes");
  return source;
}

const badQuote = () =>
  el("p", { className: "warning" }, "The AI's quote is not in your notes. Check this one yourself before using it.");

// Everything that stays hidden until a row is opened.
function detailsOf(r, questionLabel, questions) {
  const parts = r.description ? [el("p", {}, r.description)] : [];
  for (const { question, quote } of r.answers) {
    parts.push(el("div", { className: "said" }, el("p", { className: "hint" }, question), el("p", {}, el("strong", {}, "Client said"), `“${quote}”`)));
  }
  if (questions.length) parts.push(listBlock(questionLabel, questions));
  if (r.test) parts.push(el("div", {}, el("strong", {}, "How to test it"), r.test));
  if (r.minor_questions.length) parts.push(listBlock("Small details to settle later", r.minor_questions));
  if (r.dependencies.length) parts.push(listBlock("Depends on", r.dependencies));
  return parts;
}

// Rows share a name, so the browser closes one when another opens.
function row(summary, body) {
  const details = el("details", {}, summary, el("div", { className: "body" }, ...body));
  details.setAttribute("name", "requirement");
  return details;
}

function drawRow(r, index) {
  const summary = el("summary", {}, el("h3", {}, r.title));
  if (r.questions.length) summary.append(el("p", { className: "first-question" }, r.questions[0]));
  if (!r.source_found) summary.append(el("p", { className: "first-question" }, "The quote could not be found. Check this one."));
  const quote = r.source_found ? quoteButton(r, index) : badQuote();
  const more = r.more_quotes.map((q) => quoteButton(r, index, q)); // lines merged into this one
  const card = row(summary, [quote, ...more, ...detailsOf(r, "Also ask", r.questions.slice(1))]);
  card.className = `card ${r.dropped ? "dropped" : ""}`;
  card.dataset.req = index;
  return card;
}

function drawConflict(conflict, requirements) {
  const sides = requirements.flatMap((r, index) => (conflict.requirement_titles.includes(r.title) ? [{ r, index }] : []));
  const versus = el("div", { className: "versus" });
  sides.forEach(({ r, index }, i) => {
    if (i) versus.append(el("span", {}, "vs"));
    const quote = r.source_found ? quoteButton(r, index) : badQuote();
    quote.dataset.req = index;
    versus.append(quote);
  });
  const details = row(
    el("summary", {}, el("span", { className: "more" }, "Details")),
    sides.map(({ r }) => el("div", { className: "side" }, el("h3", {}, r.title), ...detailsOf(r, "Also ask", r.questions))),
  );
  return el("article", { className: "card" },
    versus,
    el("p", { className: "why" }, conflict.explanation),
    el("p", { className: "settle" }, conflict.question || "Which of these should we build?"),
    details);
}

// The three totals under the headline. Selecting one jumps to its section.
function drawCounts(totals) {
  const buttons = GROUPS.filter((g) => g.many).map(({ status, one, many }) => {
    const total = totals[status];
    const button = el("button", { type: "button", className: status, disabled: !total }, el("strong", {}, String(total)), total === 1 ? one : many);
    button.onclick = () => {
      const heading = document.querySelector(`#group-${status} h2`);
      heading.focus({ preventScroll: true });
      scrollToView($(`group-${status}`), "start");
    };
    return button;
  });
  $("counts").replaceChildren(...buttons);
}

function headlineFor({ ready_count: ready, total_count: total }) {
  if (!total) return "No requirements found in these notes";
  if (ready === total) return total === 1 ? "The one item is ready to build" : `All ${total} items are ready to build`;
  return `${ready} of ${total} items ${ready === 1 ? "is" : "are"} ready to build`;
}

function showResults(analysis, path) {
  current = analysis;
  currentPath = path;
  $("start").hidden = true;
  $("results").hidden = false;
  $("headline").textContent = headlineFor(analysis);
  $("copy").hidden = !analysis.open_items.length;
  $("copy").textContent = "Copy questions for the client";
  $("download").hidden = !analysis.requirements.length;

  const totals = {};
  const groups = GROUPS.map(({ status, heading }) => {
    const cards =
      status === "clash"
        ? analysis.conflicts.map((c) => drawConflict(c, analysis.requirements))
        : analysis.requirements.flatMap((r, i) => (statusOf(r) === status ? [drawRow(r, i)] : []));
    totals[status] = cards.length;
    if (!cards.length) return null;
    const title = el("h2", { tabIndex: -1 }, el("span", {}, heading));
    return el("section", { className: `group ${status}`, id: `group-${status}` }, title, ...cards);
  });
  drawCounts(totals);
  if (analysis.skipped_lines.length) {
    groups.push(
      el("section", { className: "group ask" },
        el("h2", {}, el("span", {}, "Vague lines the AI skipped")),
        el("p", {}, "These may hide a need. Check them yourself."),
        el("ul", { className: "card skipped" }, ...analysis.skipped_lines.map((line) => el("li", {}, `“${line}”`)))),
    );
  }
  if (analysis.good_to_know.length) {
    groups.push(
      el("section", { className: "group facts" },
        el("h2", {}, "Good to know"),
        el("p", {}, "Background from the notes. Nothing to build here."),
        el("ul", {}, ...analysis.good_to_know.map((fact) => el("li", {}, `“${fact}”`)))),
    );
  }
  $("groups").replaceChildren(...groups.filter(Boolean));
  drawText($("paper"), analysis.notes, analysis.requirements);
  drawText($("replies-paper"), analysis.replies ?? "", analysis.requirements);
  $("replies-block").hidden = !analysis.replies;
  toggleNotes(false);
  drawRound(analysis);
  $("past-select").value = analysis.id || "";
  window.scrollTo(0, 0);
  $("headline").focus({ preventScroll: true });
}

function showStart() {
  current = null;
  $("results").hidden = true;
  $("start").hidden = false;
  $("past-select").value = "";
}

// ---------- The message to send the client ----------

$("copy").onclick = async () => {
  const lines = current.open_items.map((q, i) => `${i + 1}. ${q}`);
  const message = `Thanks for the meeting. Before we start building, could you help us with these?\n\n${lines.join("\n")}`;
  try {
    await navigator.clipboard.writeText(message);
    $("copy").textContent = "Copied";
  } catch {
    $("copy").textContent = "Copying was blocked by the browser";
  }
  $("announce").textContent = $("copy").textContent;
  setTimeout(() => ($("copy").textContent = "Copy questions for the client"), 2500);
};

// ---------- The spreadsheet ----------

// One cell. Quotes are doubled, and a leading = + - or @ is defused so Excel can't run it as a formula.
function cell(value) {
  const text = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return `"${text.replaceAll('"', '""')}"`;
}

function toSpreadsheet({ requirements, conflicts }) {
  const names = { clash: "Contradiction", ask: "Needs an answer", ready: "Ready to build", dropped: "Dropped" };
  const rows = [["Status", "Requirement", "Client's words", "Ask the client", "How to test it", "Settle later", "Depends on"]];
  for (const { status } of GROUPS) {
    for (const r of requirements.filter((r) => statusOf(r) === status)) {
      const settle = conflicts.filter((c) => c.requirement_titles.includes(r.title)).map((c) => c.question || c.explanation);
      rows.push([
        names[status],
        r.title,
        r.source_found ? [r.source_quote, ...r.more_quotes].join("\n") : "The quote is not in the notes. Check this one.",
        [...settle, ...r.questions].join("\n"),
        r.test ?? "",
        r.minor_questions.join("\n"),
        r.dependencies.join("\n"),
      ]);
    }
  }
  return rows.map((row) => row.map(cell).join(",")).join("\r\n");
}

$("download").onclick = () => {
  // The first character tells Excel the file is UTF-8, so accents and curly quotes survive.
  const url = URL.createObjectURL(new Blob(["\ufeff" + toSpreadsheet(current)], { type: "text/csv" }));
  el("a", { href: url, download: "requirements.csv" }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

// ---------- Pasting notes ----------

function showError(message, box = "error") {
  $(box).textContent = message;
  $(box).hidden = !message;
}

async function loadSample(file, target, errorBox) {
  showError("", errorBox);
  try {
    const reply = await fetch(`/samples/${file}`);
    if (!reply.ok) throw new Error();
    $(target).value = await reply.text();
  } catch {
    showError("The sample could not be loaded. Check that the app is still running.", errorBox);
  }
}

$("sample").onclick = () => (location.hash = "example-1");

$("form").onsubmit = async (event) => {
  event.preventDefault();
  showError("");
  $("analyze").disabled = true;
  $("analyze").textContent = "Reading your notes…";
  $("announce").textContent = "Reading your notes. This takes a few seconds.";
  try {
    const analysis = await post("/analyses", { notes: $("notes").value });
    $("notes").value = "";
    $("announce").textContent = "";
    location.hash = analysis.id; // gives every analysis its own link, and opens it
    loadPast();
  } catch (error) {
    $("announce").textContent = "";
    showError(error.message);
  } finally {
    $("analyze").disabled = false;
    $("analyze").textContent = "Analyze notes";
  }
};

// ---------- Adding the client's replies ----------

function toggleReplies(open) {
  $("replies-form").hidden = !open;
  $("open-replies").setAttribute("aria-expanded", open);
  if (open) $("replies").focus();
}

$("open-replies").onclick = () => toggleReplies($("replies-form").hidden);

// Resets the reply box and links back to the round before this one.
function drawRound(analysis) {
  toggleReplies(false);
  $("replies").value = "";
  showError("", "replies-error");
  const example = exampleNumber();
  $("saved").hidden = !example;
  const before = example === 2 ? "example-1" : analysis.previous_id;
  $("round").hidden = !analysis.replies;
  $("round").replaceChildren("Updated with the client's replies. ");
  if (before) $("round").append(el("a", { href: `#${before}` }, "See the round before"));
  // The sample replies only make sense for the 401(k) sample.
  $("sample-replies").hidden = !analysis.notes.startsWith("Meeting notes: retirement statements refresh");
}

$("sample-replies").onclick = async () => {
  await loadSample("statements_401k.replies.txt", "replies", "replies-error");
  sampleReplies = $("replies").value;
};

$("replies-form").onsubmit = async (event) => {
  event.preventDefault();
  showError("", "replies-error");
  // The example with its own sample replies is saved too, so it needs no AI.
  if (exampleNumber() === 1 && sampleReplies && $("replies").value === sampleReplies) {
    location.hash = "example-2";
    return;
  }
  $("update").disabled = true;
  $("update").textContent = "Reading the replies…";
  try {
    const next = await post(`${currentPath}/replies`, { replies: $("replies").value });
    location.hash = next.id;
    loadPast();
  } catch (error) {
    showError(error.message, "replies-error");
  } finally {
    $("update").disabled = false;
    $("update").textContent = "Update requirements";
  }
};

// ---------- Past analyses ----------

async function loadPast() {
  try {
    const past = await api("/analyses");
    const options = past.map((a) => {
      const when = new Date(a.created_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
      return el("option", { value: a.id }, `${when}, ${a.ready_count} of ${a.total_count} ready${a.previous_id ? ", after replies" : ""}`);
    });
    $("past-select").replaceChildren(el("option", { value: "" }, "Choose one"), ...options);
    $("past-select").value = current?.id || "";
    $("past").hidden = !past.length;
  } catch {
    $("past").hidden = true; // the rest of the page still works without this list
  }
}

$("past-select").onchange = (event) => (location.hash = event.target.value);

// 1 or 2 when the address asks for the saved example, otherwise null.
function exampleNumber() {
  const match = /^#example-(\d+)$/.exec(location.hash);
  return match && Number(match[1]);
}

// The part of the address after # says which analysis to show.
async function openFromAddress() {
  const id = location.hash.slice(1);
  if (!id) return showStart();
  try {
    const path = exampleNumber() ? `/example/${exampleNumber()}` : `/analyses/${encodeURIComponent(id)}`;
    const analysis = await api(path);
    if (location.hash.slice(1) === id) showResults(analysis, path); // ignore it if they moved on already
  } catch (error) {
    showStart();
    showError(error.message);
  }
}

window.onhashchange = () => {
  showError("");
  openFromAddress();
};
openFromAddress();
loadPast();
