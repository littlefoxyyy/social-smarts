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
let gemini = { busy: false, problem: null, code: "", reading: false, unread: false };   // signing in to the user's Antigravity account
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
  node.append(...children.flat(2).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

function t(key, values = {}) {
  return (about.text[language][key] ?? key.replaceAll("_", " ")).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

function clock(seconds) {
  const s = Math.floor(seconds);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function when(item) {
  if (item.photo) return String(item.photo);
  if (item.start_s === null) return "";
  const [a, b] = [clock(item.start_s), clock(item.end_s)];
  return a === b ? a : `${a}–${b}`;
}

const kindName = (item) => t(item.photo && item.kind === "ocr" ? "photo_text" : item.kind);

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
      if (!session.step) loadLimits();     // a report has just used some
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
  return t(step, { model: modelName() });
}

function renderStart() {
  const busy = Boolean(session.step);
  main.replaceChildren(h("div", { class: "start" }, [
    h("h1", {}, t("headline")),
    h("p", { class: "lead" }, t("tagline")),
    busy ? progress() : session.gemini.signed_in ? composer() : geminiCard(),
    session.gemini.signed_in && h("p", { class: "disclosure" }, t("gemini_disclosure", { n: about.max_images, model: modelName() })),
    h("p", { class: "disclosure" }, t("history_notice"))].filter(Boolean)));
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
    modelPicker(),
    limitsView(),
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

// The user's own Gemini account. Google shows a code, which the user brings back here.

const modelName = () => session.gemini.models.find((m) => m.id === session.gemini.model)?.name ?? "Gemini";

async function changeGemini(path, options) {
  gemini.busy = true;
  gemini.problem = null;
  render();
  try { session = await call(`/api/gemini${path}`, options); } catch (error) {
    gemini.problem = error.status === 409 ? null : friendProblem(error);
    // A code that was refused also ends that sign-in on the server.
    await call("/api/session").then((state) => { session = state; }, () => {});
  }
  gemini.busy = false;
  if (session.gemini.signed_in && session.error?.code === "agy_sign_in") session.error = null;
  render();
  if (session.gemini.signed_in && !session.gemini.limits) loadLimits();
}

/** Takes a few seconds, so the page never waits for it. */
async function loadLimits() {
  if (gemini.reading || !session.gemini.signed_in) return;
  gemini.reading = true;
  gemini.unread = false;
  render();
  try { session.gemini = (await call("/api/gemini/limits")).gemini; } catch { gemini.unread = true; }
  gemini.reading = false;
  render();
}

const WINDOWS = { "5h": "5h", "5-hour": "5h", "5_hour": "5h", "five_hour": "5h", "five-hour": "5h", daily: "daily", "24h": "daily", weekly: "weekly", "7d": "weekly", monthly: "monthly" };

function limitsView() {
  const { limits, signed_in } = session.gemini;
  if (!signed_in) return null;
  const groups = [...new Set((limits ?? []).map((limit) => limit.group))];
  return h("div", { class: "limits small" },
    h("div", { class: "limits-head" }, h("span", { class: "label" }, t("limits_title")),
      h("button", { class: "button", type: "button", id: "limits-refresh", disabled: gemini.reading || Boolean(session.step), onclick: loadLimits }, t(gemini.reading ? "loading" : "limits_refresh"))),
    gemini.unread && h("p", { class: "muted", role: "status" }, t("limits_failed")),
    limits?.length === 0 && h("p", { class: "muted" }, t("limits_none")),
    groups.map((group) => h("div", { class: "limit-group" }, group && h("span", { class: "muted" }, group),
      limits.filter((limit) => limit.group === group).map(limitRow))));
}

function limitRow({ name, window: period, left, resets }) {
  const known = typeof left === "number";
  const title = WINDOWS[period] ? t(`limit_${WINDOWS[period]}`) : name || period;
  // Rounded down, so 0% is never shown as something left.
  const amount = known ? t("limit_left", { n: Math.floor(Math.max(0, Math.min(1, left)) * 100) }) : t("limit_unknown");
  const time = resets && !Number.isNaN(Date.parse(resets)) && new Date(resets).toLocaleString(language, { dateStyle: "medium", timeStyle: "short" });
  return h("div", { class: known && left < 0.2 ? "limit low" : "limit" },
    h("div", { class: "limit-text" }, h("span", {}, title), h("strong", {}, amount)),
    known && h("div", { class: "limit-bar", "aria-hidden": "true" }, h("span", { style: { width: `${Math.max(0, Math.min(1, left)) * 100}%` } })),
    time && h("span", { class: "muted" }, t("limit_resets", { time })));
}

function geminiCard() {
  const { signed_in, checked, email, sign_in_page } = session.gemini;
  const { busy, problem } = gemini;
  const cancel = h("button", { class: "button", type: "button", id: "gemini-cancel", disabled: busy, onclick: () => { gemini.code = ""; changeGemini("/sign-in", { method: "DELETE" }); } }, t("cancel"));
  const connect = async (event) => {
    event.preventDefault();
    const code = gemini.code.trim();
    if (!code || busy) return;
    gemini.code = "";
    await changeGemini("/sign-in", { method: "PUT", data: { language, code } });
  };
  return h("div", { class: "card composer gemini" },
    problem && h("div", { class: "alert", role: "alert" }, problem[language]),
    signed_in ? [
      h("div", { class: "line" }, h("div", {}, h("strong", {}, t("connected")), h("span", { class: "small muted state" }, email)),
        h("button", { class: "button", type: "button", id: "gemini-disconnect", disabled: busy, "aria-label": `${t("disconnect")} Gemini`,
          onclick: () => confirmDelete(() => changeGemini("", { method: "DELETE" }), t("gemini_disconnect_confirm"), t("disconnect")) }, t("disconnect"))),
      modelPicker(),
      limitsView(),
    ] : [
      h("h2", {}, t("gemini_title")),
      h("p", {}, t("gemini_lead")),
      sign_in_page ? [
        h("p", {}, t("gemini_step_open")),
        h("div", { class: "actions" }, h("a", { class: "button primary", id: "gemini-page", href: sign_in_page, target: "_blank", rel: "noreferrer" }, t("gemini_open")), cancel),
        h("form", { class: "field", novalidate: true, onsubmit: connect },
          h("label", { for: "gemini-code" }, t("gemini_code")),
          h("div", { class: "line" },
            h("input", { id: "gemini-code", value: gemini.code, autocomplete: "off", spellcheck: "false", maxlength: 4000, oninput: (e) => { gemini.code = e.target.value; } }),
            h("button", { class: "button primary", type: "submit", id: "gemini-connect", disabled: busy }, t("gemini_connect")))),
      ] : checked ? h("div", {}, h("button", { class: "button primary", type: "button", id: "gemini-start", disabled: busy, onclick: () => changeGemini("/sign-in", { method: "POST" }) }, t("gemini_start")))
        : !busy && h("div", {}, h("button", { class: "button", type: "button", id: "gemini-again", onclick: () => changeGemini("") }, t("retry"))),
      h("p", { class: "small muted" }, t("gemini_privacy")),
    ],
    busy && h("p", { class: "small muted waiting", role: "status" }, t("gemini_waiting")));
}

function modelPicker(id = "model") {
  const { models, model, signed_in } = session.gemini;
  return signed_in && h("div", { class: "field" },
    h("label", { for: id }, t("model")),
    h("select", { id, disabled: gemini.busy || Boolean(session.step), onchange: (e) => changeGemini("/model", { method: "PUT", data: { language, model: e.target.value } }) },
      models.map(({ id: key, name }) => h("option", { value: key, selected: key === model }, name))));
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
    h("h1", { tabindex: "-1" }, t("accounts")),
    h("h2", {}, "Gemini"),
    geminiCard(),
    h("h2", {}, t("accounts_title")),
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
  const offerUpload = ["post_blocked", "download_failed", "unreachable", "unsupported_host", "platform_unreadable", "login_required", "live_video", "too_long", "no_evidence"].includes(error.code) && draft.type === "link";
  const unsaved = error.code === "history_not_saved";
  const buttons = [
    unsaved && h("button", { class: "button", type: "button", onclick: () => act(() => call("/api/save", { method: "POST" })) }, t("save_again")),
    session.post && !unsaved && error.code !== "history_not_deleted" && h("button", { class: "button", type: "button", onclick: () => ask(session.question) }, t("retry")),
    error.saved && h("button", { class: "button", type: "button", onclick: () => act(() => call("/api/use-saved", { method: "POST" })) },
      t("use_saved", { time: new Date(error.saved).toLocaleString(language) })),
    offerUpload && h("button", { class: "button", type: "button", onclick: () => { draft.type = "video"; session.error = null; render(); } }, t("upload_instead")),
    offerUpload && h("button", { class: "button", type: "button", onclick: () => { draft.type = "text"; session.error = null; render(); } }, t("paste_instead")),
  ].filter(Boolean);
  if (error.code === "agy_sign_in" && !session.gemini.signed_in && session.post) return geminiCard();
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
      } }, input, h("button", { class: "button primary", type: "submit", disabled: busy }, t("send")))), modelPicker(), limitsView()),
    panel(post)));
  if (playing) player.play().catch(() => {});
  if (busy && results.length) main.querySelector(".progress").scrollIntoView({ block: "center" });
  else if (results.length > 1 && results.length !== renderReport.shown) main.querySelector(".result:last-of-type").scrollIntoView({ block: "start" });
  renderReport.shown = results.length;
}

function resultView(result, index, latest) {
  const { answer } = result;
  const tag = result.answer_failed ? null : { partial: "partial_answer", unanswerable: "unanswerable" }[answer.status];
  const names = (list) => (list ?? []).filter((name) => result[name]?.length);
  const place = (name) => `part-${index}-${name}`;
  const main = result.question ? "answer" : "summary";
  const answerPart = h("section", { class: "answer", id: place(main) },
    h("div", { class: "head" }, h("h2", { class: result.question ? "asked small" : null }, result.question || t("summary")),
      !result.answer_failed && copyButton((md) => listing(result.question || t("summary"), answer.text, md))),
    tag && h("span", { class: "tag" }, t(tag)),
    h("p", { class: result.question ? "text" : "text summary" }, result.answer_failed ? t("answer_failed") : rich(answer.text)),
    references(answer.evidence));
  const lead = names(result.lead).map((name) => h("section", { class: `section lead ${name}`, id: place(name) },
    h("div", { class: "head" }, h("h2", {}, t(name)), copyButton((md) => listing(t(name), topicsText(result[name], md), md))),
    h("ol", {}, result[name].map((topic, i) => topicCard(topic, name === "identifications" ? i + 1 : null)))));
  const sections = names(result.sections).map((name) => h("section", { class: `section${name === "conflicts" ? " conflict" : ""}`, id: place(name) },
    h("div", { class: "head" }, h("h2", {}, t(name)), copyButton((md) => listing(t(name), listText(result[name]), md))),
    h("ul", { class: "marked" }, result[name].map((entry) => h("li", {}, h("p", {}, rich(entry.text ?? entry)), references(entry.evidence))))));
  const extra = [
    ...sections,
    result.claims_removed ? h("p", { class: "small muted" }, t("removed", { n: result.claims_removed })) : null,
    h("div", { class: "actions" }, h("span", { class: "small muted" }, t("export")),
      ["md", "json"].map((kind) => h("a", { class: "button", href: `/export/${index}.${kind}`, download: true }, kind === "md" ? "Markdown" : "JSON"))),
  ];
  const parts = [...names(result.lead), main, ...names(result.sections)];
  const contents = latest && h("nav", { class: "contents", "aria-label": t("contents") },
    h("div", {}, parts.map((name) => h("button", { type: "button", onclick: () => document.getElementById(place(name)).scrollIntoView({ block: "start" }) },
      t(name), Array.isArray(result[name]) && h("span", { class: "muted" }, ` ${result[name].length}`)))),
    copyButton((md) => reportText(result, md), t("copy_all")));
  return h("article", { class: "result" }, contents, latest && lead, answerPart,
    latest ? h("div", { class: "sections" }, extra) : h("details", {}, h("summary", {}, t("details")), h("div", { class: "sections" }, lead, extra)));
}

// One thing found in the post: the idea, its points, and what can be copied from it.
function topicCard(topic, number) {
  const cited = topic.evidence.map(evidence).filter(Boolean);
  const photos = number ? cited.filter((e) => e.kind === "photo" || e.kind === "frame") : [];
  const picture = photos[0];
  // The picture stands for its own reference and for the text read from it.
  const others = cited.filter((e) => e !== picture && !(picture?.photo && e.photo === picture.photo)).map((e) => e.id);
  const name = picture && [kindName(picture), when(picture)].filter(Boolean).join(" ");
  return h("li", { class: "card topic" },
    picture && h("button", { class: "thumb", type: "button", "data-evidence": picture.id, "aria-pressed": String(chosen === picture.id), "aria-label": name, title: name,
      onclick: (e) => show(picture.id, e.currentTarget) }, h("img", { src: `/media/${picture.id}?${session.post.id}`, alt: "", loading: "lazy" }), h("span", { "aria-hidden": "true" }, picture.photo ?? when(picture))),
    h("div", { class: "topic-text" },
      h("div", { class: "head" }, h("h3", {}, number && !picture ? `${number}. ` : "", topic.title), copyButton((md) => topicText(topic, md))),
      h("p", {}, rich(topic.text)),
      topic.points?.length > 0 && h("ul", { class: "marked" }, topic.points.map((point) => h("li", {}, rich(point)))),
      references(others)),
    blocksOf(topic).length > 0 && h("div", { class: "snippets" }, blocksOf(topic).map(blockView),
      h("p", { class: "small muted" }, t("snippet_note"))));
}

// A server started before diagrams existed sends only the snippets. They must still be shown.
function blocksOf(topic) {
  return topic.blocks ?? (topic.snippets ?? []).map((snippet) => {
    const fence = "`".repeat(Math.max(3, ...(snippet.text.match(/`+/g) ?? []).map((run) => run.length + 1)));
    return { ...snippet, markdown: `${fence}\n${snippet.text}\n${fence}` };
  });
}

// A diagram, chart, table, or a piece of code or text. The server prepares both versions for copying.
function blockView(block) {
  const lines = block.text.split("\n").length;
  const plain = !block.paths && !block.rows;
  const body = block.paths ? diagramView(block) : block.rows ? tableView(block.rows) : h("pre", { tabindex: "0" }, block.text);
  return h("div", { class: `snippet block-${block.kind}` },
    h("details", { open: !plain || lines <= 8 || null }, h("summary", {}, h("strong", {}, block.label),
      h("span", { class: "muted" }, ` · ${t(`snippet_${block.kind}`)}${plain && lines > 1 ? ` · ${t("lines", { n: lines })}` : ""}${block.estimated ? ` · ${t("estimated")}` : ""}`)), body),
    copyButton((md) => (md ? block.markdown : block.text)));
}

// Boxes in steps from left to right, or from top to bottom when there is no room, with the arrows drawn between them.
function diagramView(block) {
  const drawn = block.boxes && diagramSteps(block);
  if (!drawn) return diagramLines(block);
  const { step, aside } = drawn;
  const boxes = block.boxes.map((box) => {
    const [title, ...rest] = box.text.split("\n");
    return h("div", { class: "box" }, box.group && h("small", {}, box.group), h("strong", {}, title), rest.join("\n"));
  });
  const steps = Array.from({ length: Math.max(...step) + 1 }, (_, n) => h("div", { class: "column" }, boxes.filter((_, i) => step[i] === n)));
  const labels = block.arrows.map((arrow) => arrow.label && h("em", {}, arrow.label));
  const lines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  lines.setAttribute("aria-hidden", "true");
  const back = aside.filter((n) => step[block.arrows[n].end] <= step[block.arrows[n].start]);
  const over = aside.filter((n) => !back.includes(n));
  const wordy = (list) => list.some((n) => block.arrows[n].label);
  const canvas = h("div", { class: "canvas" }, steps, lines, labels);

  const draw = () => {
    const width = node.clientWidth - 28;
    if (width <= 0) return;
    const gap = block.arrows.some((arrow, n) => arrow.label && !aside.includes(n)) ? 92 : 40;
    const across = (width - gap * (steps.length - 1)) / steps.length >= 92;
    const lane = across ? 34 : 26;
    // Room beside the steps for arrows that go back or skip a step.
    const room = (list) => (list.length ? list.length * lane + (!across && wordy(list) ? 84 : 6) : 0);
    canvas.className = `canvas ${across ? "across" : "down"}`;
    canvas.style.gap = `${across ? gap : 44}px`;
    canvas.style.padding = across ? `${room(over)}px 0 ${room(back)}px` : `0 ${room(back)}px 0 ${room(over)}px`;
    // On a small screen a wide diagram scrolls sideways instead of being squeezed.
    const widest = Math.max(...steps.map((column) => column.childElementCount));
    canvas.style.minWidth = across ? "" : `${room(back) + room(over) + widest * 104 + (widest - 1) * 10}px`;
    const place = boxes.map((box) => ({ x: box.offsetLeft, y: box.offsetTop, w: box.offsetWidth, h: box.offsetHeight }));
    const edge = { top: Math.min(...place.map((p) => p.y)), left: Math.min(...place.map((p) => p.x)),
      bottom: Math.max(...place.map((p) => p.y + p.h)), right: Math.max(...place.map((p) => p.x + p.w)) };
    lines.setAttribute("width", canvas.offsetWidth);
    lines.setAttribute("height", canvas.offsetHeight);
    lines.replaceChildren(...block.arrows.flatMap((arrow, n) => {
      const from = place[arrow.start], to = place[arrow.end];
      let path, tip, turn, middle;
      if (!aside.includes(n)) {
        const a = across ? [from.x + from.w, from.y + from.h / 2] : [from.x + from.w / 2, from.y + from.h];
        const b = across ? [to.x - 2, to.y + to.h / 2] : [to.x + to.w / 2, to.y - 2];
        middle = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        path = across ? `M${a} C${middle[0]},${a[1]} ${middle[0]},${b[1]} ${b}` : `M${a} C${a[0]},${middle[1]} ${b[0]},${middle[1]} ${b}`;
        [tip, turn] = [b, across ? 0 : 90];
      } else {
        const isBack = back.includes(n);
        const far = ((isBack ? back : over).indexOf(n) + 1) * lane - 8;
        if (across) {
          const y = isBack ? edge.bottom + far : edge.top - far;
          const a = [from.x + from.w / 2 + 8, isBack ? from.y + from.h : from.y], b = [to.x + to.w / 2 - 8, isBack ? to.y + to.h + 2 : to.y - 2];
          path = `M${a} V${y} H${b[0]} V${b[1]}`;
          [tip, turn, middle] = [b, isBack ? -90 : 90, [(a[0] + b[0]) / 2, y]];
        } else {
          const x = isBack ? edge.right + far : edge.left - far;
          const a = [isBack ? from.x + from.w : from.x, from.y + from.h / 2 + 6], b = [isBack ? to.x + to.w + 2 : to.x - 2, to.y + to.h / 2 - 6];
          path = `M${a} H${x} V${b[1]} H${b[0]}`;
          [tip, turn, middle] = [b, isBack ? 180 : 0, [x + (isBack ? 44 : -44), (a[1] + b[1]) / 2]];
        }
      }
      if (labels[n]) Object.assign(labels[n].style, { left: `${middle[0]}px`, top: `${middle[1]}px`,
        maxWidth: `${aside.includes(n) ? (across ? Math.max(120, Math.abs(from.x - to.x) - 24) : 84) : across ? gap - 22 : 200}px` });
      return [["line", { d: path }], ["tip", { d: "M0,0 L-8,-4.5 L-8,4.5 Z", transform: `translate(${tip}) rotate(${turn})` }]].map(([name, values]) => {
        const shape = document.createElementNS(lines.namespaceURI, "path");
        shape.setAttribute("class", name);
        for (const [key, value] of Object.entries(values)) shape.setAttribute(key, value);
        return shape;
      });
    }));
  };
  const node = h("div", { class: "diagram", role: "img", tabindex: "0", "aria-label": block.text }, canvas);
  new ResizeObserver(draw).observe(node);
  return node;
}

// The step each box belongs to, and the arrows that cannot go straight to the next step.
// Null when the drawing would be too tangled to read.
function diagramSteps({ boxes, arrows }) {
  const next = boxes.map((_, i) => arrows.map((arrow, n) => ({ ...arrow, n })).filter((arrow) => arrow.start === i));
  const back = new Set(), state = [];
  const visit = (i) => {
    state[i] = "open";
    for (const { end, n } of next[i]) {
      if (state[end] === "open") back.add(n);
      else if (!state[end]) visit(end);
    }
    state[i] = "done";
  };
  const reached = new Set(arrows.filter((arrow) => arrow.start !== arrow.end).map((arrow) => arrow.end));
  for (const first of [true, false]) boxes.forEach((_, i) => { if (!state[i] && (!first || !reached.has(i))) visit(i); });
  const step = boxes.map(() => 0);
  for (let round = 0; round < boxes.length; round++) {
    arrows.forEach((arrow, n) => { if (!back.has(n)) step[arrow.end] = Math.max(step[arrow.end], step[arrow.start] + 1); });
  }
  const aside = arrows.map((_, n) => n).filter((n) => back.has(n) || step[arrows[n].end] - step[arrows[n].start] > 1);
  const widest = Math.max(...step.map((n) => step.filter((other) => other === n).length));
  return arrows.length && boxes.length <= 14 && aside.length <= 3 && widest <= 4 ? { step, aside } : null;
}

function diagramLines(block) {
  return h("div", { class: "diagram" }, block.paths.map((line) => h("p", {}, line.map(([label, text], i) => h("span", { class: "step" },
    i > 0 && h("span", { class: "arrow" }, label && h("em", {}, label), " → "), h("span", { class: "box" }, text))))));
}

function tableView([head, ...rows]) {
  return h("div", { class: "table", tabindex: "0" }, h("table", {}, h("thead", {}, h("tr", {}, head.map((cell) => h("th", { scope: "col" }, cell)))),
    h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell) => h("td", {}, cell)))))));
}

// Models sometimes mark code with backticks. Everything else stays plain text.
function rich(text) {
  return String(text).split(/`([^`]+)`/).map((part, i) => (i % 2 ? h("code", {}, part) : part));
}

// Copying

// Every text is made in two versions: Markdown, or text without any marks.
const listing = (title, body, md) => `${md ? `## ${title}` : title}\n\n${body}`;
const listText = (entries) => entries.map((entry) => `- ${entry.text ?? entry}`).join("\n");

function topicText(topic, md) {
  const body = [topic.text, (topic.points ?? []).map((point) => `- ${point}`).join("\n")].filter(Boolean).join(md ? "\n\n" : "\n");
  return [md ? `### ${topic.title}` : topic.title, body,
    ...blocksOf(topic).map((block) => (md ? `**${block.label}**\n\n${block.markdown}` : `${block.label}\n${block.text}`))].join("\n\n");
}

const topicsText = (topics, md) => topics.map((topic) => topicText(topic, md)).join("\n\n");

function reportText(result, md) {
  const filled = (list) => (list ?? []).filter((name) => result[name]?.length);
  return [
    session.post.source.url,
    ...filled(result.lead).map((name) => listing(t(name), topicsText(result[name], md), md)),
    listing(result.question || t("summary"), result.answer_failed ? t("answer_failed") : result.answer.text, md),
    ...filled(result.sections).map((name) => listing(t(name), listText(result[name]), md)),
  ].filter(Boolean).join("\n\n");
}

// One menu for every copy button. The browser closes it on Escape or a click elsewhere.
const copyMenu = h("div", { class: "copy-menu", popover: "auto", role: "group" });
document.body.append(copyMenu);
addEventListener("scroll", () => copyMenu.matches(":popover-open") && copyMenu.hidePopover(), { passive: true });

function copyButton(text, name = t("copy")) {
  let timer;
  const button = h("button", { class: "copy", type: "button", "aria-haspopup": "true", onclick: () => {
    const say = (message) => {
      button.firstChild.data = announce.textContent = message;
      clearTimeout(timer);
      timer = setTimeout(() => { button.firstChild.data = name; }, 2000);
    };
    const choice = (label, md) => h("button", { type: "button", onclick: () => {
      copyMenu.hidePopover();
      Promise.resolve().then(() => navigator.clipboard.writeText(text(md))).then(() => say(t("copied")), () => say(t("copy_failed")));
    } }, label);
    copyMenu.replaceChildren(choice(t("copy_markdown"), true), choice(t("copy_text"), false));
    copyMenu.showPopover();
    const at = button.getBoundingClientRect();
    const below = at.bottom + 6 + copyMenu.offsetHeight <= innerHeight;
    copyMenu.style.top = `${below ? at.bottom + 6 : at.top - 6 - copyMenu.offsetHeight}px`;
    copyMenu.style.left = `${Math.max(8, at.right - copyMenu.offsetWidth)}px`;
    copyMenu.firstChild.focus({ preventScroll: true });
  } }, name, h("span", { class: "caret", "aria-hidden": "true" }));
  return button;
}

function references(ids = []) {
  const cited = [...new Set(ids)].map(evidence).filter(Boolean);
  // The panel shows a photo together with its text, so one reference is enough.
  const items = cited.filter((e) => e.kind !== "ocr" || !e.photo || !cited.some((other) => other.kind === "photo" && other.photo === e.photo));
  if (!items.length) return null;
  const buttons = items.map((item) => h("button", {
    class: `ref ${item.kind}`, type: "button", "data-evidence": item.id, "aria-pressed": String(chosen === item.id),
    onclick: (e) => show(item.id, e.currentTarget),
  }, [kindName(item), when(item)].filter(Boolean).join(" ")));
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
  const cited = new Set(session.results.flatMap((r) => [r.answer, ...(r.identifications ?? []), ...(r.explanations ?? []), ...r.observations, ...r.interpretations, ...r.conflicts].flatMap((c) => c.evidence)));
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
  const photos = post.evidence.filter((e) => e.kind === "photo");
  if (photos.length) {
    node.append(h("div", { class: "photos", role: "group", "aria-label": t("photos") }, photos.map((e) => h("button", {
      type: "button", "data-evidence": e.id, "aria-pressed": String(chosen === e.id), "aria-label": `${t("photo")} ${e.photo}`, onclick: () => show(e.id),
    }, h("img", { src: `/media/${e.id}?${post.id}`, alt: "", loading: "lazy" }), h("span", { "aria-hidden": "true" }, String(e.photo))))));
  }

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
      h("time", {}, e.photo ? `${t("photo")} ${e.photo}` : when(e) || t(e.kind)), h("span", {}, e.text ?? t(e.kind)))))));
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
  // A photo and the text read from it are always shown together.
  const same = (kind) => session.post.evidence.find((e) => e.kind === kind && e.photo === item.photo);
  const picture = item.photo ? same("photo") : item.kind === "frame" && item;
  const words = item.photo ? same("ocr") : item.text && item;
  const title = item.photo ? `${t("photo")} ${item.photo}` : [kindName(item), when(item)].filter(Boolean).join(" · ");
  const src = picture && `/media/${picture.id}?${session.post.id}`;
  return h("div", { class: `source-text ${(words || item).kind}` },
    h("strong", { class: "small" }, title, !item.photo && item.unclear && ` (${t("unclear")})`),
    picture && h("a", { href: src, target: "_blank", title: t("open_full") }, h("img", { class: "still", src, alt: `${title}. ${t("open_full")}` })),
    words && h("div", { class: "head" }, h("span", { class: "small muted" }, item.photo && kindName(words), item.photo && words.unclear && ` (${t("unclear")})`), copyButton((md) => (md ? words.text.split("\n").map((line) => `> ${line}`).join("  \n") : words.text))),
    words && h("blockquote", { tabindex: "0" }, words.text),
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
  announce.textContent = [kindName(item), when(item), item.text].filter(Boolean).join(" ");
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
  changeGemini("");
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
