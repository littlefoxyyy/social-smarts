// The whole interface. Text from posts and reports is only ever set as text,
// never as HTML, so nothing inside a post can add markup, links or scripts.

const main = document.getElementById("main");
const actions = document.getElementById("actions");
const announce = document.getElementById("status");
const STEPS = ["resolving", "fetching", "extracting", "answering", "saving"];
const REFS_SHOWN = 4;
const LANES = ["speech", "ocr", "frame"];

let about, session;
let language = localStorage.getItem("language") === "en" ? "en" : "id";
let chosen = null;            // the evidence ID shown in the panel
let cameFrom = null;          // the reference to return to on small screens
let polling = null;
let view = "main";            // or "accounts", "history" or "friends"
let account = null;           // the signed-in user's ID
let gateProblem = null;       // why signing in is not possible right now
let past = null;              // the history page: { shared, label, items, next, loading, problem }
let labels = [];              // every label in the user's history: { name, entries }
let friends = null;           // { me, friends, requests, sent }, once loaded
let friendsProblem = null;
const friendDraft = { name: null, code: "" };
let connecting = null;        // the platform being connected, or "all"
let accountsProblem = null;
let afterLogin = null;        // the platform whose post should be tried again after signing in
let browser = null;           // where the user says they are signed in
const draft = { type: "link", link: "", text: "", caption: "", question: "", video: null };

// Helpers

function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "style") for (const [k, v] of Object.entries(value)) node.style.setProperty(k, v);
    else if (key === "value") node.value = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function t(key, values = {}) {
  return about.text[language][key].replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

function clock(seconds) {
  const s = Math.floor(seconds);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function when(item) {
  if (item.start_s === null) return "";
  const [a, b] = [clock(item.start_s), clock(item.end_s)];
  return a === b ? a : `${a}–${b}`;
}

/** The platform a pasted link belongs to. The server checks the link itself. */
function detect(text) {
  const link = text.match(/https?:\/\/\S+/)?.[0] ?? `https://${text.trim()}`;
  try { return about.hosts[new URL(link).hostname] ?? null; } catch { return null; }
}

const evidence = (id) => session.post?.evidence.find((e) => e.id === id);

class Problem extends Error {
  constructor(status, text) { super(`HTTP ${status}`); this.status = status; this.text = text; }
}

/** Every request carries a token from Clerk, which renews it about once a minute. */
async function send(path, { method = "GET", data, body } = {}) {
  const token = await window.Clerk?.session?.getToken();
  return fetch(path, {
    method,
    headers: { "X-Insights": "1", ...(token && { Authorization: `Bearer ${token}` }), ...(data && { "Content-Type": "application/json" }) },
    body: data ? JSON.stringify(data) : body,
  });
}

async function call(path, options) {
  const response = await send(path, options);
  if (response.status === 401) { location.reload(); return new Promise(() => {}); }
  if (response.status === 422) throw new Problem(422, (await response.json()).error);
  if (!response.ok) throw new Problem(response.status);
  return response.status === 204 ? null : response.json();
}

const both = (key) => ({ id: about.text.id[key], en: about.text.en[key] });

function localProblem(key) {
  session.step = null;
  session.error = { code: key, text: both(key) };
  render();
}

// Work

async function act(work) {
  try {
    session = await work();
    render();
    poll();
  } catch (error) {
    if (error.status === 409) return refreshNow();
    localProblem(error.status === 413 ? "video_too_large" : error.status ? "unexpected" : "server_gone");
  }
}

async function refreshNow() { session = await call("/api/session"); render(); poll(); }

function poll() {
  clearTimeout(polling);
  if (!session.step) return;
  polling = setTimeout(async () => {
    try {
      const before = JSON.stringify([session.step, session.results.length]);
      session = await call("/api/session");
      if (JSON.stringify([session.step, session.results.length]) !== before || !session.step) render();
      poll();
    } catch { localProblem("server_gone"); }
  }, 500);
}

function analyze(event) {
  event?.preventDefault();
  const { type, question } = draft;
  if ((type === "link" && !draft.link.trim()) || (type === "text" && !draft.text.trim()) || (type === "video" && !draft.video)) {
    main.querySelector(".composer input:not([type=file]), .composer textarea, .composer input")?.focus();
    return;
  }
  chosen = null;
  accountsProblem = null;
  if (type === "video" && draft.video.size > about.max_upload) return localProblem("video_too_large");
  session.error = null;
  session.step = type === "video" ? "uploading" : "resolving";
  render();
  act(async () => {
    if (type === "video") {
      const suffix = draft.video.name.split(".").pop();
      try {
        await call(`/api/upload?type=${encodeURIComponent(suffix)}`, { method: "POST", body: draft.video });
      } catch (error) {
        if (error.status === 415) return { ...session, step: null, error: { code: "bad_video", text: { id: about.text.id.bad_video, en: about.text.en.bad_video } } };
        throw error;
      }
    }
    return call("/api/analyze", { method: "POST", data: {
      language, question,
      link: type === "link" ? draft.link : "",
      text: type === "text" ? draft.text : type === "video" ? draft.caption : "",
      video: type === "video",
    } });
  });
}

const ask = (question) => act(() => call("/api/ask", { method: "POST", data: { language, question } }));

async function remove() {
  chosen = null;
  Object.assign(draft, { link: "", text: "", caption: "", question: "", video: null });
  await act(() => call("/api/post", { method: "DELETE" }));
}

function confirmDelete(run, text = t("delete_confirm"), label = t("delete")) {
  const dialog = h("dialog", { "aria-labelledby": "delete-text", onclose: () => dialog.remove() },
    h("p", { id: "delete-text" }, text),
    h("div", { class: "actions" },
      h("button", { class: "button", type: "button", onclick: () => dialog.close() }, t("cancel")),
      h("button", { class: "button danger", type: "button", onclick: () => { dialog.close(); run(); } }, label)));
  document.body.append(dialog);
  dialog.showModal();
}

// Screens

function render() {
  document.documentElement.lang = language;
  if (!session) return renderGate();
  // Keep what the user is doing: the focused field and the playing video.
  const focused = document.activeElement?.id;
  const typed = document.getElementById("follow-up")?.value ?? "";
  const selection = [document.activeElement?.selectionStart, document.activeElement?.selectionEnd];
  renderActions();
  const showReport = session.post && session.step !== "uploading";
  if (view === "accounts") renderAccounts(); else if (view === "history") renderHistory(); else if (view === "friends") renderFriends(); else if (showReport) renderReport(typed); else renderStart();
  const again = focused && document.getElementById(focused);
  if (again) {
    again.focus({ preventScroll: true });
    if (selection[0] != null && again.setSelectionRange) try { again.setSelectionRange(...selection); } catch {}
  }
  announce.textContent = session.step ? stepText(session.step) : session.error ? "" : session.results.length ? t("ready") : "";
}

function renderActions() {
  const busy = Boolean(session.step);
  actions.replaceChildren(...[
    h("button", { class: "button", type: "button", id: "history", disabled: busy, "aria-pressed": String(view === "history"), onclick: () => openHistory(view !== "history") }, t("history")),
    h("button", { class: "button", type: "button", id: "friends", disabled: busy, "aria-pressed": String(view === "friends"), onclick: () => openFriends(view !== "friends") },
      t("friends"), friends?.requests.length > 0 && h("span", { class: "count", title: t("friend_requests") }, String(friends.requests.length))),
    h("button", { class: "button", type: "button", id: "accounts", disabled: busy, "aria-pressed": String(view === "accounts"), onclick: () => openAccounts(view !== "accounts") },
      t("accounts"), Object.keys(session.logins).length > 0 && h("span", { class: "count" }, String(Object.keys(session.logins).length))),
    view === "main" && session.post && !session.shared_by && h("button", { class: "button", type: "button", id: "delete", disabled: busy, onclick: () => confirmDelete(remove) }, t("delete")),
    view === "main" && session.post && h("button", { class: "button", type: "button", id: "new", disabled: busy, onclick: startOver }, t("new_post")),
    languages(),
    h("div", { class: "user" }, userButton),
  ].filter(Boolean));
}

function languages() {
  return h("div", { class: "segments", role: "group", "aria-label": t("language") },
    ["id", "en"].map((code) => h("button", {
      type: "button", id: `language-${code}`, lang: code, "aria-pressed": String(language === code),
      "aria-label": code === "id" ? "Bahasa Indonesia" : "English",
      onclick: () => { language = code; localStorage.setItem("language", code); render(); },
    }, code.toUpperCase())));
}

function startOver() {
  // The saved material stays until it is deleted or the session ends.
  session = { ...session, post: null, results: [], error: null };
  Object.assign(draft, { link: "", text: "", caption: "", question: "", video: null });
  chosen = null;
  render();
  main.querySelector("input, textarea")?.focus();
}

function stepText(step) {
  const platform = session.post?.source.platform ?? (draft.type === "link" ? detect(draft.link) : null);
  if (step === "fetching" && about.platforms[platform]) return t("fetching_from", { platform: about.platforms[platform] });
  return t(step, { model: about.model });
}

function renderStart() {
  const busy = Boolean(session.step);
  main.replaceChildren(h("div", { class: "start" },
    h("h1", {}, t("headline")),
    h("p", { class: "lead" }, t("tagline")),
    busy ? progress() : composer(),
    h("p", { class: "disclosure" }, t("disclosure", { n: about.max_images, provider: about.provider, model: about.model })),
    h("p", { class: "disclosure" }, t("history_notice"))));
}

function progress() {
  const alone = session.step === "opening" || (session.step === "saving" && session.results.length > 0);
  const steps = alone ? [session.step] : session.step === "uploading" || draft.type === "video" ? ["uploading", ...STEPS] : STEPS;
  const at = steps.indexOf(session.step);
  return h("div", { class: "card progress" }, h("ol", {},
    steps.map((step, i) => h("li", { class: i < at ? "done" : i === at ? "now" : null, "aria-current": i === at ? "step" : null }, stepText(step)))));
}

function field(id, label, key, props = {}, tag = "input") {
  return h("div", { class: "field" },
    h("label", { for: id }, t(label)),
    h(tag, { id, value: draft[key], autocomplete: "off", ...props, oninput: (e) => { draft[key] = e.target.value; } }));
}

function composer() {
  const { type } = draft;
  const choose = (next) => { draft.type = next; session.error = null; render(); };
  return h("form", { class: "card composer", onsubmit: analyze, novalidate: true },
    h("div", { class: "segments", role: "group", "aria-label": t("input_type"), style: { "justify-self": "start" } },
      ["link", "video", "text"].map((name) => h("button", {
        type: "button", id: `type-${name}`, "aria-pressed": String(type === name), onclick: () => choose(name),
      }, t(`from_${name}`)))),
    type === "link" && linkField(),
    type === "video" && videoField(),
    type === "video" && field("caption", "caption_optional", "caption"),
    type === "text" && field("text", "post_text", "text", {}, "textarea"),
    field("question", "question_optional", "question", { placeholder: t("question_example"), "aria-describedby": "question-hint" }),
    h("p", { class: "small muted hint", id: "question-hint" }, t("question_hint")),
    problemBox(),
    h("button", { class: "button primary", type: "submit" }, t("analyze")));
}

function linkField() {
  const readable = Object.entries(about.platforms).filter(([name]) => name !== "threads").map(([, label]) => label);
  const hint = h("p", { class: "small muted hint", id: "link-hint", "aria-live": "polite" });
  const update = () => {
    const platform = detect(draft.link);
    const words = session.logins[platform] ? t("login_active", { platform: about.platforms[platform] }) : platform === "threads" && !session.error ? about.text[language].platform_unreadable
      : platform ? t("detected", { platform: about.platforms[platform] })
      : t("link_hint", { platforms: readable.join(", ") });
    hint.classList.toggle("detected", Boolean(platform));
    if (hint.textContent !== words) hint.textContent = words;
  };
  update();
  // Not type=url: apps often share a sentence with the link inside it.
  const box = field("link", "link", "link", { inputmode: "url", spellcheck: "false", placeholder: "https://…", "aria-describedby": "link-hint" });
  box.addEventListener("input", update);
  return [box, hint];
}

function videoField() {
  if (draft.video) {
    return h("div", { class: "file" }, h("span", {}, draft.video.name),
      h("button", { class: "button", type: "button", "aria-label": t("remove_video"), onclick: () => { draft.video = null; render(); } }, "✕"));
  }
  const take = (file) => { if (file) { draft.video = file; session.error = null; render(); } };
  const zone = h("div", { class: "drop",
    ondragover: (e) => { e.preventDefault(); zone.classList.add("over"); },
    ondragleave: () => zone.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); take(e.dataTransfer.files[0]); } },
    h("input", { type: "file", id: "video", accept: about.video_types.join(","), "aria-label": t("drop_video"), "aria-describedby": "video-limits", onchange: (e) => take(e.target.files[0]) }),
    h("strong", {}, t("drop_video")),
    h("span", { class: "small muted", id: "video-limits" }, t("video_limits")));
  return zone;
}

// Accounts

/** Copies logins from the user's own browser. Returns whether it worked. */
async function connect(from, platform) {
  connecting = platform || "all";
  accountsProblem = null;
  render();
  try {
    const response = await send("/api/logins", { method: "POST", data: { language, browser: from, platform: platform || "" } });
    if (response.status === 401) { location.reload(); return false; }
    if (response.ok) session = await response.json();
    else accountsProblem = response.status === 422 ? (await response.json()).error : { id: about.text.id.unexpected, en: about.text.en.unexpected };
  } catch { accountsProblem = { id: about.text.id.server_gone, en: about.text.en.server_gone }; }
  connecting = null;
  render();
  return !accountsProblem;
}

async function disconnect(platform) {
  accountsProblem = null;
  session = await call(`/api/logins/${platform}`, { method: "DELETE" });
  render();
}

function openAccounts(open) {
  view = open ? "accounts" : "main";
  accountsProblem = null;
  render();
  scrollTo(0, 0);
  if (open) main.querySelector("h1").focus({ preventScroll: true });
}

/** Opens the separate sign-in window, then waits until the server says it is closed. */
async function signIn(platform, retry = false) {
  accountsProblem = null;
  afterLogin = retry ? platform : null;
  try {
    session = await call("/api/window", { method: "POST", data: { language, platform } });
    render();
    followWindow();
  } catch (error) {
    accountsProblem = about.text && { id: about.text.id.server_gone, en: about.text.en.server_gone };
    if (error.status === 409) return refreshNow();
    render();
  }
}

let following = null;

function followWindow() {
  clearTimeout(following);
  if (!session.window) return windowClosed();
  following = setTimeout(async () => {
    try { session = await call("/api/session"); } catch { return localProblem("server_gone"); }
    if (session.window) followWindow(); else windowClosed();
  }, 1000);
}

function windowClosed() {
  const platform = afterLogin;
  afterLogin = null;
  accountsProblem = session.window_error;
  if (platform && session.logins[platform] && !session.step) analyze(); else render();
}

async function closeWindow(cancel) {
  clearTimeout(following);
  session = await call(`/api/window${cancel ? "?cancel=1" : ""}`, { method: "DELETE" });
  windowClosed();
}

function windowButtons() {
  return h("div", { class: "actions" },
    h("button", { class: "button", type: "button", id: "window-done", onclick: () => closeWindow(false) }, t("window_done")),
    h("button", { class: "button", type: "button", id: "window-cancel", onclick: () => closeWindow(true) }, t("cancel")));
}

function renderAccounts() {
  const waiting = Boolean(connecting || session.window);
  const browsers = Object.entries(about.browsers);
  browser ??= browsers[0]?.[0];
  main.replaceChildren(h("div", { class: "start accounts" },
    h("h1", { tabindex: "-1" }, t("accounts_title")),
    h("p", { class: "lead" }, t("accounts_lead")),
    accountsProblem && h("div", { class: "alert", role: "alert" }, accountsProblem[language]),
    !about.window && h("div", { class: "alert" }, t("window_unavailable")),
    h("ul", { class: "card platforms" }, Object.entries(about.platforms).map(([id, name]) => accountRow(id, name, waiting))),
    h("p", { class: "disclosure" }, t("login_privacy")),
    h("div", { class: "actions" },
      h("button", { class: "button", type: "button", id: "back", onclick: () => openAccounts(false) }, t("back")),
      Object.keys(session.logins).length > 0 && h("button", { class: "button danger", type: "button", id: "disconnect-all", disabled: waiting, onclick: () => disconnect("all") }, t("disconnect_all"))),
    browsers.length > 0 && h("details", { class: "other", open: renderAccounts.open || null, ontoggle: (e) => { renderAccounts.open = e.target.open; } },
      h("summary", {}, t("accounts_other")),
      h("div", { class: "card connect" },
        h("div", {}, h("p", { class: "small label", id: "browser-label" }, t("accounts_browser")),
          h("div", { class: "segments", role: "group", "aria-labelledby": "browser-label" }, browsers.map(([id, name]) => h("button", {
            type: "button", id: `browser-${id}`, "aria-pressed": String(browser === id), disabled: waiting, onclick: () => { browser = id; render(); },
          }, name)))),
        h("button", { class: "button", type: "button", id: "connect-all", disabled: waiting, onclick: () => connect(browser) }, t("accounts_all"))),
      connecting && h("p", { class: "small waiting", role: "status" }, t("accounts_waiting")))));
}

function accountRow(id, name, waiting) {
  const from = session.logins[id];
  const title = id === "youtube" ? "Google / YouTube" : name;
  const opened = session.window === id;
  const state = !about.sites[id] ? t("accounts_threads")
    : opened ? t("window_open")
    : from === "window" ? t("connected")
    : from ? t("connected_from", { browser: about.browsers[from] })
    : id === "youtube" ? t("accounts_google") : t("not_connected");
  return h("li", { class: from && !opened ? "on" : null },
    h("div", {}, h("strong", {}, title), h("span", { class: "small muted state", role: opened ? "status" : null }, state)),
    opened ? windowButtons()
      : about.sites[id] && h("button", from
        ? { class: "button", type: "button", id: `account-${id}`, "aria-label": `${t("disconnect")} ${title}`, disabled: waiting, onclick: () => disconnect(id) }
        : { class: "button", type: "button", id: `account-${id}`, "aria-label": `${t("sign_in")} ${title}`, disabled: waiting || !about.window, onclick: () => signIn(id) },
        from ? t("disconnect") : t("sign_in")));
}

// History

async function openHistory(open, shared = false, label = "") {
  view = open ? "history" : "main";
  const list = past = { shared, label, items: [], next: null, loading: open };
  render();
  scrollTo(0, 0);
  if (!open) return;
  await morePast();
  // Keep the focus on a tab or label that was just chosen.
  if (view === "history" && past === list && ["", "history"].includes(document.activeElement.id)) main.querySelector("h1").focus({ preventScroll: true });
}

async function morePast() {
  const list = past;
  list.loading = true;
  list.problem = null;
  render();
  try {
    const query = new URLSearchParams({ ...(list.next && { after: list.next }), ...(list.label && { label: list.label }) });
    const [page, known] = await Promise.all([
      call(`/api/${list.shared ? "shared" : "history"}?${query}`), !list.shared && !list.next ? call("/api/labels") : labels]);
    labels = known;
    list.items.push(...page.items);
    list.next = page.next;
  } catch (error) { list.problem = both(error.status ? "history_unavailable" : "server_gone"); }
  list.loading = false;
  render();
}

function openPast(id, shared) {
  view = "main";
  chosen = null;
  session = { ...session, post: null, results: [], error: null, step: "opening" };
  render();
  act(() => call(`/api/${shared ? "shared" : "history"}/${id}/open`, { method: "POST" }));
}

async function deletePast(id) {
  past.problem = null;
  try {
    session = await call(`/api/history/${id}`, { method: "DELETE" });
    past.items = past.items.filter((item) => item.id !== id);
    labels = await call("/api/labels").catch(() => labels);
  } catch (error) { past.problem = both(error.status ? "history_not_deleted" : "server_gone"); }
  render();
}

function renderHistory() {
  const { shared, label, items, next, loading, problem } = past;
  main.replaceChildren(h("div", { class: "start accounts" },
    h("h1", { tabindex: "-1" }, t("history")),
    h("p", { class: "lead" }, t(shared ? "shared_lead" : "history_lead")),
    h("div", { class: "segments", role: "group", "aria-label": t("history") }, [false, true].map((kind) => h("button", {
      type: "button", id: kind ? "past-shared" : "past-mine", "aria-pressed": String(shared === kind), onclick: () => openHistory(true, kind),
    }, t(kind ? "history_shared" : "history_mine")))),
    !shared && labels.length > 0 && h("div", { class: "labels filter", role: "group", "aria-label": t("label_filter") },
      [{ name: "" }, ...labels].map(({ name, entries }) => h("button", {
        class: "label-chip", type: "button", id: `filter-${name}`, "aria-pressed": String(label === name), onclick: () => openHistory(true, false, name),
      }, name || t("label_all"), entries && h("span", { class: "muted" }, String(entries))))),
    problem && h("div", { class: "alert", role: "alert" }, problem[language]),
    items.length > 0 && h("ul", { class: "card platforms past" }, items.map((item) => pastRow(item, shared))),
    loading && h("p", { class: "muted waiting", role: "status" }, t("loading")),
    !loading && !problem && !items.length && h("p", { class: "muted" }, t(shared ? "shared_empty" : "history_empty")),
    h("div", { class: "actions" },
      h("button", { class: "button", type: "button", id: "back", onclick: () => openHistory(false) }, t("back")),
      (next || (problem && !items.length)) && h("button", { class: "button", type: "button", id: "more", disabled: loading, onclick: morePast }, t(next ? "history_more" : "retry")))));
}

function pastRow(item, shared) {
  const details = [shared && t("shared_by", { name: item.shared_by }), about.platforms[item.platform] ?? t(shared ? "shared_upload" : "uploaded"), item.author,
    new Date(item.created_at).toLocaleString(language, { dateStyle: "medium", timeStyle: "short" }),
    item.answers > 1 && t("history_answers", { n: item.answers }),
    item.shares > 0 && t("shared_to", { n: item.shares })].filter(Boolean).join(" · ");
  const title = item.question || item.preview || t("summary");
  return h("li", {},
    h("button", { class: "entry", type: "button", onclick: () => openPast(item.id, shared) },
      h("strong", {}, title), item.question && item.preview && h("span", { class: "small" }, item.preview),
      h("span", { class: "small muted" }, details),
      item.labels?.length > 0 && h("span", { class: "labels" }, item.labels.map((name) => h("span", { class: "label-chip" }, name)))),
    !shared && h("div", { class: "actions" },
      h("button", { class: "button", type: "button", "aria-label": `${t("label")}: ${title}`, onclick: () => labelDialog(item, title) }, t("label")),
      h("button", { class: "button", type: "button", "aria-label": `${t("share")}: ${title}`, onclick: () => shareDialog(item, title) }, t("share")),
      h("button", { class: "button danger", type: "button", "aria-label": `${t("delete_entry")}: ${title}`, onclick: () => confirmDelete(() => deletePast(item.id)) }, t("delete_entry"))));
}

/** Put labels on one history entry, or take them off. Every choice is saved at once. */
function labelDialog(item, title) {
  const content = h("div", { class: "share" });
  let changed = false;
  let saving = false;
  const dialog = h("dialog", { "aria-labelledby": "label-title", onclose: () => {
    dialog.remove();
    // The list may no longer match the chosen label, or the label may be gone.
    if (changed && past.label) openHistory(true, false, labels.some(({ name }) => name === past.label) ? past.label : "");
    else render();
  } },
    h("h2", { id: "label-title" }, t("label_title")),
    h("p", { class: "small muted share-entry" }, title),
    content,
    h("div", { class: "actions" }, h("button", { class: "button", type: "button", onclick: () => dialog.close() }, t("close"))));
  const draw = (problem, typed = "") => {
    const focused = content.contains(document.activeElement) ? document.activeElement.id : null;
    const input = h("input", { id: "label-new", value: typed, maxlength: 30, autocomplete: "off", placeholder: t("label_example") });
    content.replaceChildren(...[
      problem && h("div", { class: "alert", role: "alert" }, problem),
      labels.length > 0 && h("div", { class: "labels", role: "group", "aria-label": t("label_choose") }, labels.map(({ name }) => {
        const on = item.labels.includes(name);
        return h("button", { class: "label-chip", type: "button", id: `label-${name}`, "aria-pressed": String(on), onclick: () => change(name, on) }, name);
      })),
      h("form", { class: "field", novalidate: true, onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) change(input.value, false, true); } },
        h("label", { for: "label-new" }, t("label_new")),
        h("div", { class: "line" }, input, h("button", { class: "button primary", type: "submit", id: "label-save" }, t("label_add")))),
      h("p", { class: "small muted" }, t("label_notice")),
    ].filter(Boolean));
    if (focused) (document.getElementById(focused) ?? input).focus();
  };
  const change = async (label, on, isNew = false) => {
    if (saving) return;
    saving = true;
    let problem = null;
    try {
      const reply = await call(`/api/history/${item.id}/labels`, { method: on ? "DELETE" : "PUT", data: { language, label } });
      [item.labels, labels, changed] = [reply.entry, reply.all, true];
    } catch (error) { problem = friendProblem(error)[language]; }
    saving = false;
    // Keep what is being typed, except a new label that was just saved.
    draw(problem, isNew && !problem ? "" : document.getElementById("label-new")?.value);
  };
  draw();
  document.body.append(dialog);
  dialog.showModal();
}

/** Choose which friends can open one history entry. Every choice is saved at once. */
async function shareDialog(item, title) {
  const content = h("div", { class: "share" }, h("p", { class: "muted", role: "status" }, t("loading")));
  const dialog = h("dialog", { "aria-labelledby": "share-title", onclose: () => { dialog.remove(); render(); } },
    h("h2", { id: "share-title" }, t("share_title")),
    h("p", { class: "small muted share-entry" }, title),
    content,
    h("div", { class: "actions" }, h("button", { class: "button", type: "button", onclick: () => dialog.close() }, t("close"))));
  let chosenFriends = null;
  let saving = false;
  const draw = (problem) => {
    const focused = content.contains(document.activeElement) ? document.activeElement.id : null;
    const people = friends?.friends ?? [];
    content.replaceChildren(...[
      problem && h("div", { class: "alert", role: "alert" }, problem),
      chosenFriends && people.length > 0 && h("p", { class: "small" }, t("share_notice")),
      chosenFriends && people.length > 0 && h("ul", { class: "platforms" }, people.map((person) => {
        const on = chosenFriends.includes(person.code);
        return h("li", {}, h("div", {}, h("strong", {}, person.name), h("span", { class: "small muted" }, person.code)),
          h("button", { class: on ? "button danger" : "button primary", type: "button", id: `share-${person.code}`, "aria-disabled": saving,
            "aria-label": `${t(on ? "share_stop" : "share")}: ${person.name}`, onclick: () => change(person.code, on) }, t(on ? "share_stop" : "share")));
      })),
      chosenFriends && !people.length && h("p", {}, t("share_no_friends")),
      chosenFriends && !people.length && h("div", {}, h("button", { class: "button primary", type: "button", onclick: () => { dialog.close(); openFriends(true); } }, t("friends"))),
    ].filter(Boolean));
    if (focused) document.getElementById(focused)?.focus();
  };
  const change = async (code, on) => {
    if (saving) return;
    saving = true;
    let problem = null;
    try {
      chosenFriends = await call(`/api/history/${item.id}/shares/${code}`, { method: on ? "DELETE" : "PUT" });
      item.shares = chosenFriends.length;
    } catch (error) { problem = friendProblem(error)[language]; }
    saving = false;
    draw(problem);
  };
  document.body.append(dialog);
  dialog.showModal();
  try {
    [friends, chosenFriends] = await Promise.all([call("/api/friends"), call(`/api/history/${item.id}/shares`)]);
    draw();
  } catch (error) { draw(friendProblem(error)[language]); }
}

// Friends

const friendProblem = (error) => error.text ?? both(error.status ? "unexpected" : "server_gone");

/** Loads or changes the friends list; the server always answers with the whole list. */
async function changeFriends(path = "", options) {
  friendsProblem = null;
  try {
    friends = await call(`/api/friends${path}`, options);
    return true;
  } catch (error) {
    friendsProblem = friendProblem(error);
    return false;
  } finally { render(); }
}

async function openFriends(open) {
  view = open ? "friends" : "main";
  friendsProblem = null;
  Object.assign(friendDraft, { name: null, code: "" });
  render();
  scrollTo(0, 0);
  if (!open) return;
  await changeFriends();
  if (view === "friends") main.querySelector("h1").focus({ preventScroll: true });
}

async function saveName(event) {
  event.preventDefault();
  if (await changeFriends("/name", { method: "PUT", data: { language, name: friendDraft.name ?? "" } })) {
    friendDraft.name = null;
    render();
    announce.textContent = t("ready");
  }
}

async function addFriend(code) {
  if (await changeFriends("", { method: "POST", data: { language, code } })) { friendDraft.code = ""; render(); }
}

const removeFriend = (code) => changeFriends(`/${code}`, { method: "DELETE" });

function friendForm(id, label, button, value, change, submit, props = {}) {
  return h("form", { class: "field", onsubmit: submit, novalidate: true },
    h("label", { for: id }, t(label)),
    h("div", { class: "line" },
      h("input", { id, value, autocomplete: "off", ...props, oninput: (e) => change(e.target.value) }),
      h("button", { class: "button primary", type: "submit", id: `${id}-save` }, t(button))));
}

function people(title, list, buttons) {
  return list.length > 0 && h("section", {}, h("h2", {}, t(title)),
    h("ul", { class: "card platforms" }, list.map((person) => h("li", {},
      h("div", {}, h("strong", {}, person.name), h("span", { class: "small muted" }, person.code)),
      h("div", { class: "actions" }, buttons(person))))));
}

function personButton(person, label, kind, run) {
  return h("button", { class: `button ${kind}`, type: "button", "aria-label": `${t(label)}: ${person.name}`, onclick: run }, t(label));
}

function renderFriends() {
  const me = friends?.me;
  friendDraft.name ??= friends ? me?.name ?? window.Clerk?.user?.fullName ?? "" : null;
  const copy = (event) => {
    const button = event.currentTarget;
    navigator.clipboard.writeText(me.code).then(() => { button.textContent = announce.textContent = t("friend_copied"); }, () => {});
  };
  main.replaceChildren(h("div", { class: "start accounts friends" },
    h("h1", { tabindex: "-1" }, t("friends")),
    h("p", { class: "lead" }, t("friends_lead")),
    friendsProblem && h("div", { class: "alert", role: "alert" }, friendsProblem[language]),
    !friends && !friendsProblem && h("p", { class: "muted waiting", role: "status" }, t("loading")),
    friends && h("div", { class: "card composer" },
      me && h("div", { class: "field" }, h("span", { class: "label" }, t("friend_code")),
        h("div", { class: "line" }, h("code", { class: "code" }, me.code),
          h("button", { class: "button", type: "button", id: "copy-code", onclick: copy }, t("friend_copy")))),
      me && friendForm("friend-code", "friend_add_label", "friend_add", friendDraft.code, (value) => { friendDraft.code = value; },
        (event) => { event.preventDefault(); if (friendDraft.code.trim()) addFriend(friendDraft.code); },
        { placeholder: "XXXXX-XXXXX", spellcheck: "false", autocapitalize: "characters", maxlength: 40 }),
      friendForm("friend-name", "friend_name", "friend_save", friendDraft.name, (value) => { friendDraft.name = value; }, saveName, { maxlength: 40 }),
      !me && h("p", { class: "small muted hint" }, t("friend_name_hint"))),
    me && [
      people("friend_requests", friends.requests, (person) => [
        personButton(person, "friend_accept", "primary", () => addFriend(person.code)),
        personButton(person, "friend_decline", "", () => removeFriend(person.code))]),
      people("friends", friends.friends, (person) => personButton(person, "friend_remove", "danger",
        () => confirmDelete(() => removeFriend(person.code), t("friend_remove_confirm", { name: person.name }), t("friend_remove")))),
      people("friend_sent", friends.sent, (person) => personButton(person, "cancel", "", () => removeFriend(person.code))),
      !friends.friends.length && h("p", { class: "muted none" }, t("friends_empty")),
    ],
    h("div", { class: "actions" },
      h("button", { class: "button", type: "button", id: "back", onclick: () => openFriends(false) }, t("back")),
      !friends && friendsProblem && h("button", { class: "button", type: "button", id: "again", onclick: () => changeFriends() }, t("retry")))));
}

/** Shown when a post could not be read without a login. */
function loginSteps() {
  const platform = detect(draft.link);
  if (!about.sites[platform] || !about.window || draft.type !== "link") return null;
  return h("div", { class: "login" },
    session.window ? [h("p", { role: "status" }, t("window_open")), windowButtons()]
      : h("div", {}, h("button", { class: "button primary", type: "button", id: "login-open", onclick: () => signIn(platform, true) }, t("login_open", { platform: about.platforms[platform] }))),
    accountsProblem && h("p", { class: "small problem", role: "alert" }, accountsProblem[language]),
    h("p", { class: "small muted" }, t("login_privacy")));
}

function problemBox() {
  const { error } = session;
  if (!error) return null;
  const steps = error.code === "login_required" && !session.post && loginSteps();
  const offerUpload = ["post_blocked", "download_failed", "unreachable", "unsupported_host", "photo_post", "platform_unreadable", "login_required", "live_video", "too_long", "no_evidence"].includes(error.code) && draft.type === "link";
  const unsaved = error.code === "history_not_saved";
  const buttons = [
    unsaved && h("button", { class: "button", type: "button", onclick: () => act(() => call("/api/save", { method: "POST" })) }, t("save_again")),
    session.post && !unsaved && error.code !== "history_not_deleted" && h("button", { class: "button", type: "button", onclick: () => ask(session.question) }, t("retry")),
    error.saved && h("button", { class: "button", type: "button", onclick: () => act(() => call("/api/use-saved", { method: "POST" })) },
      t("use_saved", { time: new Date(error.saved).toLocaleString(language) })),
    offerUpload && h("button", { class: "button", type: "button", onclick: () => { draft.type = "video"; session.error = null; render(); } }, t("upload_instead")),
    offerUpload && h("button", { class: "button", type: "button", onclick: () => { draft.type = "text"; session.error = null; render(); } }, t("paste_instead")),
  ].filter(Boolean);
  return h("div", { class: "alert", role: "alert" }, h("p", {}, error.text[language]), steps,
    steps && h("p", { class: "small muted" }, t("login_other")),
    buttons.length ? h("div", { class: "actions" }, buttons) : null);
}

// Report

let player = null;            // kept between renders so the video keeps its place

function renderReport(typed) {
  const { post, results } = session;
  const input = h("input", { id: "follow-up", placeholder: t("follow_up"), "aria-label": t("follow_up"), autocomplete: "off", maxlength: 2000, value: typed });
  const busy = Boolean(session.step);
  const playing = player?.isConnected && !player.paused;
  main.replaceChildren(h("div", { class: "work" },
    h("div", { class: "report" },
      session.shared_by && h("p", { class: "shared small", role: "note" }, t("shared_open", { name: session.shared_by })),
      results.map((result, i) => resultView(result, i, i === results.length - 1)),
      busy && progress(),
      problemBox(),
      !busy && results.length > 0 && results.every((r) => r.question) &&
        h("div", {}, h("button", { class: "button", type: "button", id: "summarize", onclick: () => ask("") }, t("summarize"))),
      coverage(),
      h("div", { class: "ask-place" }, h("form", { class: "card ask", onsubmit: (e) => {
        e.preventDefault();
        const question = input.value.trim();
        if (question && !session.step) { input.value = ""; ask(question); }
      } }, input, h("button", { class: "button primary", type: "submit", disabled: busy }, t("send"))))),
    panel(post)));
  if (playing) player.play().catch(() => {});
  if (busy && results.length) main.querySelector(".progress").scrollIntoView({ block: "center" });
  else if (results.length > 1 && results.length !== renderReport.shown) main.querySelector(".result:last-of-type").scrollIntoView({ block: "start" });
  renderReport.shown = results.length;
}

function resultView(result, index, latest) {
  const { answer } = result;
  const tag = result.answer_failed ? null : { partial: "partial_answer", unanswerable: "unanswerable" }[answer.status];
  const sections = result.sections
    .filter((name) => result[name].length)
    .map((name) => h("section", { class: `section${name === "conflicts" ? " conflict" : ""}` }, h("h3", {}, t(name)),
      h("ul", {}, result[name].map((entry) => h("li", {}, h("p", {}, entry.text ?? entry), references(entry.evidence))))));
  const extra = [
    ...sections,
    result.claims_removed ? h("p", { class: "small muted" }, t("removed", { n: result.claims_removed })) : null,
    h("div", { class: "actions" }, h("span", { class: "small muted" }, t("export")),
      ["md", "json"].map((kind) => h("a", { class: "button", href: `/export/${index}.${kind}`, download: true }, kind === "md" ? "Markdown" : "JSON"))),
  ];
  return h("article", { class: "result" },
    h("div", { class: "answer" },
      h("h2", { class: "asked small" }, result.question || t("summary")),
      tag && h("span", { class: "tag" }, t(tag)),
      h("p", { class: result.question ? "text" : "text summary" }, result.answer_failed ? t("answer_failed") : answer.text),
      references(answer.evidence)),
    latest ? h("div", { class: "sections" }, extra) : h("details", {}, h("summary", {}, t("details")), h("div", { class: "sections" }, extra)));
}

function references(ids = []) {
  const items = [...new Set(ids)].map(evidence).filter(Boolean);
  if (!items.length) return null;
  const buttons = items.map((item) => h("button", {
    class: `ref ${item.kind}`, type: "button", "data-evidence": item.id, "aria-pressed": String(chosen === item.id),
    onclick: (e) => show(item.id, e.currentTarget),
  }, [t(item.kind), when(item)].filter(Boolean).join(" ")));
  const extra = buttons.length > REFS_SHOWN + 1 ? buttons.slice(REFS_SHOWN) : [];
  for (const button of extra) button.hidden = true;
  const more = extra.length > 0 && h("button", {
    class: "ref more", type: "button", "aria-label": t("more_references", { n: extra.length }),
    onclick: () => { for (const button of extra) button.hidden = false; extra[0].focus(); more.remove(); },
  }, `+${extra.length}`);
  return h("div", { class: "refs" }, buttons, more);
}

function coverage() {
  return h("section", { class: "section" }, h("h3", {}, t("coverage")),
    h("dl", { class: "coverage small" }, session.post.coverage[language].map((row) => h("div", {},
      h("dt", {}, row.name), h("dd", {}, row.label, row.details && h("span", { class: "muted" }, ` · ${row.details}`))))),
    h("p", { class: "small muted", style: { "margin-top": "12px" } }, t("limits")));
}

// Evidence panel

function panel(post) {
  const { source } = post;
  const timed = post.evidence.filter((e) => e.start_s !== null);
  const duration = source.duration_seconds;
  const cited = new Set(session.results.flatMap((r) => [r.answer, ...r.observations, ...r.interpretations, ...r.conflicts].flatMap((c) => c.evidence)));
  const node = h("aside", { class: "card panel", id: "panel", "aria-label": t("evidence") });
  const stage = h("div", { id: "stage" });
  if (post.has_video) {
    if (player?.dataset.post !== post.id) {
      player = h("video", { controls: true, playsinline: true, preload: "metadata", src: `/media/video?${post.id}`, "data-post": post.id });
      player.addEventListener("error", () => player.replaceWith(h("p", { class: "small muted" }, t("no_video"))));
    }
    stage.append(player);
  }
  node.append(stage);

  if (duration && timed.length) {
    const head = h("div", { class: "playhead", style: { left: "0%" } });
    const lanes = LANES.filter((kind) => timed.some((e) => e.kind === kind));
    // The list below offers the same choices to keyboard and screen reader users.
    node.append(h("div", { class: "lanes", "aria-hidden": "true" }, lanes.map((kind) => h("div", { class: `lane ${kind}` },
      timed.filter((e) => e.kind === kind).map((e) => h("button", {
        type: "button", tabindex: "-1", "data-evidence": e.id, title: `${when(e)} ${e.text ?? t(e.kind)}`,
        class: [cited.has(e.id) && "cited", chosen === e.id && "chosen"].filter(Boolean).join(" ") || null,
        style: { left: `${(100 * e.start_s) / duration}%`, width: `${Math.min(100 - (100 * e.start_s) / duration, (100 * (e.end_s - e.start_s)) / duration)}%` },
        onclick: () => show(e.id),
      })))), post.has_video && head));
    node.append(h("div", { class: "lane-names" }, lanes.map((kind) => h("span", { class: kind }, t(kind)))));
    if (post.has_video) {
      const move = () => { head.style.left = `${Math.min(100, (100 * player.currentTime) / duration)}%`; };
      player.ontimeupdate = move;
      move();
    }
  }

  node.append(h("div", { id: "source" }, sourceText()));
  const list = post.evidence.filter((e) => e.kind !== "frame" || cited.has(e.id));
  node.append(h("details", { open: panel.open || null, ontoggle: (e) => { panel.open = e.target.open; } },
    h("summary", {}, t("all_evidence")),
    h("div", { class: "all" }, list.map((e) => h("button", { type: "button", "data-evidence": e.id, "aria-pressed": String(chosen === e.id), onclick: () => show(e.id) },
      h("time", {}, when(e) || t(e.kind)), h("span", {}, e.text ?? t(e.kind)))))));
  if (source.url) {
    node.append(h("div", { class: "actions" },
      h("a", { class: "button", href: source.url, target: "_blank", rel: "noreferrer" }, t("open_post", { platform: about.platforms[source.platform] })),
      post.can_refresh && h("button", { class: "button", type: "button", disabled: Boolean(session.step),
        onclick: () => act(() => call("/api/analyze", { method: "POST", data: { language, question: session.question, refresh: true } })) }, t("refresh"))));
  }
  return node;
}

function sourceText() {
  const item = evidence(chosen);
  if (!item) return h("p", { class: "small muted" }, t("choose_evidence"));
  return h("div", { class: `source-text ${item.kind}` },
    h("strong", { class: "small" }, [t(item.kind), when(item)].filter(Boolean).join(" · "), item.unclear && ` (${t("unclear")})`),
    item.text && h("blockquote", {}, item.text),
    item.kind === "frame" && h("img", { class: "still", src: `/media/${item.id}?${session.post.id}`, alt: `${t("frame")} ${when(item)}` }),
    cameFrom && h("button", { class: "button back", type: "button", onclick: () => { cameFrom?.scrollIntoView({ block: "center" }); cameFrom?.focus({ preventScroll: true }); } }, t("back_to_report")));
}

function show(id, origin = null) {
  chosen = id;
  cameFrom = origin;
  const item = evidence(id);
  if (player?.isConnected && item.start_s !== null) { player.pause(); player.currentTime = item.start_s; }
  document.getElementById("source").replaceChildren(sourceText());
  for (const node of document.querySelectorAll("[data-evidence]")) {
    const on = node.dataset.evidence === id;
    if (node.hasAttribute("aria-pressed")) node.setAttribute("aria-pressed", String(on));
    else node.classList.toggle("chosen", on);
  }
  announce.textContent = [t(item.kind), when(item), item.text].filter(Boolean).join(" ");
  if (origin && matchMedia("(max-width: 860px)").matches) document.getElementById("panel").scrollIntoView({ block: "start" });
}

// Signing in. Clerk draws the form and the account button; the server checks every token.

// Clerk replaces the class of the elements it draws in, so styles must not depend on one.
const signInForm = h("div");
const userButton = h("div");
let formShown = false;

function renderGate() {
  actions.replaceChildren(languages());
  main.replaceChildren(h("div", { class: "start gate" },
    h("h1", {}, t("headline")),
    h("p", { class: "lead" }, t("sign_in_lead")),
    gateProblem ? h("div", { class: "alert", role: "alert" }, t(gateProblem)) : [h("p", { class: "muted loading", role: "status" }, t("loading")), !account && signInForm]));
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const script = h("script", { src, crossorigin: "anonymous", "data-clerk-publishable-key": about.clerk.key });
    script.addEventListener("load", resolve);
    script.addEventListener("error", reject);
    document.head.append(script);
  });
}

/** Clerk calls this at the start and whenever the user or their token changes. */
async function follow({ user }) {
  if (user === undefined || (user && user.id === account)) return;
  if (user && !account) return enter(user.id);
  // Signed out, or switched to another account: nothing of the last user may stay.
  const left = account;
  account = null;
  clearTimeout(polling);
  await fetch("/api/sign-in", { method: "DELETE", headers: { "X-Insights": "1" } }).catch(() => {});
  if (left) return location.reload();
  if (!signInForm.isConnected) render();
  if (!formShown) window.Clerk.mountSignIn(signInForm, { withSignUp: true });
  formShown = true;
}

async function enter(id) {
  account = id;
  render();
  try {
    const response = await send("/api/sign-in", { method: "POST" });
    if (!response.ok) throw new Problem(response.status);
    session = await response.json();
  } catch (error) {
    gateProblem = error.status === 401 ? "login_refused" : error.status === 503 ? "login_unreachable" : "server_gone";
    return render();
  }
  window.Clerk.mountUserButton(userButton);
  render();
  poll();
  if (session.window) followWindow();
  // Shows waiting requests in the header. A problem is shown when the page is opened.
  call("/api/friends").then((list) => { friends ??= list; if (view === "main") renderActions(); }).catch(() => {});
  // Tells the server this page is still open, so it keeps the material on this computer.
  setInterval(() => { if (!session.step) call("/api/session").catch(() => {}); }, 30_000);
}

// Start

about = await (await fetch("/api/about")).json();
render();
try {
  for (const src of about.clerk.scripts) await loadScript(src);
  await window.Clerk.load({ ui: { ClerkUI: window.__internal_ClerkUICtor }, telemetry: false });
  window.Clerk.addListener(follow);
} catch {
  gateProblem = "login_unreachable";
  render();
}
