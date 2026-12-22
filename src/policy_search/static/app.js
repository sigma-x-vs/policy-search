"use strict";

const $ = (id) => document.getElementById(id);
let open = null; // the reference shown on the sheet: {file, policy, version, page, passage, marks}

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
  open = { ...reference, pages: page.pages };
  document.querySelectorAll(".item").forEach((other) => other.setAttribute("aria-current", String(other === item)));
  $("sheet-title").textContent = `${reference.policy}, version ${reference.version}`;
  $("sheet-page").textContent = `Page ${reference.page} of ${page.pages}`;
  $("previous").disabled = reference.page <= 1;
  $("next").disabled = reference.page >= page.pages;
  const [from, to] = reference.passage;
  const band = make("span", "band");
  paint(band, page.text.slice(from, to), reference.marks.map(([a, b]) => [a - from, b - from]));
  $("sheet-text").replaceChildren(page.text.slice(0, from), band, page.text.slice(to));
  $("sheet").hidden = false;
  fitLines(page.text);
  const target = band.querySelector("mark") || band;
  $("sheet-text").scrollTop = to > from ? target.offsetTop - $("sheet-text").offsetTop - 80 : 0;
}

// Keeps the line breaks of the printed page by choosing a type size at which the longest line fits.
function fitLines(text) {
  const longest = Math.max(...text.split("\n").map((line) => line.length), 40);
  const size = $("sheet-text").clientWidth / (longest * 0.49);
  $("sheet-text").style.fontSize = `${Math.min(17, Math.max(13.5, size))}px`;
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

start().catch(() => show("login"));
