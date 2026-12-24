// Runs the page. Text from the notes or the AI is always added with textContent,
// so nothing inside someone's notes can run as code.

const $ = (id) => document.getElementById(id);
let current = null; // the analysis on screen

const GROUPS = [
  { status: "clash", heading: "These contradict each other" },
  { status: "ask", heading: "Not ready, check first" },
  { status: "ready", heading: "Ready to build" },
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
    for (const quote of [r.source_quote, ...r.answers.map((a) => a.quote)]) {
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

// Outlines a requirement and its line in the notes, then scrolls to the other one.
function select(index, scrollTo) {
  const marks = [...document.querySelectorAll(".paper mark")];
  marks.forEach((m) => m.classList.toggle("on", m.dataset.for.split(" ").includes(String(index))));
  document.querySelectorAll(".card").forEach((c) => c.classList.toggle("on", c.id === `req-${index}`));
  const target = scrollTo === "card" ? $(`req-${index}`) : marks.find((m) => m.classList.contains("on"));
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  target?.scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" });
}

// ---------- Drawing the results ----------

function listBlock(label, items) {
  return el("div", {}, el("strong", {}, label), el("ul", {}, ...items.map((i) => el("li", {}, i))));
}

function drawCard(r, index) {
  const card = el("article", { className: `card ${r.dropped ? "dropped" : ""}`, id: `req-${index}` });
  card.append(el("h3", {}, r.title), el("p", {}, r.description));
  if (r.source_found) {
    const source = el("button", { className: "source", type: "button" }, `“${r.source_quote}”`);
    source.setAttribute("aria-label", `Show in notes: ${r.source_quote}`);
    source.onclick = () => select(index, "notes");
    card.append(source);
  } else {
    card.append(el("p", { className: "warning" }, "The AI's quote is not in your notes. Check this one yourself before using it."));
  }
  for (const { question, quote } of r.answers) {
    card.append(el("div", { className: "said" }, el("p", { className: "hint" }, question), el("p", {}, el("strong", {}, "Client said"), `“${quote}”`)));
  }
  if (r.questions.length) card.append(listBlock("Ask the client", r.questions));
  if (r.minor_questions.length) card.append(listBlock("Small details to settle later", r.minor_questions));
  if (r.test) card.append(el("div", {}, el("strong", {}, "How to test it"), r.test));
  if (r.dependencies.length) card.append(listBlock("Depends on", r.dependencies));
  return card;
}

function headlineFor({ ready_count: ready, total_count: total }) {
  if (!total) return "No requirements found in these notes";
  if (ready === total) return total === 1 ? "The one requirement is ready to build" : `All ${total} requirements are ready to build`;
  return `${ready} of ${total} ${total === 1 ? "requirement is" : "requirements are"} ready to build`;
}

function showResults(analysis) {
  current = analysis;
  $("start").hidden = true;
  $("results").hidden = false;
  $("headline").textContent = headlineFor(analysis);
  $("copy").hidden = !analysis.open_items.length;
  $("copy").textContent = "Copy questions for the client";

  const groups = GROUPS.map(({ status, heading }) => {
    const cards = analysis.requirements.flatMap((r, i) => (statusOf(r) === status ? [drawCard(r, i)] : []));
    if (!cards.length) return null;
    const group = el("section", { className: `group ${status}` }, el("h2", {}, el("span", {}, heading)));
    if (status === "clash") group.append(...analysis.conflicts.map((c) => el("p", {}, c.explanation)));
    group.append(...cards);
    return group;
  });
  if (analysis.skipped_lines.length) {
    groups.push(
      el("section", { className: "group ask" },
        el("h2", {}, el("span", {}, "Vague lines the AI skipped")),
        el("p", {}, "These may hide a need. Check them yourself."),
        el("ul", { className: "card skipped" }, ...analysis.skipped_lines.map((line) => el("li", {}, `“${line}”`)))),
    );
  }
  $("groups").replaceChildren(...groups.filter(Boolean));
  drawText($("paper"), analysis.notes, analysis.requirements);
  drawText($("replies-paper"), analysis.replies ?? "", analysis.requirements);
  $("replies-block").hidden = !analysis.replies;
  drawRound(analysis);
  $("past-select").value = analysis.id;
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

$("sample").onclick = () => loadSample("statements_401k.txt", "notes", "error");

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
  $("round").hidden = !analysis.previous_id;
  $("round").replaceChildren("Updated with the client's replies. ", el("a", { href: `#${analysis.previous_id}` }, "See the round before"));
  // The sample replies only make sense for the 401(k) sample.
  $("sample-replies").hidden = !analysis.notes.startsWith("Meeting notes: retirement statements refresh");
}

$("sample-replies").onclick = () => loadSample("statements_401k.replies.txt", "replies", "replies-error");

$("replies-form").onsubmit = async (event) => {
  event.preventDefault();
  showError("", "replies-error");
  $("update").disabled = true;
  $("update").textContent = "Reading the replies…";
  try {
    const next = await post(`/analyses/${current.id}/replies`, { replies: $("replies").value });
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
    $("past-select").value = current?.id ?? "";
    $("past").hidden = !past.length;
  } catch {
    $("past").hidden = true; // the rest of the page still works without this list
  }
}

$("past-select").onchange = (event) => (location.hash = event.target.value);

// The part of the address after # says which analysis to show.
async function openFromAddress() {
  const id = location.hash.slice(1);
  if (!id) return showStart();
  try {
    const analysis = await api(`/analyses/${encodeURIComponent(id)}`);
    if (location.hash.slice(1) === id) showResults(analysis); // ignore it if they moved on already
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
