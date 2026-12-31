"use strict";
// ---------------------------------------------------------------- Picture in Picture
// iOS stops a-Shell when it is not in front unless it plays something. Two tasks go on behind another app:
// pairing (Settings) and Install to LiveContainer of an added IPA (LiveContainer downloads it from BariStore). JIT
// needs none: its task ends once the app runs (owner, 1.2.4-alpha.2), and serving the app's requests after it keeps
// a-Shell running with silent audio (awake.py). Their tap starts a Picture in Picture of this canvas:
// it keeps a-Shell running and shows how the task goes, the pairing code above all (a-Shell cannot post
// notifications). a-Shell's web view plays video only full screen on an iPhone (no allowsInlineMediaPlayback):
// so Picture in Picture is asked for on the paused video first, then it plays (inside the Picture in Picture);
// both only inside the tap, never a play() outside one (docs/pairing.md).
const pipCv = $("#pipcv"), pipCtx = pipCv.getContext("2d"), pipVid = $("#pipvid");
let pipWanted = "", pipSince = 0, pipDoneAt = 0, pipTick = 0;
pipVid.srcObject = pipCv.captureStream(8);        // attached at load, not played
const pipLogo = new Image();
pipLogo.src = "logo.png";
const PIP_FONT = '-apple-system, "SF Pro Display", system-ui, sans-serif';
const PIP_GOOD = "#7CE3A1", PIP_BAD = "#FF9A8F";
/** What the Picture in Picture shows: lines [text, px, colour, weight] and a progress (null, -1: going on). */
function pipFace() {
  const task = S?.task, step = task?.step || "";
  const L = (text, px, colour = "#fff", weight = 700) => [text, px, colour, weight];
  if (pipWanted === "pair") {
    if (task?.done && task.error) return [[L(t("Not paired"), 56, PIP_BAD), L(t("See BariStore for why."), 26, "rgba(255,255,255,.8)", 500)], null];
    if (step.startsWith("Paired with") || (task?.done && !task.error)) return [[L("✓ " + t("Paired"), 76, PIP_GOOD)], null];
    if (S?.pairing_code) {
      const c = S.pairing_code;
      return [[L(t("Pairing code"), 28, "rgba(255,255,255,.75)", 600), L(c.slice(0, 3) + " " + c.slice(3), 112)], null];
    }
    if (step.startsWith("Wrong code")) return [[L(t("Wrong code"), 60, PIP_BAD), L(t("Tap Pair with BariStore again."), 26, "#fff", 500)], null];
    return [[L(t("Settings › Privacy & Security"), 28, "#fff", 600), L("› " + t("Developer Mode"), 28, "#fff", 600),
      L(t("Tap Pair with BariStore"), 34)], null];
  }
  if (!task) return [[L("BariStore", 44)], null];
  if (task.done) return [[L(tr(task.title), 36), L(tr(task.error || step) || t("Done."), 26, task.error ? PIP_BAD : PIP_GOOD, 600)], null];
  return [[L(tr(task.title), 36), L(tr(step) || t("Working…"), 26, "rgba(255,255,255,.85)", 500)], task.progress ?? -1];
}
/** Splits `text` into lines no wider than `width` in the context's font (at most `max` lines); a word wider than a
 *  line (Chinese and Japanese have no spaces) is split between its characters. */
function pipWrap(text, width, max) {
  const out = [];
  let line = "";
  const add = (piece, gap) => {
    const next = line ? line + gap + piece : piece;
    if (pipCtx.measureText(next).width <= width || !line) line = next;
    else { out.push(line); line = piece; }
  };
  for (const word of String(text).split(/\s+/)) {
    if (pipCtx.measureText(word).width <= width) add(word, " ");
    else [...word].forEach((ch, i) => add(ch, i ? "" : " "));
  }
  if (line) out.push(line);
  if (out.length > max) { out.length = max; out[max - 1] += " …"; }
  return out;
}
/** BariStore's look: its blue, its logo and name at the top left, the system font. */
function pipDraw() {
  const [lines, pct] = pipFace(), c = pipCtx, W = pipCv.width, H = pipCv.height;
  const bg = c.createLinearGradient(0, 0, 0, H);
  bg.addColorStop(0, "#1A3D96"); bg.addColorStop(1, "#0A1B4D");
  c.fillStyle = bg; c.fillRect(0, 0, W, H);
  const glow = c.createRadialGradient(W * .2, 0, 0, W * .2, 0, W * .9);
  glow.addColorStop(0, "rgba(255,255,255,.16)"); glow.addColorStop(1, "rgba(255,255,255,0)");
  c.fillStyle = glow; c.fillRect(0, 0, W, H);
  if (pipLogo.complete && pipLogo.naturalWidth) c.drawImage(pipLogo, 24, 20, 44, 44);
  c.fillStyle = "#fff"; c.textAlign = "left"; c.textBaseline = "middle";
  c.font = `700 28px ${PIP_FONT}`; c.fillText("BariStore", 78, 43);
  c.textAlign = "center";
  const rows = [];
  for (const [text, px, colour, weight] of lines) {
    // A text longer in another language gets smaller (to 60%) before it is cut.
    const max = px > 60 ? 1 : 2;
    let size = px;
    for (;;) {
      c.font = `${weight} ${size}px ${PIP_FONT}`;
      if (pipWrap(text, W - 64, Infinity).length <= max || size <= px * .6) break;
      size -= 2;
    }
    for (const r of pipWrap(text, W - 64, max)) rows.push([r, size, colour, c.font]);
  }
  const top = 76, bottom = pct != null ? 56 : 20;
  let y = top + (H - top - bottom - rows.reduce((h, [, px]) => h + px * 1.25, 0)) / 2;
  for (const [r, px, colour, font] of rows) {
    // The code reads left to right in Arabic too ("123 456").
    c.direction = /^[\d ]+$/.test(r) ? "ltr" : "inherit";
    c.font = font; c.fillStyle = colour; c.fillText(r, W / 2, y + px * .62); y += px * 1.25;
  }
  c.direction = "inherit";
  if (pct != null) {
    const x0 = 64, w = W - 128, yb = H - 44;
    c.fillStyle = "rgba(255,255,255,.22)"; c.fillRect(x0, yb, w, 8);
    c.fillStyle = "#fff";
    if (pct >= 0) c.fillRect(x0, yb, w * Math.min(pct, 100) / 100, 8);
    else c.fillRect(x0 + ((Date.now() / 4) % (w - 110)), yb, 110, 8);
  }
  c.fillStyle = (Date.now() / 500 | 0) % 2 ? "#0A1B4D" : "#0A1B4E"; c.fillRect(W - 1, H - 1, 1, 1);   // a new frame each time
}
// Drawn four times a second while it is wanted; once a second otherwise, so it is ready when a tap asks for it.
setInterval(() => { if (pipWanted || ++pipTick % 4 === 0) pipDraw(); }, 250);
function toPip() {
  try {
    if (pipVid.webkitSupportsPresentationMode && pipVid.webkitSupportsPresentationMode("picture-in-picture")) pipVid.webkitSetPresentationMode("picture-in-picture");
    else if (pipVid.requestPictureInPicture) pipVid.requestPictureInPicture().catch(() => {});
  } catch (e) {}
}
/** Called straight from a tap: kind "pair" or "lc". */
function startPip(kind) {
  pipWanted = kind; pipSince = Date.now(); pipDoneAt = 0; pipSeen = false;
  pipDraw(); toPip(); pipVid.play().catch(() => {});
}
function stopPip() {
  if (!pipWanted) return;
  pipWanted = "";
  pipVid.pause();
  try {
    if (inPip()) {
      if (pipVid.webkitPresentationMode === "picture-in-picture") pipVid.webkitSetPresentationMode("inline");
      else document.exitPictureInPicture().catch(() => {});
    }
  } catch (e) {}
}
let pipShown = false, pipSeen = false;     // pipSeen: it was shown since this task's start
function inPip() {
  return pipShown || pipVid.webkitPresentationMode === "picture-in-picture" || document.pictureInPictureElement === pipVid;
}
pipVid.addEventListener("enterpictureinpicture", () => { pipShown = pipSeen = true; renderOverlay(); });
pipVid.addEventListener("leavepictureinpicture", () => { pipShown = false; renderOverlay(); });
// An iPhone opens its full-screen player when a video plays outside Picture in Picture: back into it while it is
// wanted, out of it otherwise.
pipVid.addEventListener("webkitpresentationmodechanged", () => {
  const mode = pipVid.webkitPresentationMode;
  pipShown = mode === "picture-in-picture";
  if (pipShown) pipSeen = true;
  if (mode === "fullscreen") {
    if (pipWanted) toPip(); else pipVid.webkitSetPresentationMode("inline");
  }
  renderOverlay();       // its "Show Picture in Picture" button comes and goes
});
setInterval(() => {
  if (!pipKind()) return;
  if (pipVid.webkitPresentationMode !== undefined) pipShown = pipVid.webkitPresentationMode === "picture-in-picture";
  renderOverlay();
}, 1000);
// WebKit pauses the video once a-Shell leaves the front (owner, 1.2.4-alpha.1: the Picture in Picture stayed, paused):
// a muted video may play again without a tap, and while it plays a-Shell keeps running.
function keepPlaying() { if (pipWanted && inPip() && pipVid.paused) pipVid.play().catch(() => {}); }
pipVid.addEventListener("pause", () => setTimeout(keepPlaying, 50));
document.addEventListener("visibilitychange", () => { if (document.hidden) { keepPlaying(); setTimeout(keepPlaying, 500); } });
setInterval(keepPlaying, 1000);
/** The kind of Picture in Picture the running task wants (a page opened again knows it from the task's request). */
function pipKind() {
  const task = S?.task;
  return task && !task.done ? pipWanted || PIP_ACTIONS[task.action] || "" : "";
}
/** After each answer: the Picture in Picture ends a few seconds after its task (once its end was seen). */
function pipFollow() {
  if (!pipWanted || Date.now() - pipSince < 3000) return;
  const task = S?.task;
  if (task && !task.done) { pipDoneAt = 0; return; }
  if (!pipDoneAt) pipDoneAt = Date.now();
  else if (Date.now() - pipDoneAt > (task ? 4000 : 0)) stopPip();
}
/** A task that goes on behind another app, from a tap: its Picture in Picture starts first (only a tap may). */
async function actWithPip(kind, action, extra) {
  startPip(kind);
  const r = await act(action, extra);
  if (!r.ok) { stopPip(); toast(r.message, true); }
  return r;
}
const PIP_ACTIONS = { pair: "pair", lc_install_local: "lc" };
function startPairing() { actWithPip("pair", "pair"); }

// ---------------------------------------------------------------- what floats over the page
/** The alert open (`ask`, `inform`), the long-press menu, the screenshots shown full screen, an IPA being added;
 *  BariStore's question and its task come first. One at a time, the most pressing. */
let alertBox = null, menu = null, viewer = null, adding = null;
/** An alert: `title`, `message` (BariStore's words, translated), `ok` and what it runs; `danger` for one that
 *  deletes or forgets; `html` for a body of the page's own, `check` to read it first (false: the alert stays);
 *  `other`: a second way on ({label, run}). */
function ask(a) { alertBox = a; renderOverlay(); }
/** An alert with one button (it only tells). */
function inform(a) { alertBox = { ok: "OK", ...a, only: true }; renderOverlay(); }
function closeAlert() {
  alertBox = null;
  renderOverlay();
  // Wait for the closing button's action before opening any queued link.
  setTimeout(checkLink, 0);
}
/** Cancel: the alert's own `cancel` too (a link's question lets its link go). */
function cancelAlert() {
  const a = alertBox;
  closeAlert();
  a?.cancel?.();
}
function confirmed(other) {
  const a = alertBox;
  if (!a || !other && a.check && !a.check()) return;
  closeAlert();
  (other ? a.other.run : a.run)?.();
}
/** An alert whose rows are its choices (`picks`: what each runs); only Cancel below them. */
function picked(i) {
  const a = alertBox;
  closeAlert();
  a?.picks[i]?.();
}
function alertHtml(a) {
  const col = a.other || !a.only && !a.picks && [tr(a.ok), t("Cancel")].some((s) => s.length > 13);
  const cancel = a.only || a.noCancel ? "" : `<button onclick="cancelAlert()">${t("Cancel")}</button>`;
  const html = typeof a.html === "function" ? a.html() : a.html || "";
  return `<div class="alert${html ? " wide" : ""}${a.pill ? " pillbox" : ""}"><div class="tx"><h3 dir="auto">${esc(tr(a.title))}</h3>${a.message ? `<p>${esc(tr(a.message))}</p>` : ""}${html}</div>
    <div class="acts${col ? " col" : ""}${a.pill ? " pill-acts" : ""}">${col ? "" : cancel}
      ${a.picks ? "" : `<button class="main ${a.danger ? "bad" : ""}" onclick="confirmed()">${esc(tr(a.ok))}</button>`}
      ${a.other ? `<button onclick="confirmed(true)">${esc(tr(a.other.label))}</button>` : ""}${col ? cancel : ""}</div></div>`;
}
/** The question whose other ways to get the code are shown in place of the code's boxes (a new question opens on its boxes). */
let waysOf = null;
function showWays(id) {
  document.activeElement?.blur();        // a redraw leaves a field with the keyboard alone
  waysOf = id;
  renderOverlay();
}
function hideWays() {
  waysOf = null;
  renderOverlay();
  setTimeout(() => $("#answer")?.focus(), 60);
}
/** BariStore's question: a code (two-factor), a password, a line of text, or a choice. */
function questionHtml(q) {
  const code = q.kind === "code", ways = code && waysOf === q.id && !!q.options?.length;
  const way = (o) => { const [v, l] = o.split("\t"); return `<button data-v="${esc(v)}" onclick="answer(${q.id}, this.dataset.v)">${esc(tr(l || v))}</button>`; };
  const buttons = q.kind === "choice"
    ? q.options.map((o) => `<button class="${o === "Cancel" || o === "Try again" ? "" : "main"}" data-v="${esc(o)}" onclick="answer(${q.id}, this.dataset.v)">${esc(tr(o))}</button>`).join("")
    : ways ? `${q.options.map(way).join("")}<button class="main" onclick="hideWays()">${t("Back")}</button>`
    : `<button class="main" onclick="answer(${q.id}, $('#answer').value)">${t("Continue")}</button>
       ${code && q.options?.length ? `<button onclick="showWays(${q.id})">${t("Didn't get a verification code?")}</button>` : ""}
       <button onclick="answer(${q.id}, null)">${t("Cancel")}</button>`;
  return `<div class="alert wide"><div class="tx"><h3 dir="auto">${esc(tr(q.title))}</h3><p>${esc(tr(q.message))}</p>
    ${q.kind === "choice" || ways ? "" : code ? otpHtml(q) : q.kind === "password"
      ? `<input class="field" id="answer" type="password" autocomplete="current-password" maxlength="200" aria-label="${t("Password")}">`
      : `<input class="field" id="answer" maxlength="200">`}
</div>
    <div class="acts col">${buttons}</div></div>`;
}
function answer(id, value) { act("answer", { id, value }); }
/** The code's six boxes, drawn from what was typed (a redraw keeps the field and what is in it). */
function otpHtml(q) {
  const f = $("#answer"), typed = f?.value || "", on = f && document.activeElement === f;
  const boxes = [...Array(6)].map((_, i) => `<span class="${on && i === Math.min(typed.length, 5) ? "on" : ""}">${esc(typed[i] || "")}</span>`);
  return `<label class="otp"><input id="answer" inputmode="numeric" pattern="[0-9]*" autocomplete="one-time-code" maxlength="6"
    aria-label="${esc(tr(q.title))}" data-q="${q.id}" oninput="otpTyped(this)" onfocus="otpTyped(this, true)" onblur="otpTyped(this, true)">${boxes.join("")}</label>`;
}
function otpTyped(f, moved) {
  const v = f.value.replace(/\D/g, "").slice(0, 6);
  if (v !== f.value) f.value = v;
  f.parentNode.querySelectorAll("span").forEach((b, i) => {
    b.textContent = v[i] || "";
    b.classList.toggle("on", document.activeElement === f && i === Math.min(v.length, 5));
  });
  if (!moved && v.length === 6) answer(+f.dataset.q, v);
}
/** The app a task is about, for its square: from what the page asked for (its request names it). */
function taskApp(task) {
  const id = task.app || "";
  if (!id) return taskIpa && task.action === taskIpa.action ? taskIpa : null;
  return (S.installed || []).find((i) => i.bundle_id === id) || C.apps.find((a) => a.key === id || a.bundle_id === id) || null;
}
/** An added IPA the page installs: its name and icon for the task's square (BariStore's request names no app). */
let taskIpa = null;
/** The task's ring: its progress when BariStore counts it, else turning. */
function taskRing(task, px, inner) {
  const r = px / 2 - 3, c = 2 * Math.PI * r, pct = task.progress;
  const known = pct != null && !task.done;
  return `<div class="ring" style="width:${px}px;height:${px}px"><svg class="${known ? "" : "run"}" viewBox="0 0 ${px} ${px}" width="${px}" height="${px}">
    <circle class="trk" cx="${px / 2}" cy="${px / 2}" r="${r}" stroke-width="3.5"/>
    <circle class="vl" cx="${px / 2}" cy="${px / 2}" r="${r}" stroke-width="3.5" stroke="var(--acc)" stroke-dasharray="${c.toFixed(1)}"
      stroke-dashoffset="${(c * (known ? 1 - pct / 100 : .72)).toFixed(1)}"/></svg>${inner}</div>`;
}
function elapsedTime(start) {
  const seconds = Math.max(0, Math.floor((Date.now() - start) / 1000));
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}
/** The task, in a square in the middle: the app's icon in a ring that turns (or fills), or the ring alone for a
 *  task about no app (owner, 1.4.0-alpha.1: a picture for signing in said nothing), and what BariStore does now
 *  (its percent is in it: it showed twice). Done: a tick or a cross, its title as it ended, what it said, what comes
 *  next. */
function hudHtml(task) {
  const app = taskApp(task);
  const measured = task.progress != null && !/%$/.test(task.step || "");
  const percent = measured ? new Intl.NumberFormat(locale(), { style: "percent" }).format(task.progress / 100) : "";
  const offerPip = pipKind() && !inPip() && (!pipWanted || pipSeen || Date.now() - pipSince > 4000);
  if (task.done) {
    const share = task.next?.share;
    const kept = !task.error && task.signed_ipa;
    return `<div class="hud wide"><div class="state" style="background:var(--${task.error ? "bad" : "good"})">${ic(task.error ? "x" : "check")}</div>
      <b dir="auto">${esc(tr(task.title))}</b>
      ${task.error || task.step ? `<div class="msg${task.error ? " bad" : ""}">${esc(tr(task.error || task.step))}</div>` : ""}
      ${!task.error && share?.password ? `<div class="secret">${esc(share.password)}</div>` : ""}
      ${kept ? `<div class="msg">${esc(task.signed_ipa.name)}</div>` : ""}
      <div class="acts">${task.error && task.retry ? `<button class="btn" onclick="retry()">${t("Try again")}</button>` : ""}
        ${task.next ? `<button class="btn${task.error && task.retry ? " sec" : ""}" onclick="nextStep()">${esc(tr(task.next.label))}</button>` : ""}
        ${kept ? `<button class="btn sec" onclick="exportSignedIPA('${esc(task.signed_ipa.bundle_id)}')">${t("Export signed IPA")}</button>
        <button class="btn sec" onclick="installSignedAgain('${esc(task.signed_ipa.bundle_id)}', ${JSON.stringify(task.signed_ipa.app_name)})">${t("Install signed IPA again")}</button>` : ""}
        <button class="btn ${task.error && task.retry || task.next ? "sec" : ""}" onclick="act('dismiss')">${task.error ? t("Close") : t("Done")}</button></div></div>`;
  }
  return `<div class="hud">${app ? taskRing(task, 96, iconHtml(app, "i64")) : taskRing(task, 56, "")}<b dir="auto">${esc(tr(task.title))}</b>
    <div role="status" class="msg${task.wait ? " pulse" : ""}">${esc(tr(task.step || "Working…"))}</div>
    ${task.started_ms && !task.wait ? `<div class="elapsed">${percent ? `<bdi>${percent}</bdi> · ` : ""}<span dir="ltr" role="timer" aria-live="off">${elapsedTime(task.started_ms)}</span></div>` : ""}
    ${task.note ? `<div class="msg">${esc(tr(task.note))}</div>` : ""}
    ${task.wait ? `<div class="acts"><button class="btn" onclick="act('wait_check')">${t("Check")}</button></div>` : ""}
    ${offerPip ? `<div class="acts"><button class="btn sec" onclick="startPip(pipKind())">${t("Show Picture in Picture")}</button>
      <div class="muted small">${t("It keeps BariStore running while you are in another app.")}</div></div>` : ""}
    <div class="acts"><button class="btn sec" onclick="cancelTask()"${task.cancelling ? " disabled" : ""}>${task.cancelling ? t("Cancelling…") : t("Cancel")}</button></div></div>`;
}
/** Pairing over everything: Settings drawn, the code once the device asks, how it goes. */
function pairingHtml(task) {
  const code = S.pairing_code, step = task.step || "";
  const offerPip = pipKind() && !inPip() && (!pipWanted || pipSeen || Date.now() - pipSince > 4000);
  if (task.done) return hudHtml(task);
  return `<div class="pairing"><h3>${t("Pair this device")}</h3>
    <p class="muted" style="margin:6px 0 0">${t("At the bottom of that page, tap <b>Pair with BariStore</b> and enter your passcode.")}</p>
    ${settingsDrawing()}
    <div class="codebox"><div class="eyebrow">${t("Pairing code")}</div>
      <div class="code">${code ? esc(code.slice(0, 3)) + " " + esc(code.slice(3)) : "— — —"}</div></div>
    <div class="wait" style="margin-top:12px"><span class="dot"></span><span>${esc(tr(step || "Working…"))}</span></div>
    <p class="muted small" style="margin:12px 0 0">${t("Developer Mode off? Turn it on first: the device restarts. Then type <b>baristore</b> in {0} and tap Start pairing again.", APP)}</p>
    <div class="btns" style="padding:16px 0 0">${offerPip ? `<button class="btn" onclick="startPip(pipKind())">${t("Show Picture in Picture")}</button>` : ""}
      <button class="btn sec" onclick="cancelTask()">${t("Cancel")}</button></div></div>`;
}
/** Settings › Privacy & Security › Developer Mode, as the device shows it, and where to tap. */
function settingsDrawing() {
  return `<div class="illu"><div class="scr">
      <div class="top2">${ic("left")}<span>${t("Back")}</span><b>${t("Developer Mode")}</b></div>
      <div class="grp"><div class="r">${t("Developer Mode")}<span class="msw"></span></div></div>
      <div class="grp"><div class="r"><span class="hl">${t("Pair with BariStore")}</span><span class="tap"></span></div></div>
      <div class="cap">${t("Enter the code BariStore shows.")}</div></div>
    </div>`;
}
/** An IPA on its way into BariStore: picked (Files copies it out first), then sent. */
function addingHtml(a) {
  if (a.kind === "picking") {
    return `<div class="hud"><div class="ring" style="width:96px;height:96px"><span class="glyph">${ic("ipa")}</span></div>
      <b>${t("Add IPA")}</b><div class="msg">${t("Choose one or more .ipa files.")}</div>
      <div class="muted small" style="margin-top:6px">${t("A big app takes a moment to open: iOS copies it out of Files for BariStore first.")}</div>
      <div class="acts"><button class="btn sec" onclick="adding=null;renderOverlay()">${t("Cancel")}</button></div></div>`;
  }
  const mb = (n) => (n / 1e6).toFixed(n < 1e7 ? 1 : 0);
  const pct = a.size ? Math.min(100, Math.floor(a.sent * 100 / a.size)) : 0;
  const secs = (Date.now() - a.started) / 1000;
  const left = a.sent && secs > 2 ? Math.ceil((a.size - a.sent) / (a.sent / secs)) : 0;
  const eta = left > 3 ? " · " + (left < 90 ? t("about {0} s left", left) : t("about {0} min left", Math.round(left / 60))) : "";
  const title = a.batchTotal > 1 ? esc(t("Adding IPA ({0}/{1})", a.batchIndex, a.batchTotal)) : t("Adding IPA");
  return `<div class="hud wide">${taskRing({ progress: a.reading ? null : pct }, 96, `<span class="glyph">${ic("ipa")}</span>`)}
    <b>${title}</b><div class="msg ell" style="max-width:100%">${esc(a.name)}</div>
    <div class="pct">${a.reading ? t("Received. Reading the app…") : a.sent ? t("{0} of {1} MB", mb(a.sent), mb(a.size)) + eta : t("Sending {0} MB to BariStore…", mb(a.size))}</div>
    <div class="acts"><button class="btn sec" onclick="cancelUpload()">${t("Cancel")}</button></div></div>`;
}
/** Screenshots full screen: swiped through, closed with ✕. */
function viewerHtml(v) {
  return `<div class="viewer"><button class="x" onclick="closeViewer()" aria-label="${t("Close")}">${ic("x")}</button>
    <div class="strip" id="strip">${v.shots.map((u) => `<div class="loading">${pic(u, false)}</div>`).join("")}</div></div>`;
}
/** The screenshots over the app's page; they close with ✕ alone (owner, S10). */
function openViewer(i) {
  const p = cur(), a = C.apps.find((x) => x.key === p.key);
  if (!a) return;
  viewer = { shots: appShots(a) };
  renderOverlay();
  const strip = $("#strip");
  if (strip) strip.scrollLeft = strip.clientWidth * i * (document.documentElement.dir === "rtl" ? -1 : 1);
}
function closeViewer() {
  viewer = null;
  renderOverlay();
}
/** What shows over the page, and how it goes: in with a pop, out with a fade (`.out`), at once from one to another. */
function overlayParts() {
  const q = S?.question, task = S?.task;
  if (q) return { key: "q" + q.id, cls: "ov", html: questionHtml(q) };
  if (task && !task.done && (task.action === "pair" || S.pairing_waiting)) return { key: "pair", cls: "ov", html: pairingHtml(task) };
  // The signing page (1.6.32) is itself the task's face: its square stands down while it is
  // open, so the finished square's buttons and the page's own sheet never both appear.
  // Questions above still show. Tasks started elsewhere (My Apps re-sign/refresh) keep the square.
  if (task && cur().kind === "signing") return alertBox ? { key: "a:" + alertBox.title, cls: "ov", html: alertHtml(alertBox) } : null;
  // 1.6.34: a done task of the signing page is consumed there (leaveSigning dismisses
  // it on the way back), so its square must not pop over the install page again.
  if (task?.done && task.from_signing) return alertBox ? { key: "a:" + alertBox.title, cls: "ov", html: alertHtml(alertBox) } : null;
  if (task) return { key: "t" + (task.done ? "done" : ""), cls: "ov", html: hudHtml(task) };
  if (adding) return { key: "add:" + adding.kind, cls: "ov", html: addingHtml(adding) };
  if (alertBox) return { key: "a:" + alertBox.title, cls: "ov", html: alertHtml(alertBox) };
  if (menu) return { key: "m:" + menu.id, cls: "ctx", html: menuHtml(menu) };
  if (viewer) return { key: "v", cls: "", html: viewerHtml(viewer) };
  return null;
}
let previousFocus = null;
document.addEventListener("keydown", (event) => {
  const box = exitOpen ? $("#exit") : document.querySelector("#ovl > :not(.out)");
  if (!box || event.key !== "Tab") return;
  const items = [...box.querySelectorAll("button, input, select, textarea, [tabindex]")].filter(
    (el) => !el.disabled && !el.closest("[inert]") && el.tabIndex >= 0 && el.getClientRects().length);
  const n = items.indexOf(document.activeElement);
  if (n < 0 || (event.shiftKey ? n === 0 : n === items.length - 1)) {
    event.preventDefault();
    (items[event.shiftKey ? items.length - 1 : 0] || box).focus();
  }
});
function renderOverlay() {
  // The exit screen is over all of it (a task's square too: it says the task would be cancelled).
  const box = $("#ovl"), p = exitOpen || closed ? null : overlayParts();
  let el = box.firstElementChild;
  document.body.classList.toggle("locked", !!p && p.cls !== "ctx");
  const app = document.getElementById("app");
  if (p && !app.inert) previousFocus = document.activeElement;
  app.inert = !!p || exitOpen || closed;
  if (!p) {
    if (el && !el.inert && !exitOpen && !closed) setTimeout(checkLink, 0);
    if (el) el.inert = true;
    if (previousFocus?.isConnected && !exitOpen && !closed) previousFocus.focus({ preventScroll: true });
    previousFocus = null;
    if (el && !el.classList.contains("out")) {
      el.classList.add("out");
      setTimeout(() => { if (el.classList.contains("out")) el.remove(); }, 200);
    }
    return;
  }
  if (el && (el.classList.contains("out") || el.dataset.key !== p.key)) { el.remove(); el = null; }
  // Never drawn again under typing hands (a poll while the code is typed).
  const typing = el && el.contains(document.activeElement) && ["INPUT", "TEXTAREA"].includes(document.activeElement.tagName);
  if (typing) return;
  const fresh = !el;
  if (fresh) { el = document.createElement("div"); el.dataset.key = p.key; box.appendChild(el); }
  el.className = p.cls;
  if (drawn.get(el) !== p.html) morph(el, p.html);
  if (fresh) {
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-label", el.querySelector("h3,b")?.textContent || "BariStore");
    el.tabIndex = -1;
    const safe = el.querySelector('button[onclick="cancelAlert()"]');
    (safe || el).focus({ preventScroll: true });
  }
  if (fresh && p.key.startsWith("q")) setTimeout(() => $("#answer")?.focus(), 60);
  if (fresh && p.key.startsWith("a:") && $("#projlink")) setTimeout(() => $("#projlink")?.focus(), 60);
  if (fresh && p.cls === "ov") el.addEventListener("click", (e) => { if (e.target === el && alertBox && !alertBox.only && p.key.startsWith("a:")) cancelAlert(); });
  if (fresh && p.cls === "ctx") el.addEventListener("click", (e) => { if (e.target === el) closeMenu(); });
}
/** The done square's follow-up: share a file (the square stays: it shows the password), or the next action. */
function nextStep() {
  const n = S?.task?.next;
  if (!n) return;
  if (n.share) { shareFile(n.share); return; }
  act("dismiss").then(() => act(n.action, n));
}
/** Cancel, on every task's square (owner, item 17): BariStore stops it at its next step; what iOS already does
 *  (an install it began) ends first, and the square says how it ended. */
async function cancelTask() {
  stopPip();
  await act("cancel");
}
/** Share the signed IPA kept for an app (1.6.37): the Python side presents
 *  the system share sheet for the kept package (too big for the page to
 *  carry), so the user picks where it goes. Success needs no toast — the
 *  sheet itself is the feedback; cancelling it changes nothing. Shared by
 *  the signing page's foot, the finished square and My Apps alike. */
async function exportSignedIPA(id) {
  const r = await act("share_signed_ipa", { bundle_id: id }, false);
  if (!r.ok) toast(r.message, true);
}
// ---------------------------------------------------------------- the signing page (1.6.32)
/** The LCSign-style full page behind "Sign and install": Close at the top left, the state in
 *  the middle (Signing / Finished / Failed), this task's log scrolling in the middle, and at
 *  the bottom the kept signed IPA's file name with Share (export it) and Install (install
 *  that same package again). It is an ordinary page over the install page, so Close (goBack)
 *  returns to the install page with every choice still on it. While the task runs, Close is
 *  disabled and Cancel is here instead, so nothing is interrupted by accident. The page asks
 *  for its log itself (`/api/tasklog?since=…`); the task's own square (hudHtml) is stood
 *  down while this page is open, so the finished square and this page's "install it now?"
 *  sheet never show twice. */
let signLog = { since: 0, lines: [], asked: 0 };
function signingName(p) {
  return p.app_name || p.name || "";
}
function signingApp(p) {
  return { name: signingName(p), icon_url: p.icon_url || "", icon: p.icon || "" };
}
function signState(task) {
  if (!task) return "signing";
  if (task.done) return task.error ? "failed" : (task.action === "install_signed_again" ? "installed" : "signed");
  // 1.6.38: "installing" is only this page's own install task (the kept package, by its
  // action). from_signing is also true for the pure signing stage (sign_only), so keying on
  // it titled a signing task "Installing" while the status row said "Signing".
  return task.action === "install_signed_again" ? "installing" : "signing";
}
function signTitle(task) {
  const s = signState(task);
  return s === "installed" ? t("Finished") : s === "failed" ? t("Failed")
    : s === "signed" ? t("Signing finished") : s === "installing" ? t("Installing") : t("Signing");
}
function signBottom(task) {
  const kept = task && !task.error && task.signed_ipa;
  // 1.6.38: as in signState, only this page's install task disables the foot.
  const installing = task && !task.done && task.action === "install_signed_again";
  const bid = kept ? esc(task.signed_ipa.bundle_id) : "";
  const appName = kept ? esc(task.signed_ipa.app_name) : "";
  // 1.6.35: "Installed" only once this page's own install task finished. A finished
  // signing stage (from_signing, signed but not installed) must keep a tappable
  // "Install" — the old check compared the label with its own translation, which
  // also matched a signing stage, leaving the button greyed and mislabeled.
  const installed = !!task?.done && !task.error && !!task.from_signing && task.action === "install_signed_again";
  const instLabel = installed ? t("Installed") : t("Install");
  // 1.6.41 (真机反馈 "取消按钮换一个位置，这里不协调"): while the task runs there is no
  // separate Cancel row under the log any more — the foot's right side carries Cancel
  // instead of Share/Install. 1.6.45: with no kept package yet the left slot stays
  // blank (no "—" placeholder); the span keeps the slot and foot height stable.
  // Cancelling behaves exactly as the old row did.
  if (!task?.done) return `<div class="signfoot"><span class="signfile ell" dir="ltr">${kept ? esc(task.signed_ipa.name) : ""}</span>
    <button class="btn sec bad" onclick="cancelTask()"${task?.cancelling ? " disabled" : ""}><span>${task?.cancelling ? t("Cancelling…") : t("Cancel")}</span></button></div>`;
  return `<div class="signfoot"><span class="signfile ell" dir="ltr">${kept ? esc(task.signed_ipa.name) : ""}</span>
    <button class="btn sec" ${kept && !installing ? "" : "disabled"} onclick="exportSignedIPA('${bid}')">${ic("share")}<span>${t("Share")}</span></button>
    <button class="btn" ${kept && !installing && !installed ? "" : "disabled"} onclick="installSignedAgainHere('${bid}', '${appName}')">${ic("dl")}<span>${instLabel}</span></button></div>`;
}
/** Install the kept package again from the signing page: no dismiss first (that is the old
 *  square's way), the install runs as a new task and this page follows it in place. */
function installSignedAgainHere(id, name) {
  if (!id) return;
  // 1.6.37: the ask is spent for this package. Clearing signAsked here (the
  // old code) let the install task — a new task with a new key and the same
  // kept package — pop the "install it now?" sheet again when it finished.
  signAskedFor = id + "|" + (name || "");
  actShown("install_signed_again", { bundle_id: id, name, from_signing: true });
}
/** The task's log, LCSign-style (1.6.37): local time with milliseconds, the
 *  level "I" in its own column, the category in its own column and the
 *  message aligned under the other messages, wrapping onto the message
 *  column. The category is only a display mapping of the line's own prefix
 *  (the injector's plugin line is Injector, signing and packing lines are
 *  Signer, reading the app is IPA, everything else keeps its own name with a
 *  capital first letter). A rule marks each change of category. The head
 *  block lists only facts this page really has (start time, app, identifier,
 *  version, certificate).
 *  1.6.39 (真机反馈 "和LCSign中一样用简体中文显示"): display layer only, and
 *  only when the interface language is zh — the log file and the Options log
 *  keep the original text, and other languages keep showing it. Categories
 *  get short Chinese names; the common fixed lines of the sign/install/inject/
 *  share flow are matched against their real source templates (动态值原样
 *  填入中文句式), anything unmatched stays exactly as logged. */
const SIGN_ZH_CATS = { System: "系统", Task: "任务", Injector: "注入", IPA: "应用包", Signer: "签名",
  Device: "设备", Install: "安装", Network: "网络", Page: "页面", Bridge: "桥接", Apple: "苹果", Shortcut: "快捷指令", Log: "日志" };
const SIGN_ZH_STAGES = { CreatingStagingDirectory: "创建暂存目录", ExtractingPackage: "解压安装包",
  InspectingPackage: "检查安装包", PreflightingApplication: "预检应用", VerifyingApplication: "验证应用",
  CreatingContainer: "创建容器", InstallingApplication: "安装应用", RegisteringApplication: "登记应用",
  GeneratingApplicationMap: "生成应用索引", PostflightingApplication: "安装后处理",
  InstallComplete: "安装完成", Complete: "完成" };
function signDoneDetailZh(detail) {
  const translateTail = (raw) => {
    let s = (raw || "").trim();
    if (!s) return "";
    s = s.replace("Delete its old copy.", "请删除旧副本。");
    s = s.replace("Apple did not add Increased Memory Limit to its profile.", "Apple 未在描述文件中加入提高内存限制。");
    s = s.replace(/First trust (.+) in Settings › General › VPN & Device Management\./,
      (_, who) => `请先在“设置 › 通用 › VPN 与设备管理”中信任 ${who}。`);
    return s;
  };
  let m;
  if ((m = detail.match(/^(.+) is installed\.(.*)$/))) {
    return `${m[1]} 已安装。${translateTail(m[2])}`;
  }
  if ((m = detail.match(/^(.+) is signed\.(.*)$/))) {
    return `${m[1]} 已签名。${translateTail(m[2])}`;
  }
  return detail;
}
/** One logged line in Chinese (zh interface only): the fixed templates of the
 *  signing/installing flow with their dynamic values kept. Unmatched lines
 *  are returned untouched — never a guess translation. */
function signLogZh(who, what) {
  if (LANG_CODE !== "zh" || !what) return what;
  let m;
  // 1.6.39 (参照LCSign完成页句式): 短句动词开头、耗时括号收尾，如“开始签名”“签名完成 (0.8s)”“全部完成。(0.7s)”。
  if ((m = what.match(/^start (?:Signing|Installing) (.+)$/))) return `开始${/Signing/.test(what) ? "签名" : "安装"} ${m[1]}`;
  if ((m = what.match(/^done (?:Signing|Installing) (.+): ([\s\S]+)$/))) return `全部完成。${signDoneDetailZh(m[2])}`;
  if ((m = what.match(/^done (.+): ([\s\S]+)$/))) return `全部完成。${signDoneDetailZh(m[2])}`;
  if ((m = what.match(/^failed (.+) at "([^"]*)": ([\s\S]+)$/))) return `失败 ${m[1]}（阶段：${m[2]}）：${m[3]}`;
  if ((m = what.match(/^(.+) goes over (.+) \(([^)]*)\)$/))) return `${m[1]} 将覆盖已安装的 ${m[2]}（${m[3]}），如同更新`;
  if ((m = what.match(/^(.+) is ([^;]+) now; ([^,]+), signed by another team, stays until it expires$/)))
    return `${m[1]} 现已使用 ${m[2]}；由其他团队签名的 ${m[3]} 会保留至过期`;
  if ((m = what.match(/^heartbeat unavailable: ([\s\S]+)$/))) {
    const reason = m[1] === "the device closed the connection" ? "设备已关闭连接" : m[1];
    return `心跳连接不可用：${reason}`;
  }
  if (/^Connecting$/.test(what)) return "正在连接设备";
  if (/^Checking Wi-Fi and the loopback VPN$/.test(what)) return "正在检查 Wi-Fi 与本地回环 VPN";
  if (/^Checking the connection$/.test(what)) return "正在检查连接";
  if (/^Checking installation$/.test(what)) return "正在确认安装结果";
  if (/^Waiting for Settings$/.test(what)) return "正在等待打开“设置”";
  if (/^Reading the app$/.test(what)) return "正在读取应用";
  if ((m = what.match(/^read in ([\d.]+) s(?:; (\d+) files outside Payload\/ left out)?$/)))
    return `读取完成 (${m[1]}s)` + (m[2] ? `；Payload/ 之外有 ${m[2]} 个文件未包含` : "");
  if ((m = what.match(/^removed (\d+) extension files?$/))) return `已移除 ${m[1]} 个扩展文件`;
  if ((m = what.match(/^version set to (.+)$/))) return `版本号已改为 ${m[1]}`;
  if (/^Signing$/.test(what)) return "开始签名";
  if ((m = what.match(/^Signing (\d+) of (\d+)$/))) return `开始签名 ${m[1]} / ${m[2]}`;
  if (/^Packing the app$/.test(what)) return "开始打包...";
  if ((m = what.match(/^signed with the enterprise certificate and packed in ([\d.]+) s$/)))
    return `签名完成，使用企业证书 (${m[1]}s)`;
  if ((m = what.match(/^signed and packed in ([\d.]+) s$/))) return `打包完成 (${m[1]}s)`;
  if ((m = what.match(/^signed in ([\d.]+) s$/))) return `签名完成 (${m[1]}s)`;
  if ((m = what.match(/^(\d+) extensions? signed with the profile of (.+)$/)))
    return `${m[1]} 个扩展已用 ${m[2]} 的描述文件签名`;
  if ((m = what.match(/^injected (\d+) plugin dylibs?: (.+)$/))) return `注入 插件处理完成 (${m[1]} 个插件：${m[2]})`;
  if ((m = what.match(/^downloaded in ([\d.]+) s$/))) return `下载完成 (${m[1]}s)`;
  if (/^Downloading the IPA$/.test(what)) return "正在下载安装包";
  if ((m = what.match(/^sent (\d+) MB in ([\d.]+) s \(([\d.]+) MB\/s\)$/)))
    return `已发送 ${m[1]} MB (${m[2]}s) (${m[3]} MB/s)`;
  if ((m = what.match(/^sent and installed (\d+) MB in ([\d.]+) s$/)))
    return `已发送并安装 ${m[1]} MB (${m[2]}s)`;
  if (/^sent the install request to iOS; waiting for a reply$/.test(what)) return "安装请求已发送，正在等待回复";
  if ((m = what.match(/^iOS (\w+) after ([\d.]+) s$/)))
    return SIGN_ZH_STAGES[m[1]] ? `${SIGN_ZH_STAGES[m[1]]} (${m[2]}s)` : `${m[1]} 完成 (${m[2]}s)`;
  if ((m = what.match(/^lost installation_proxy reply after ([\d.]+) s: ([\s\S]+)$/)))
    return `与 iOS 的安装回复连接中断 (${m[1]}s)：${m[2]}`;
  if (/^Preparing installation$/.test(what)) return "正在准备安装";
  if (/^Finishing installation$/.test(what)) return "正在完成安装";
  if (/^Unpacking the app$/.test(what)) return "正在解压应用";
  if (/^Verifying the app$/.test(what)) return "正在验证应用";
  if (/^Registering the app$/.test(what)) return "正在登记应用";
  if (/^Waiting for iOS to install the app$/.test(what)) return "正在等待 iOS 安装应用";
  if ((m = what.match(/^(Preparing|Sending|Installing|Finishing|Extracting|Verifying|Registering)( \d+%)?$/)))
    return { Preparing: "正在准备", Sending: "正在发送", Installing: "正在安装", Finishing: "正在完成",
      Extracting: "正在解压", Verifying: "正在验证", Registering: "正在登记" }[m[1]] + (m[2] || "");
  if (/^cancel$/.test(what)) return "已取消";
  if (/^cancelling$/.test(what)) return "正在取消…";
  if (/^share: presenting from BariStore's own view controller$/.test(what)) return "分享：正在从 BariStore 页面弹出分享页";
  if (/^share: presenting from the window's topmost controller$/.test(what)) return "分享：正在弹出分享页";
  if (/^share: presenting the sheet$/.test(what)) return "分享：正在打开分享页";
  if ((m = what.match(/^share: (.+)$/))) return `分享文件：${m[1]}`;
  if ((m = what.match(/^share (?:refused|sheet failed): ([\s\S]+)$/))) return `分享未弹出：${m[1]}`;
  if ((m = what.match(/^removed (.+)$/)) && who === "plugin") return `已移除插件 ${m[1]}`;
  if ((m = what.match(/^the signed IPA was not kept for export: ([\s\S]+)$/))) return `签名包未能保留以便导出：${m[1]}`;
  if ((m = what.match(/^the signed IPA could not be kept for export: ([\s\S]+)$/))) return `签名包未能保留以便导出：${m[1]}`;
  if ((m = what.match(/^the icon cannot be used: ([\s\S]+)$/))) return `图标无法使用：${m[1]}`;
  if ((m = what.match(/^(.+) signed with its profile for (.+)$/))) return `${m[1]} 已用其描述文件为 ${m[2]} 签名`;
  if ((m = what.match(/^(.+) is signed\.$/))) return `${m[1]} 已签名。`;
  if ((m = what.match(/^(.+) is installed\.$/))) return `${m[1]} 已安装。`;
  if ((m = what.match(/^refused: ([\s\S]+)$/))) return `已拒绝：${m[1]}`;
  if ((m = what.match(/^crashed(?: at its end)?:\s*([\s\S]+)$/))) return `任务出错：${m[1]}`;
  return what;
}
/** The finished status title in Chinese ("MG Live signed" → "MG Live 已签名"): the backend
 *  builds it from ENDS with English templates, so a zh interface runs it through the same
 *  display layer; anything else stays as-is. */
function signDoneTitleZh(title) {
  if (LANG_CODE !== "zh" || !title) return title;
  let m;
  if ((m = title.match(/^(.+) signed again$/))) return `${m[1]} 已再次签名`;
  if ((m = title.match(/^(.+) signed$/))) return `${m[1]} 已签名`;
  if ((m = title.match(/^(.+) installed$/))) return `${m[1]} 已安装`;
  if ((m = title.match(/^(.+) refreshed$/))) return `${m[1]} 已刷新`;
  if ((m = title.match(/^(.+) deleted$/))) return `${m[1]} 已删除`;
  if ((m = title.match(/^(.+) updated$/))) return `${m[1]} 已更新`;
  return title;
}
function signCategoryZh(cat) {
  return LANG_CODE === "zh" ? (SIGN_ZH_CATS[cat] || cat) : cat;
}
function signCategory(who, what) {
  const w = who || "";
  if (w === "install" && /plugin|injected/i.test(what)) return "Injector";
  if (w === "install" && /signed|packed|extension/i.test(what)) return "Signer";
  if (w === "task" && /^Reading the app/i.test(what)) return "IPA";
  if (w === "task" && /^Signing/i.test(what)) return "Signer";
  if (w === "task" && /^Packing/i.test(what)) return "Signer";
  if (w === "install") return "Signer";
  return w ? w.charAt(0).toUpperCase() + w.slice(1) : "System";
}
function signHead(p) {
  const task = S?.task, kept = task?.signed_ipa || {};
  const cert = kept.cert_serial
    ? (S?.setup?.enterprise || []).find((c) => c.serial === kept.cert_serial)?.team_name || ""
    : (S?.setup?.team_name || "");
  const rows = [];
  const started = task?.started_ms || p.started_ms;
  if (started) rows.push([t("Started"), new Date(started).toLocaleString([], { hour12: false })]);
  if (signingName(p)) rows.push([t("App"), signingName(p)]);
  const bid = kept.bundle_id || p.bundle_id;
  if (bid) rows.push([t("Bundle ID"), bid]);
  const ver = kept.version || p.version;
  if (ver) rows.push([t("Version"), ver]);
  if (cert) rows.push([t("Certificate"), cert]);
  if (!rows.length) return "";
  return `<div class="signloghead">${rows.map(([k, v]) => `<span class="signlogheadk">${esc(k)}</span><span class="signlogheadv" dir="auto">${esc(v)}</span>`).join("")}</div>`;
}
function signLogHtml(p) {
  const lines = signLog.lines || [];
  if (!lines.length) return `<div class="signlogline muted">${t("Working…")}</div>`;
  let out = signHead(p), prev = "";
  for (const ln of lines) {
    const modern = ln[8] === ".";
    const at = modern ? ln.slice(0, 12) : ln.slice(0, 8);
    const rest = modern ? ln.slice(13) : ln.slice(9);
    const cut = rest.indexOf(": ");
    const who = cut > 0 ? rest.slice(0, cut) : "", what = cut > 0 ? rest.slice(cut + 2) : rest;
    const cat = signCategory(who, what);
    if (prev && cat !== prev) out += `<div class="signlogsep"></div>`;
    prev = cat;
    // 1.6.39: zh 显示层 — 分类用中文短名、消息按真实模板译为中文（动态值保留），
    // 未匹配的行与非 zh 界面保持原文。分隔判断仍按英文分类，组界不变。
    out += `<div class="signlogline"><span class="signlogtime" dir="ltr">${esc(at)}</span><span class="signloglvl">I</span><span class="signlogwho">${esc(signCategoryZh(cat))}</span><span class="signlogwhat" dir="auto">${esc(signLogZh(who, what))}</span></div>`;
  }
  return out;
}
async function refreshSignLog(p) {
  if (!p || p.kind !== "signing" || cur() !== p) return;
  const task = S?.task;
  const since = task?.started_ms || p.started_ms || 0;
  if (signLog.since !== since) signLog = { since, lines: [], asked: 0 };
  try {
    const r = await api("/api/tasklog?since=" + since, 5000);
    if (cur() !== p || !Array.isArray(r?.lines)) return;
    signLog.lines = r.lines;
    const box = $("#signlog");
    if (box) {
      const stick = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
      box.innerHTML = signLogHtml(p);
      if (stick) box.scrollTop = box.scrollHeight;
    }
  } catch (e) { /* the page poll will bring the state; the log follows on the next round */ }
}
VIEWS.signing = (p) => {
  const task = S?.task, state = signState(task), done = !!task?.done;
  const kept = task && !task.error && task.signed_ipa;
  const app = signingApp(p);
  const pct = task?.progress;
  const bar = done ? 100 : (pct != null ? pct : 0);
  // 1.6.39 (真机反馈 "签名完成 MG Live signed"): the finished title comes from the backend
  // in English ("MG Live signed"); in a zh interface show it in the same Chinese shape
  // as the log lines ("MG Live 已签名"), keeping the app name itself untouched.
  const doneTitle = LANG_CODE === "zh" && task?.title ? signDoneTitleZh(task.title) : (task?.title || signingName(p));
  // 1.6.41: the running status text comes from the task itself (task.step,
  // set by step()/progress()), with this task's own log buffer as the
  // fallback — never from the shared full-log tail. Clearing the full log
  // mid-task empties that shared tail (the old "Working…" fallback), but
  // task.step and the task buffer both survive it, so the status keeps
  // showing the real step (开始签名 etc.) instead of degrading.
  const lastTaskLine = (() => {
    const ls = signLog.lines || [];
    for (let i = ls.length - 1; i >= 0; i--) {
      const rest = ls[i].slice(13);
      const cut = rest.indexOf(": ");
      const what = cut > 0 ? rest.slice(cut + 2) : rest;
      if (what && !what.startsWith("log: cleared")) return signLogZh("", what);
    }
    return "";
  })();
  const runStep = LANG_CODE === "zh" ? (signLogZh("", task?.step || "") || lastTaskLine || t("Working…")) : tr(task?.step || "Working…");
  const status = !task ? `<div class="signstatus">${t("Working…")}</div>`
    : state === "installed" ? `<div class="signstatus"><span class="signok">${ic("check")}</span><span>${t("Finished")}</span><span class="grow ell" dir="auto">${esc(doneTitle)}</span>${task.started_ms ? `<span class="signtime" dir="ltr">${elapsedTime(task.started_ms)}</span>` : ""}</div>`
    : state === "signed" ? `<div class="signstatus"><span class="signok">${ic("check")}</span><span>${t("Signing finished")}</span><span class="grow ell" dir="auto">${esc(doneTitle)}</span>${task.started_ms ? `<span class="signtime" dir="ltr">${elapsedTime(task.started_ms)}</span>` : ""}</div>`
    : state === "failed" ? `<div class="signstatus bad"><span class="signbad">${ic("x")}</span><span>${t("Failed")}</span><span class="grow" dir="auto">${esc(tr(task.error || task.step || ""))}</span></div>`
    : `<div class="signstatus">${taskRing(task, 28, "")}<span class="grow ell" dir="auto">${esc(runStep)}</span>${pct != null ? `<span class="signtime" dir="ltr">${Math.round(pct)}%</span>` : ""}</div>`;
  const close = done ? `<button class="signclose" onclick="leaveSigning()">${t("Close")}</button>`
    : `<button class="signclose" disabled>${t("Close")}</button>`;
  // 1.6.38: LCSign's right-hand log button, with a real job here too — the full
  // log (Options › Log), not just this task's lines. It stays usable while the
  // task runs (read-only); the Close side stays disabled until the task ends.
  const fulllog = `<button class="signlogbtn" onclick="push({kind:'log'})" aria-label="${esc(t("Log"))}">${ic("term")}</button>`;
  maybeAskInstall(p, task);
  maybeAutoLeaveSigning(p, task);
  setTimeout(() => refreshSignLog(p), 0);
  return `<div class="signpage">
    <div class="signhead">${close}<div class="signtitle ell">${esc(signTitle(task))}</div><span class="signheadsp">${fulllog}</span></div>
    <div class="signapp">${iconHtml(app, "i64")}<div class="grow"><div class="b ell" dir="auto">${esc(signingName(p))}</div>
      <div class="muted small ell" dir="auto">${esc(p.bundle_id || "")}</div></div></div>
    ${status}
    <div class="signbar"><i style="width:${bar}%"></i></div>
    <div class="signlog" id="signlog" role="log" aria-live="polite">${signLogHtml(p)}</div>
    ${signBottom(task)}
  </div>`;
};
/** Once, when signing finishes on this page: the "install it now?" sheet (LCSign's), with
 *  exactly its two buttons (1.6.34: no third Cancel beside Later; tapping outside is Later
 *  too). Later only closes the sheet and stays on the signed page, nothing installed;
 *  Install now runs the kept package through the same page, still without re-signing. */
let signAsked = "", signAskedFor = "", signAutoLeft = "";
function maybeAskInstall(p, task) {
  // 1.6.37: the ask belongs to the pure signing task only. An install task
  // (from Install now / the foot's Install) never asks again, however it ends.
  if (task?.action === "install_signed_again") return;
  if (!task?.done || task.error || !task.signed_ipa || !task.from_signing) return;
  if (signAskedFor && signAskedFor === task.signed_ipa.bundle_id + "|" + (task.signed_ipa.app_name || "")) return;
  const key = task.signed_ipa.bundle_id + "|" + task.signed_ipa.name + "|" + (task.started_ms || "");
  if (signAsked === key || alertBox) return;
  signAsked = key;
  const id = task.signed_ipa.bundle_id, name = task.signed_ipa.app_name;
  setTimeout(() => {
    const now = S?.task;
    if (cur() !== p || alertBox || now?.action === "install_signed_again") return;
    ask({ title: t("Signing finished"), message: t("Install it now? You can still use Share or Install below after closing this."),
      ok: t("Install now"), noCancel: true, run: () => installSignedAgainHere(id, name),
      other: { label: t("Later"), run: () => {} } });
  }, 350);
}
/** Close on the signing page (1.6.34): the task is finished and this page already showed
 *  its end (signed, or installed after Install now), so it is dismissed first; back on the
 *  install page the old finished square (export / install again / Done) never pops up for
 *  it again. The choices under this page are untouched. */
function leaveSigning() {
  act("dismiss", {}, false).then(() => goBack());
}
/** Auto-return once the actual install task completes on the signing page (1.6.47):
 *  only `install_signed_again` with `from_signing`, done, and no error qualifies.
 *  Sign-only completion stays for the Later / Install now sheet; failures and
 *  cancellations stay so the user can inspect the reason and close manually. */
function maybeAutoLeaveSigning(p, task) {
  if (!task?.done || task.error || !task.from_signing || task.action !== "install_signed_again") return;
  const key = `${task.action}|${task.started_ms || ""}|${task.signed_ipa?.bundle_id || ""}|${task.signed_ipa?.name || ""}`;
  if (signAutoLeft === key) return;
  signAutoLeft = key;
  const appName = task.signed_ipa?.app_name || signingName(p);
  setTimeout(() => {
    if (cur() !== p) return;
    if (slide && (slide.anims || touch?.mode)) {
      setTimeout(() => { if (cur() === p) leaveSigningInstalled(p, appName); }, 250);
      return;
    }
    leaveSigningInstalled(p, appName);
  }, 0);
}
function leaveSigningInstalled(p, appName) {
  act("dismiss", {}, false).then(() => {
    if (cur() === p) {
      goBack();
      if (appName) toast(t("{0} is installed.", appName));
    }
  });
}
/** Install the signed IPA kept for an app again, as it was signed (1.6.30). */
function installSignedAgain(id, name) {
  act("dismiss").then(() => actShown("install_signed_again", { bundle_id: id, name }));
}
function retry() {
  const r = S?.task?.retry;
  if (!r) return;
  if (r.action === "update_all" && r.offers) {
    const remaining = new Set((S.updates || []).map((u) => u.bundle_id));
    r.offers = Object.fromEntries(Object.entries(r.offers).filter(([id]) => remaining.has(id)));
  }
  const kind = PIP_ACTIONS[r.action];
  if (kind) startPip(kind);         // still inside the tap
  act("dismiss").then(() => actShown(r.action, r)).then((j) => { if (kind && !j.ok) stopPip(); });
}
/** The share sheet for a file from BariStore (Save to Files, AirDrop, another app). Called straight from a tap: iOS
 *  shows the sheet only during one. A caller may provide a fallback for unavailable or failed sharing; cancellation
 *  is intentional and does not trigger it. Without a fallback, BariStore saves the file in Files. */
function shareFile(f, fallback) {
  const save = async () => { const r = await act("save_export", { name: f.name, base64: f.base64 }); toast(r.message, !r.ok); };
  const failed = (e) => { if (e?.name === "AbortError") return; if (fallback) fallback(e); else save(); };
  let file = null;
  try {
    const bytes = Uint8Array.from(atob(f.base64), (c) => c.charCodeAt(0));
    file = new File([bytes], f.name, { type: f.type || "application/octet-stream" });
  } catch (e) {}
  try {
    if (file && navigator.share && navigator.canShare && navigator.canShare({ files: [file] })) {
      Promise.resolve(navigator.share({ files: [file] })).catch(failed);
      return true;
    }
  } catch (e) {
    failed(e);
    return false;
  }
  if (fallback) { fallback(); return false; }
  save();
  return false;
}
