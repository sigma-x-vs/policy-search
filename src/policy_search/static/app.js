"use strict";

const $ = (id) => document.getElementById(id);
let open = null; // what the sheet shows: {file, policy, version, page, passage, marks, text}

// All text from policies, models and users goes through textContent, so it can never run as code.
function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function call(path, body) {
  const options = body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  };
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The server cannot be reached. Check that it is running and try again.");
  }
  if (response.status === 401 && path !== "/api/login") {
    show("login");
    throw new Error("Your session has ended. Sign in again.");
  }
  const data = response.status === 204 ? null : await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Enter a question of 3 to 300 characters.");
  return data;
}

function show(name) {
  $("login").hidden = name !== "login";
  $("app").hidden = name !== "app";
  $(name === "login" ? "token" : "question").focus();
}

// Adds text to a node with the given [start, end] ranges marked.
function paint(node, text, marks) {
  let at = 0;
  for (const [start, end] of marks) {
    if (start < at) continue;
    node.append(text.slice(at, start), make("mark", "", text.slice(start, end)));
    at = end;
  }
  node.append(text.slice(at));
}

async function showPage(reference, item) {
  const page = await call(`/api/page/${encodeURIComponent(reference.file)}/${reference.page}`);
  open = { ...reference, text: page.text };
  document.querySelectorAll(".item").forEach((other) => other.setAttribute("aria-current", String(other === item)));
  $("sheet-title").textContent = `${reference.policy}, version ${reference.version}`;
  $("sheet-page").textContent = `Page ${reference.page} of ${page.pages}`;
  $("previous").disabled = reference.page <= 1;
  $("next").disabled = reference.page >= page.pages;
  const [from, to] = reference.passage;
  $("sheet").hidden = false;
  drawPage();
  const target = $("sheet-text").querySelector("mark") || $("sheet-text").querySelector(".band");
  $("sheet-text").scrollTop = to > from ? target.offsetTop - $("sheet-text").offsetTop - 80 : 0;
}

// Keeps the printed lines if they fit at a readable size. If not, the lines of a paragraph are joined.
const LARGEST = 17, SMALLEST = 13.5;

function drawPage() {
  const sheet = $("sheet-text");
  sheet.style.whiteSpace = "pre";
  paintPage(open.text);
  for (let size = LARGEST; size >= SMALLEST; size -= 0.25) {
    sheet.style.fontSize = `${size}px`;
    if (sheet.scrollWidth <= sheet.clientWidth) return;
  }
  sheet.style.whiteSpace = "";
  sheet.style.fontSize = `${LARGEST}px`;
  paintPage(joinLines(open.text));
}

function paintPage(text) {
  const [from, to] = open.passage;
  const band = make("span", "band");
  paint(band, text.slice(from, to), open.marks.map(([a, b]) => [a - from, b - from]));
  $("sheet-text").replaceChildren(text.slice(0, from), band, text.slice(to));
}

// Headings, table rows and ends of sentences keep their line break. A space replaces each other break,
// so the text keeps its length and the marked positions stay right.
function joinLines(text) {
  const lines = text.split("\n");
  const full = 0.9 * Math.max(...lines.map((line) => line.length));
  return lines.map((line, i) => {
    if (i === lines.length - 1) return line;
    const next = lines[i + 1].split(" ")[0];
    const wrapped = next && line.length + 1 + next.length > full && !/[.;:?!]\s*$/.test(line);
    return line + (wrapped ? " " : "\n");
  }).join("");
}

function listItem(reference, ...content) {
  const item = make("button", "item");
  item.type = "button";
  item.append(...content);
  item.addEventListener("click", async () => {
    try {
      await showPage(reference, item);
      if (window.innerWidth <= 860) $("sheet").scrollIntoView();
    } catch (error) { report(error); }
  });
  return item;
}

function where(reference) {
  const section = reference.section ? `, ${reference.section}` : "";
  return make("span", "where", `${reference.policy}, page ${reference.page}${section}`);
}

function claim(entry) {
  return listItem(entry, make("span", "claim", entry.text), where(entry));
}

// A short piece of the passage, starting at the lines that match best.
function passage(entry) {
  const words = make("span", "words");
  const start = entry.best;
  const end = Math.min(entry.text.length, start + 260);
  const marks = entry.text_marks.filter(([a, b]) => a >= start && b <= end).map(([a, b]) => [a - start, b - start]);
  paint(words, entry.text.slice(start, end) + (end < entry.text.length ? " ..." : ""), marks);
  return listItem(entry, where(entry), words);
}

function report(error) {
  $("results").replaceChildren(make("p", "note warn", error.message));
}

function render(data) {
  const nodes = [];
  if (data.notice) nodes.push(make("p", "note warn", data.notice));
  if (data.answer) {
    const { status, claims, missing, reason } = data.answer;
    nodes.push(make("h2", "", status === "refused" ? "No confirmed answer" : "Answer"));
    if (status === "refused") nodes.push(make("p", "note warn", reason));
    nodes.push(...claims.map(claim));
    if (missing.length) nodes.push(make("p", "note warn", `Not found in the policies: ${missing.join("; ")}`));
  }
  if (data.passages.length) {
    nodes.push(make("h2", "", data.answer ? "Related passages" : "Best matching passages"));
    if (data.weak && !data.answer) {
      nodes.push(make("p", "note warn", "These passages share few words with your question. The policies may not answer it, or may use other words. Try the words a policy would use."));
    }
    nodes.push(...data.passages.map(passage));
  } else if (!data.answer) {
    nodes.push(make("p", "note", "No policy uses these words. Try other words, or choose another country."));
  }
  $("results").className = "";
  $("results").replaceChildren(...nodes);
  const first = $("results").querySelector(".item");
  const reference = data.answer?.claims[0] || data.passages[0];
  if (first && reference) showPage(reference, first).catch(report);
  else $("sheet").hidden = true;
}

async function start() {
  const info = await call("/api/policies");
  $("country").replaceChildren(make("option", "", "All countries"), ...info.countries.map((name) => make("option", "", name)));
  $("country").options[0].value = "";
  $("submit").textContent = info.writes_answers ? "Ask" : "Search";
  $("results").className = "list";
  $("results").replaceChildren(
    make("h2", "", `${info.policies.length} policies in force`),
    ...info.policies.map((p) => listItem(
      { file: p.file, policy: `${p.number} ${p.title}`, version: p.version, page: 1, passage: [0, 0], marks: [] },
      make("span", "where", `${p.number} ${p.title}`), make("span", "rest", `Version ${p.version}, ${p.applies}`))),
  );
  $("sheet").hidden = true;
  show("app");
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("login-error").textContent = "";
  try {
    await call("/api/login", { token: $("token").value });
    $("token").value = "";
    await start();
  } catch (error) { $("login-error").textContent = error.message; }
});

$("ask").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("submit").disabled = true;
  try {
    render(await call("/api/ask", { question: $("question").value, country: $("country").value || null }));
  } catch (error) { report(error); } finally { $("submit").disabled = false; }
});

$("logout").addEventListener("click", async () => {
  await call("/api/logout", {}).catch(() => {});
  $("results").replaceChildren();
  $("sheet").hidden = true;
  show("login");
});

for (const [id, step] of [["previous", -1], ["next", 1]]) {
  $(id).addEventListener("click", () => {
    showPage({ ...open, page: open.page + step, passage: [0, 0], marks: [] }, null).catch(report);
  });
}

// Fits the page again when its width changes, for example when the window is resized.
let width = 0;
new ResizeObserver(([entry]) => {
  if (entry.contentRect.width === width) return;
  width = entry.contentRect.width;
  if (open && width) drawPage();
}).observe($("sheet"));

start().catch(() => show("login"));
