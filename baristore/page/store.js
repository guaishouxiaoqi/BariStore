"use strict";
// ---------------------------------------------------------------- featured
/** AltStore's category identifiers (and BariStore's own "stores"), in the order Featured shows them. */
const CATEGORIES = [["games", "Games", "game", "#2E5BE0"], ["entertainment", "Entertainment", "film", "#E0703A"], ["stores", "Stores", "bag", "#7A4BE0"],
  ["utilities", "Utilities", "wrench", "#1D9A74"], ["developer", "Developer", "code", "#3A4A6B"], ["photo-video", "Photo & Video", "camera", "#D6336C"],
  ["social", "Social", "chat", "#0A84FF"], ["lifestyle", "Lifestyle", "heart", "#E84A5F"], ["other", "Other", "sparkle", "#8E8E93"]];
function categoryOf(a) { const c = (a.category || "").toLowerCase(); return CATEGORIES.some(([k]) => k === c) ? c : "other"; }
function categoryName(c) { return c === "all" ? t("All apps") : t(CATEGORIES.find(([k]) => k === c)?.[1] || "Other"); }
const appOf = (key) => catalogApps().find((a) => a.key === key);
function matches(a, q) {
  q = (q || "").trim().toLowerCase();
  return !q || [a.name, a.developer, a.subtitle, a.bundle_id, ...a.versions.map((v) => v.app_name)]
    .some((x) => (x || "").toLowerCase().includes(q));
}
/** BariStore's installs of a store app: from its own catalog entry, or added by hand with its identifier. */
function copyOf(i, a) { if(a.module)return !!a.bundle_id && (i.ipa_id||i.original_id)===a.bundle_id; return i.store_key ? i.store_key === a.key : i.original_id === a.bundle_id; }
function copiesOf(a) { return (S.installed || []).filter((i) => copyOf(i, a)); }
function isInstalled(a) { return (S.installed || []).some((i) => copyOf(i, a)); }
/** One line about the app: its subtitle, else its description's first sentence. */
function shortText(a) {
  if (a.subtitle) return tr(a.subtitle);
  const d = plain(tr(a.description || "")).replace(/\s+/g, " ").trim();
  const first = d.split(/(?<=[.!?])\s/)[0] || d;
  return first.length > 140 ? first.slice(0, 137) + "…" : first;
}
/** Screenshots come shrunk from BariStore (full-size ones would fill the page's memory). */
function shotUrl(u, size) { return "icon?s=" + size + "&u=" + encodeURIComponent(u); }
function appMark(a) {
  return isInstalled(a) ? `<span class="good" role="img" aria-label="${t("Installed")}">${ic("check")}</span>` : chev();
}
/** The whole row opens the app's page. */
function lockup(a, { i = "", name = "", sub = "" } = {}) {
  return `<button class="lock" data-key="${esc(a.key)}" data-i="${i}"
    onclick="openApp(this.dataset.key, this.dataset.i)">${iconHtml(a)}
    <div class="grow"><div class="nm ell" dir="auto">${esc(name || a.name)}</div><div class="ds ell" dir="auto">${esc(a.module?t("Module")+" · "+moduleById(a.module).manifest.name:sub || shortText(a) || a.developer || "")}</div></div>
    ${appMark(a)}</button>`;
}
/** A list shows a batch at a time: the next one when its end comes near (scrolling). */
const BATCH = 30;
const moreObserver = new IntersectionObserver((entries) => {
  for (const e of entries) {
    if (!e.isIntersecting || !e.target.isConnected) continue;
    if (!topLayer()?.contains(e.target)) continue;
    moreObserver.unobserve(e.target);
    const p = cur();
    p.shown = (p.shown || BATCH) + BATCH;
    if (p.kind === "search") morph($("#results"), searchResults(p));
    else if (p.kind === "source" && $("#srcapps")) morph($("#srcapps"), sourceRows(p));
    else render();
  }
}, { rootMargin: "600px 0px" });
function batched(list, p, row) {
  const shown = p.shown || BATCH;
  return list.slice(0, shown).map(row).join("") + (list.length > shown ? '<div class="more"><span class="spin"></span></div>' : "");
}
/** A hex colour a source gives (its tint), or BariStore's blue. */
function tintOf(a) {
  const h = String(a.tint || "").replace(/^#/, "");
  return /^[0-9a-f]{6}$/i.test(h) ? "#" + h : "#2450C8";
}
/** Apps not installed (owner, 1.1.0: installed ones live in My Apps); a search finds those too. */
const notInstalled = () => catalogApps().filter((a) => !isInstalled(a));
const newest = (a) => a.versions.reduce((d, v) => String(v.date || "") > d ? String(v.date || "") : d, "");
VIEWS.home_featured = () => {
  const apps = notInstalled();
  const hero = apps.filter((a) => a.recommended);
  // News is here (owner, 1.4.0-alpha.2: off the tab bar), with a dot while some is not seen yet.
  const head = `<div class="large"><h1>${t("Featured")}</h1>
    <button class="circ" onclick="push({kind:'search'})" aria-label="${t("Search")}">${ic("search")}</button>
    <button class="circ" onclick="push({kind:'news'})" aria-label="${t("News")}">${ic("news")}${unseenNews() ? '<span class="cdot"></span>' : ""}</button></div>`;
  if (!catalogApps().length) {
    const failed = catalogFailures || offlineNow() || C.sources.some((s) => !s.off && s.error);
    if (failed && !S.refreshing) return head + `<div class="empty" style="padding-top:18vh">${t("Could not load sources.")}
      <div class="btns"><button class="btn" onclick="${catalogFailures ? "loadCatalog()" : "actShown('catalog_refresh')"}">${t("Try again")}</button>
      <button class="btn sec" onclick="push({kind:'sources'})">${t("Sources")}</button></div></div>`;
    return head + `<div class="empty" style="padding-top:18vh">${S.refreshing ? `<div style="position:relative;height:40px"><span class="spin"></span></div>${t("Loading sources…")}`
      : `${t("No apps.")}<div class="btns"><button class="btn sec" onclick="push({kind:'sources'})">${t("Sources")}</button></div>`}</div>`;
  }
  const carousel = !hero.length ? "" : `<div class="carousel" onscroll="heroDots(this)">${hero.map((a) => {
    const c = tintOf(a);
    return `<button class="hero" data-key="${esc(a.key)}" onclick="openApp(this.dataset.key)"
      style="background:linear-gradient(140deg, color-mix(in srgb, ${c} 88%, #000) 0%, color-mix(in srgb, ${c} 48%, #000) 100%)">
      ${iconHtml(a, "glyph")}<div class="eyebrow">${t("Recommended")}</div><h3 dir="auto">${esc(a.name)}</h3><p dir="auto">${esc(shortText(a))}</p>
      <div class="bot">${iconHtml(a, "i44")}<div class="grow"></div>${chev()}</div></button>`;
  }).join("")}</div>${hero.length > 1 ? `<div class="dots">${hero.map((_, i) => `<i class="${i ? "" : "on"}"></i>`).join("")}</div>` : ""}`;
  const shelves = CATEGORIES.map(([k]) => {
    const list = apps.filter((a) => categoryOf(a) === k).sort((x, y) => newest(y).localeCompare(newest(x)) || x.name.localeCompare(y.name));
    if (!list.length) return "";
    const cols = [];
    for (let i = 0; i < Math.min(list.length, 12); i += 3) cols.push(list.slice(i, i + 3));
    return `<h2 class="sec">${categoryName(k)}${list.length > 3 ? `<button class="all" data-c="${k}" onclick="push({kind:'category',cat:this.dataset.c})">${t("See all")}</button>` : ""}</h2>
      <div class="shelf">${cols.map((c) => `<div class="col">${c.map((a) => lockup(a)).join("")}</div>`).join("")}</div>`;
  }).join("");
  // The errors of the fetch that ended, not while a new one runs; no source's address found: one warning (issue 60).
  const errors = S.refreshing ? [] : C.sources.filter((s) => s.error);
  return head + carousel + shelves
    + `<div class="card ics" style="margin-top:26px">${navRow("push({kind:'category',cat:'all'})", sq("grid", COLOURS.brand), t("All apps"), catalogApps().length)}</div>
    ${S.refreshing ? foot(t("updating…")) : ""}
    ${errors.length ? `<div class="notice">${offlineNow() ? offlineText() : errors.map((s) => `${esc(s.name)}: ${esc(tr(s.error))}`).join("<br>")}</div>` : ""}`;
};
/** The carousel's dots follow its scroll. */
function heroDots(el) {
  const dots = el.nextElementSibling;
  if (!dots?.classList.contains("dots")) return;
  const card = el.firstElementChild?.offsetWidth + 12 || 1;
  const at = Math.round(Math.abs(el.scrollLeft) / card);
  [...dots.children].forEach((d, i) => d.classList.toggle("on", i === at));
}
/** A category, or every app: all of it, by name, a batch at a time. */
function statusFilter(p) {
  return `<div class="chiprow">${[t("All"), t("Not installed"), t("Installed")].map((title, i) => {
    const active = (p.filter || 0) === i;
    return `<button class="${active ? "on" : ""}" aria-pressed="${active}" onclick="setStatusFilter(${i})">${title}</button>`;
  }).join("")}</div>`;
}
function setStatusFilter(filter) {
  const p = cur();
  if ((p.filter || 0) === filter) return;
  p.filter = filter;
  p.shown = BATCH;
  if (p.kind === "search") morph($("#results"), searchResults(p));
  else render();
  revealSection($(".chiprow"));
}
const filteredApps = (p) => p.filter ? catalogApps().filter((a) => isInstalled(a) === (p.filter === 2)) : catalogApps();
VIEWS.category = (p) => {
  const list = filteredApps(p).filter((a) => p.cat === "all" || categoryOf(a) === p.cat).sort((a, b) => a.name.localeCompare(b.name));
  return pageHtml(categoryName(p.cat), `${statusFilter(p)}<div class="foot" style="padding-top:0">${plural(list.length, "app")}</div>
    <div class="card" style="margin-top:12px">${list.length ? batched(list, p, (a) => lockup(a)) : `<div class="empty">${t("No apps.")}</div>`}</div>`);
};
/** Search: every app, those installed too. */
OPEN.search = (p) => { p.q = p.q || ""; if (booted) setTimeout(() => { if (cur() === p) $("#q")?.focus(); }, 380); };
function searchResults(p) {
  const q = (p.q || "").trim();
  if (!q) return `<div class="empty">${t("Search by name, developer or identifier.")}</div>`;
  const list = filteredApps(p).filter((a) => matches(a, q)).sort((a, b) => a.name.localeCompare(b.name));
  return statusFilter(p) + (list.length ? `<div class="card">${batched(list, p, (a) => lockup(a))}</div>` : `<div class="empty">${t("No apps match.")}<div class="btns"><button class="btn sec" onclick="push({kind:'sources'})">${t("Add a source")}</button></div></div>`);
}
VIEWS.search = (p) => navBar() + `<h1 class="ptitle">${t("Search")}</h1>
  <label class="searchbox">${ic("search")}<input id="q" type="search" enterkeyhint="search" autocomplete="off" autocorrect="off" spellcheck="false"
    placeholder="${t("Search apps")}" value="${esc(p.q)}" oninput="searched(this.value)"></label>
  <div id="results">${searchResults(p)}</div>`;
function searched(q) {
  const p = cur();
  const show = !!q.trim() && !p.q?.trim();
  p.q = q; p.shown = BATCH;
  if (show || !q.trim()) p.filter = 0;
  morph($("#results"), searchResults(p));
  if (show) revealSection($("#results .chiprow"));
}

// ---------------------------------------------------------------- an app's page
/** reuse_id: the App ID choice the user tapped (null: the first one, see idChoices); custom_id: one typed for
 *  Apple ID signing; bundle_id: a Bundle ID override used only with a certificate; icon: a picture BariStore keeps
 *  for the app's icon ("": the app's own), icon_url to show it; main_profile: Use main profile. */
function freshOpts() {
  return { remove_extensions: !!S.settings.remove_extensions, increased_memory: !!S.settings.increased_memory,
           main_profile: mainProfileOn(), keep_id: S.settings.keep_id !== false, reuse_id: null, reuse_extensions: false,
           custom_id: "", bundle_id: "", app_name: "", workspace_note: "", use_cert_id: false, icon: "",
           icon_url: "", extended_virtual_addressing: false, plugins: [], custom_version: "" };
}
/** The app of an install page: a store app, or an added IPA. */
const pageApp = (p) => p.kind === "local" ? p.ipa : appOf(p.key);
/** Taps an App ID choice. Replacing a copy BariStore installed takes its options over: Increased Memory Limit
 *  once it has it (owner, 1.1.0: an update turned it off), its icon, Remove extensions, and how its extensions
 *  were signed (an app installed before Use main profile keeps an App ID for each). */
function pickChoice(id) {
  const p = cur();
  p.opts.reuse_id = id;
  copyDefaults(pageApp(p), p);
  render();
}
function copyDefaults(app, p) {
  const c = idChoice(app, p.opts);
  const copy = c?.replace && (S.installed || []).find((i) => i.bundle_id === c.id);
  if (!copy) return;
  const o = p.opts;
  o.app_name = copy.options.app_name || copy.options.rename || "";
  o.increased_memory = !!(copy.options.increased_memory || copy.increased_memory);
  o.remove_extensions = !!copy.options.remove_extensions;
  o.main_profile = !!copy.options.main_profile;
  o.workspace_note = copy.workspace_note || copy.options.workspace_note || "";
  o.extended_virtual_addressing = !!copy.options.extended_virtual_addressing;
  o.bundle_id = copy.options.bundle_id || "";
  o.icon = copy.options.icon || "";
  o.icon_url = o.icon ? "custom:" + o.icon : "";
  o.custom_version = copy.options.custom_version || "";
  // Inherit the installed copy's plugins (1.6.31): remember them as this page's
  // starting point, so re-running copyDefaults (a page reopened, another App ID
  // picked) neither resurrects a removed plugin nor counts inherited ones as a
  // pending addition. Only plugins added beyond the inherited set are pending.
  const inherited = Array.isArray(copy.options.plugins) ? copy.options.plugins : [];
  if (p.pluginsBase === undefined) p.pluginsBase = [...inherited];
  const added = (o.plugins || []).filter((id) => !p.pluginsBase.includes(id));
  o.plugins = [...new Set([...inherited, ...added])];
}
/** The version an app's page starts on: the newest stable one; a track's (nightly, beta) when no stable one is
 *  left that its developers do not mark (owner, 1.4.0: "if the newest stable is marked outdated, nightly"). */
function defaultVersion(a) {
  const all = a.versions.map((v, i) => ({ v, i }));
  const usable = all.filter(({ v }) => !v.warning);
  const stable = usable.filter(({ v }) => !v.channel || /^(stable|release)$/i.test(v.channel));
  const pool = stable.length ? stable : usable.length ? usable : all;
  return pool.reduce((best, x) => String(x.v.date || "") > String(best.v.date || "") ? x : best, pool[0])?.i || 0;
}
/** An app's page; from a source's apps (`from`: its address) with that source's version picked. */
function openApp(key, version) {
  const app=appOf(key);
  if(!app)return;
  if(app.ipa)return moduleOffer(app);
  push({ kind: "app", key, v: version === "" || version == null ? null : +version });
}
OPEN.app = (p) => {
  const a = appOf(p.key);
  if (!a || !S) return;
  if (p.offer) p.v = a.versions.findIndex((v) => v.offer === p.offer);
  else {
    if (p.v == null) p.v = defaultVersion(a);
    p.offer = a.versions[p.v]?.offer;
  }
  p.opts = freshOpts();
  copyDefaults(a, p);
  loadAppIds(true);
  loadIpaInfo(p);
};
function pickVersion(i) { const p = cur(); p.versionsOpen = false; p.v = i; p.offer = appOf(p.key).versions[i].offer; render(); loadIpaInfo(p); }
/** Counts the chosen version's extensions (BariStore reads only the IPA's file list). */
async function loadIpaInfo(p) {
  const { key, offer, v: version } = p;
  if (!offer || version < 0) return;
  p.info = { state: "loading" };
  const r = await act("ipa_info", { key, version, offer });
  if (p.key !== key || p.offer !== offer) return;
  p.info = r.ok ? { state: "ok", ...r.info } : { state: "error" };
  render();
}
/** The App ID choices for an app (`bundle_id`: its own identifier, `name`), best first:
 *  - copies of it BariStore installed: Replace (the new build goes over one as an update: its App IDs, its data);
 *  - its own App ID (identifier + team) when there is one: free, it is taken again (what a new one would be);
 *    installed under it another way, Replace; another app reused it, an option that replaces that app;
 *  - New App ID: what install.fresh_identifier takes, its own identifier or, with an app on the device under it,
 *    the first of …2, 3… none is; an App ID left with that identifier (a copy installed and deleted before) is
 *    offered as its own instead, so New App ID and a Reuse never name the same one;
 *  - App IDs of apps not on this device, in one Reuse row and its page. */
function idChoices(app) {
  const team = S.setup.team, ids = S.app_ids, list = ids?.list || [];
  const own = app.bundle_id.endsWith("." + team) ? app.bundle_id : app.bundle_id + "." + team;
  const until = (a) => a?.expires ? " · " + t("until {0}", dateText(a.expires)) : "";
  const copies = (S.installed || []).filter((i) => i.original_id === app.bundle_id);
  const out = copies.map((i) => ({ id: i.bundle_id, replace: true, title: t("Replace {0}", `${i.name} ${i.version || ""}`.trim()),
    note: i.bundle_id, hint: t("Installed with BariStore. It is updated in place: its data and App IDs stay.") }));
  const mine = list.find((a) => a.identifier === own);
  const onDevice = (id) => (S.device_apps || []).some((d) => d.bundle_id === id) || (S.installed || []).some((i) => i.bundle_id === id)
    || list.some((a) => a.identifier === id && a.app && !a.note.startsWith("created under") && a.note !== "extension");
  // Its own App IDs: its identifier, or one New App ID made for a second copy before (…2, …3), and their extensions'.
  const base = own.slice(0, -team.length - 1);
  const itsOwn = (i) => { const m = i.startsWith(base) && i.slice(base.length).match(/^(\d*)\.(.+)$/);
    return !!m && (m[2] === team || m[2].startsWith(team + ".")) && m[1] !== "1"; };
  let fresh = own, other = null;
  if (mine && onDevice(own)) {
    let n = 2;
    while (onDevice(`${base}${n}.${team}`)) n++;
    fresh = `${base}${n}.${team}`;
  }
  if (mine && !copies.some((i) => i.bundle_id === own)) {
    if (!mine.app) out.push({ id: own, title: t("Its own App ID"), note: own + until(mine), hint: t("Made for it before and free again.") });
    else if (!mine.note.startsWith("used by")) out.push({ id: own, replace: true, title: t("Replace {0}", mine.app), note: own,
      hint: t("{0} is on this device under its own App ID. It is updated in place: its data stays.", mine.app) });
    else other = { id: own, title: t("Its own App ID"), note: own,
      warn: t("{0} is installed under it now: installing replaces {0}.", mine.app) };
  }
  const left = fresh !== own && list.find((a) => a.identifier === fresh && !a.app);
  if (left) out.push({ id: fresh, title: t("Its own App ID"), note: fresh + until(left), hint: t("Made for it before and free again.") });
  else if (!mine || mine.app) out.push({ id: "", title: t("New App ID"), note: ids?.list && ids.free ? t("{0} of {1} left", ids.left, ids.max) : "" });
  if (other) out.push(other);
  for (const a of list) {
    if (!a.app && !itsOwn(a.identifier) && !copies.some((i) => i.bundle_id === a.identifier)) {
      out.push({ id: a.identifier, reused: true, name: a.name, tag: a.note, note: a.identifier, until: a.expires });
    }
  }
  out.push({ id: "custom", custom: true, title: t("Custom App ID"), note: t("One you type or a random one") });
  return out;
}
/** The choice picked: the one tapped, else the first. */
function idChoice(app, opts) {
  const all = idChoices(app);
  return all.find((c) => c.id === opts.reuse_id) || all[0];
}
/** Reuse an App ID: the App IDs of apps not on this device by name, each with what it is under (as My Apps tags
 *  it), its identifier, and until when on the right. */
VIEWS.reuse = (p) => {
  const s = stack(), parent = s[s.length - 2], app = pageApp(parent), picked = idChoice(app, parent.opts);
  const rows = batched(idChoices(app).filter((c) => c.reused).sort((a, b) => a.id < b.id ? -1 : 1), p, (c) => `<button class="li tap"
      data-id="${esc(c.id)}" onclick="pickReuse(this.dataset.id)"><div class="grow">
      <div dir="auto">${esc(c.name)}${c.tag ? `<span class="tag" dir="auto">${esc(tr(c.tag))}</span>` : ""}</div>
      <div class="ell muted small" dir="auto">${esc(c.note)}</div></div>
      ${c.until ? `<div class="small muted" style="flex:none">${esc(t("until {0}", dateText(c.until)))}</div>` : ""}
      ${c.id === picked.id ? ic("check", "check") : '<span style="width:20px"></span>'}</button>`);
  return pageHtml(t("Reuse an App ID"), `<div class="card">${rows}</div>${foot(t("App IDs of apps not on this device. The app takes the one you tap."))}`);
};
function pickReuse(id) {
  const s = stack(), parent = s[s.length - 2];
  parent.opts.reuse_id = id;
  copyDefaults(pageApp(parent), parent);
  goBack();
}
/** A custom App ID as BariStore makes it (install.rs custom_identifier): the team appended; null when it is not one. */
function customId(typed) {
  const id = (typed || "").trim(), team = S.setup.team;
  if (!/^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/.test(id)) return null;
  return id.endsWith("." + team) ? id : id + "." + team;
}
function customIdNote(typed) {
  const full = customId(typed);
  return full ? t("Installs as {0}: this custom App ID is also the Bundle ID. The team ID is included.", full)
    : t("Letters, digits, '-' and dots, such as com.example.app.");
}
function typedId(value) { cur().opts.custom_id = value; $("#customnote").textContent = customIdNote(value); }
/** Random: an identifier such as com.kqzvtm.wfrbxa, which names nothing (issue #22). */
function randomId() {
  const word = () => Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => "abcdefghijklmnopqrstuvwxyz"[b % 26]).join("");
  const id = `com.${word()}.${word()}`;
  $("#customid").value = id;
  typedId(id);
}
/** The App ID choice's "Extensions too": whether it can be on, and what to say. */
function extensionsToo(choice, p) {
  const ids = S.app_ids, pick = choice?.id, info = p.info, opts = p.opts;
  if (!pick || choice.replace || choice.custom || !ids?.list) return null;
  if (opts.main_profile) return { ok: false, hidden: true };
  const freeUnder = ids.list.filter((a) => !a.app && a.identifier.startsWith(pick + ".")).length;
  const known = info?.state === "ok";
  const need = known ? (opts.remove_extensions ? info.extensions - info.removable : info.extensions) : null;
  if (need === 0) return { ok: false, hidden: true };
  if (info?.state === "loading") return { ok: false, note: t("Counting the app's extensions…") };
  const under = plural(freeUnder, "free App ID under the chosen one", "free App IDs under the chosen one");
  if (!known) return { ok: freeUnder > 0, note: t("BariStore could not count the app's extensions before downloading it; {0}.", under) };
  return { ok: freeUnder >= need, note: t("The app has {0}; {1}.", plural(need, "extension"), under) + (freeUnder >= need ? "" : " " + t("Too few: they get new App IDs.")) };
}
function versionPicker(a, p, v) {
  return `<div class="card adv"><button class="li tap versions" aria-expanded="${!!p.versionsOpen}" onclick="toggleSection(this,'versionsOpen')">
    <div class="grow"><div class="b ell">${t("Choose a version")}</div>
    <div class="muted small ell" dir="auto">${esc(channelName(a, v))} · ${ver(versionOf(a, v))}</div></div>
    ${ic("down", "chev flip" + (p.versionsOpen ? " up" : ""))}</button>${p.versionsOpen ? `<div class="version-list">${versionRows(a, p)}</div>` : ""}</div>`;
}
function versionRows(a, p) {
  return `${batched(a.versions.map((x, i) => ({ x, i })), p, ({ x, i }) => `<button class="choice ${i === p.v ? "on" : ""}" aria-pressed="${i === p.v}" data-i="${i}" onclick="pickVersion(+this.dataset.i)">
      <div class="radio"></div><div class="grow"><div class="b">${esc(channelName(a, x))} <span class="muted" style="font-weight:400">${ver(versionOf(a, x))}</span></div>
      <div class="muted small" dir="auto">${esc(x.source)}${x.date ? " · " + esc(String(x.date).slice(0, 10)) : ""}${x.size ? " · " + Math.round(x.size / 1e6) + " MB" : ""}</div>
      ${x.warning ? `<div class="note">${esc(tr(x.warning))}</div>` : ""}</div></button>`)}`;
}
function advancedHtml(app, p) {
  const o = p.opts, info = p.info, ids = S.app_ids, choices = idChoices(app), picked = idChoice(app, o);
  // #customid (the custom bundle ID) is the field at a page's very bottom: nav.js makes room for the keyboard before it has the focus.
  const choice = (c) => `<button class="choice ${c.id === picked.id ? "on" : ""}" aria-pressed="${c.id === picked.id}" data-id="${esc(c.id)}" onclick="pickChoice(this.dataset.id)">
      <div class="radio"></div><div class="grow"><div class="b ell">${esc(c.title)}</div>
      ${c.note ? `<div class="muted small ell">${esc(c.note)}</div>` : ""}${c.hint ? `<div class="muted small">${esc(c.hint)}</div>` : ""}
      ${c.warn ? `<div class="note">${esc(c.warn)}</div>` : ""}
      </div></button>${c.custom && c.id === picked.id ? `<div style="display:flex;gap:8px;align-items:center;margin-top:8px" onclick="event.stopPropagation()">
        <input class="field" id="customid" autocapitalize="none" autocorrect="off" spellcheck="false" style="padding:10px 12px"
        placeholder="com.example.app" value="${esc(o.custom_id)}" oninput="typedId(this.value)">
        <button class="get" onclick="randomId()">${t("Random")}</button></div>
        <div class="muted small" id="customnote" style="margin-top:6px">${esc(customIdNote(o.custom_id))}</div>` : ""}`;
  // App IDs of apps not on this device: one row, their page behind it; the one picked shows in it.
  const reusable = choices.filter((c) => c.reused), reusing = picked.reused;
  const reuseRow = !reusable.length ? "" : `<button class="choice ${reusing ? "on" : ""}" onclick="push({kind:'reuse'})">
      <div class="radio"></div><div class="grow"><div class="b ell">${t("Reuse an App ID")}</div>
      ${reusing ? `<div class="small" dir="auto">${esc(picked.name)}${picked.tag ? `<span class="tag" dir="auto">${esc(tr(picked.tag))}</span>` : ""}</div>
        <div class="muted small ell" dir="auto">${esc(picked.note)}${picked.until ? " · " + esc(t("until {0}", dateText(picked.until))) : ""}</div>`
        : `<div class="muted small">${esc(plural(reusable.length, "free App ID"))}</div>`}</div>${chev()}</button>`;
  const ext = extensionsToo(picked, p);
  const appIds = !S.setup.signed_in ? "" : `${lab("App ID")}${S.setup.enterprise.length
       ? `<div class="muted small" style="margin:-2px 4px 8px">${t("When the Apple ID signs.")}</div>` : ""}${choices.filter((c) => !c.reused).map((c) => (c.custom ? reuseRow : "") + choice(c)).join("")}
       ${!ids || !ids.list ? `<div class="muted small" style="margin-top:8px">${appIdsError ? esc(tr(appIdsError)) : t("Loading your App IDs…")}</div>`
         : reusable.length ? "" : `<div class="muted small" style="margin-top:8px">${t("No App ID of a deleted app is free to reuse.")}</div>`}
       ${ext && !ext.hidden ? `<div class="card" style="margin-top:8px">${toggleRow("opt:reuse_extensions", t("Extensions too"),
         `${t("Extensions take free App IDs under the chosen one instead of new ones.")} ${esc(ext.note)}`, o.reuse_extensions && ext.ok, !ext.ok)}</div>` : ""}`;
  const shown = o.icon ? { name: app.name, icon_url: o.icon_url } : app;
  return `<div class="open">${lab(t("Options"))}<div class="card ics">
      ${toggleRow("opt:remove_extensions", t("Remove extensions"), `${freeTeam() ? t("Uses fewer App IDs (a free Apple ID has 10).") + " " : ""}${t("Widgets and share sheets of this app stop working.")}`,
        o.remove_extensions, false, sq("puzzle", COLOURS.purple))}
      ${!S.setup.signed_in || info?.state === "ok" && !info.extensions ? "" : toggleRow("opt:main_profile", t("Use main profile"),
        t("Its extensions use the app's App ID and profile: one App ID for all. A few extensions may not work."),
        o.main_profile && !o.remove_extensions, o.remove_extensions, sq("idc", COLOURS.blue))}
      ${toggleRow("opt:increased_memory",t("Increased Memory Limit"),t("More memory for emulators and LiveContainer, where the device supports it."),
        o.increased_memory, !S.setup.signed_in && !S.setup.enterprise.some(c=>c.memory && c.expires*1000>Date.now()) && !o.increased_memory, sq("cpu",COLOURS.orange))}
      ${evaRow(app, p)}
      ${!S.setup.enterprise.length ? "" : toggleRow("opt:keep_id", t("Keep original ID"),
        t("The original ID may be needed for notifications. The App Store copy cannot coexist."),
        o.keep_id && !o.bundle_id && !o.use_cert_id, !!o.bundle_id || o.use_cert_id, sq("bell", COLOURS.red))}
      <div class="li">${iconHtml(shown, "i30")}<div class="grow"><div>${t("App icon")}</div>
        <div class="muted small">${o.icon ? t("Your picture") : t("The app's own")}</div></div>
        ${o.icon ? `<button class="get" onclick="const o = cur().opts; o.icon = ''; o.icon_url = ''; render()">${t("Reset")}</button>` : ""}
        <button class="get" onclick="choosePageIcon()">${t("Choose")}</button></div></div>
    ${pluginsRows(p)}${processorRows(p)}${appIds}</div>`;
}
/** 1.6.43: Extended Virtual Addressing as a resident Advanced row (owner: "也放在高级配置中，不然操作有点复杂").
 *  It reads/writes the same persisted opt the signing-time review and the profile check already use
 *  (extended_virtual_addressing, inherited via copyDefaults and shown in advancedSummary) — no new storage.
 *  Eligibility is not widened: the row is disabled with its reason when this copy cannot use it (a
 *  LiveContainer copy, or a device below iOS 14), and the signing-time check still verifies the actual
 *  profile before signing; a mismatch there keeps its "continue without it / stop" confirmation.
 *  Whether the chosen profile authorizes it is only known at signing time, so an enabled row the profile
 *  rejects is stopped there, never written into entitlements. */
function evaRow(app, p) {
  const o = p.opts;
  const version = p.kind === "app" ? app.versions?.[p.v] : null;
  const liveContainer = !!version?.copy || isLc(app?.bundle_id);
  if (liveContainer) return toggleRow("opt:extended_virtual_addressing", t("Extended Virtual Addressing"),
    t("Extended Virtual Addressing is not available for LiveContainer copies."), false, true, sq("layers", COLOURS.teal));
  return toggleRow("opt:extended_virtual_addressing", t("Extended Virtual Addressing"),
    t("Uses the extended virtual address space when the signing profile allows it."),
    o.extended_virtual_addressing, false, sq("layers", COLOURS.teal));
}
/** Advanced, closed: what it holds in one line. */
function advancedSummary(app, p) {
  const parts = [signers().length > 1 ? t("Sign with") + "…" :
    S.setup.signed_in ? t("Apple ID") : S.setup.enterprise[0]?.team_name || ""];
  if (S.setup.signed_in) parts.push(idChoice(app, p.opts).title);
  if (p.opts.remove_extensions) parts.push(t("Remove extensions"));
  if (p.opts.increased_memory) parts.push(t("Increased Memory Limit"));
  if (p.opts.extended_virtual_addressing) parts.push(t("Extended Virtual Addressing"));
  if (p.opts.keep_id && !p.opts.use_cert_id && !p.opts.bundle_id) parts.push(t("Keep original ID"));
  if (p.opts.use_cert_id) parts.push(t("Use certificate's Bundle ID"));
  if (p.opts.bundle_id) parts.push(t("Edit Bundle ID"));
  if (p.opts.app_name) parts.push(t("Custom app name"));
  if (p.opts.custom_version) parts.push(t("Custom version"));
  if (p.opts.workspace_note) parts.push(t("Workspace note"));
  if (p.opts.icon) parts.push(t("Your picture"));
  if (p.opts.plugins?.length) parts.push(plural(p.opts.plugins.length, "plugin"));
  return parts.join(" · ");
}
function advanced(app, p) {
  return `<div class="card adv"><button aria-expanded="${!!p.adv}" class="li tap" onclick="toggleSection(this,'adv')">${sq("sliders", "#5B6478")}
      <div class="grow"><div class="b">${t("Advanced")}</div><div class="muted small ell">${esc(p.adv ? t("The defaults suit most apps.") : advancedSummary(app, p))}</div></div>
      ${ic("down", "chev flip" + (p.adv ? " up" : ""))}</button>${p.adv ? advancedHtml(app, p) : ""}</div>`;
}
/** Advanced › Injected plugins (like LCSign): the plugins chosen for this install, each with its
 *  Remove, plus Add plugin. Choosing only marks it for this install; it takes effect when the app is
 *  signed and installed below. A plugin whose file BariStore no longer has is marked gone. */
function pluginsRows(p) {
  const o = p.opts, all = S.plugins || [], byId = new Map(all.map((x) => [x.id, x]));
  const rows = (o.plugins || []).map((id) => {
    const pl = byId.get(id);
    const title = pl ? pl.name : id;
    const note = pl ? pl.dylibs.map((d) => d.name).join(", ")
      : t("This plugin file is gone: remove it and add it again.");
    return `<div class="li">${sq("puzzle", COLOURS.purple)}<div class="grow"><div class="ell" dir="auto">${esc(title)}</div>
      <div class="muted small ell" dir="auto">${esc(note)}</div></div>
      <button class="get" onclick="removePlugin(${JSON.stringify(id)})">${t("Remove")}</button></div>`;
  }).join("");
  const base = p.pluginsBase || [];
  const addedCount = (o.plugins || []).filter((id) => !base.includes(id)).length;
  const pending = addedCount
    ? `<div class="muted small" style="margin-top:8px">${esc(t("Pending changes: add {0}. They take effect when you sign and install below.", plural(addedCount, "plugin")))}</div>` : "";
  return `${lab(t("Injected plugins"))}<div class="card ics">
      ${rows || `<div class="li"><div class="grow"><div class="muted">${t("No plugins yet. Tap Add plugin, or share a plugin to BariStore from Files.")}</div></div></div>`}
      <button class="li tap" onclick="addPlugin()">${sq("puzzle", COLOURS.purple)}<div class="grow"><div>${t("Add plugin")}</div>
      <div class="muted small">${t("A .dylib or .deb plugin file.")}</div></div>${chev()}</button></div>${pending}`;
}
function addPlugin() {
  const p = cur();
  pickFile(".dylib,.deb,application/octet-stream", async (file) => {
    try {
      const r = await (await timed(T + "/api/upload-plugin?name=" + encodeURIComponent(file.name), { method: "POST", body: file }, 120000)).json();
      if (!r.ok) { toast(r.message, true); return; }
      await poll();
      if (!(p.opts.plugins || []).includes(r.id)) p.opts.plugins = [...(p.opts.plugins || []), r.id];
      render();
    } catch (e) { toast("Sending failed.", true); }
  }, "file");
}
function removePlugin(id) {
  // Remove only un-chooses the plugin for this install (1.6.31): the file stays
  // in BariStore's plugin store for the next install. Deleting the file here
  // made the row come back as "gone" whenever the page rebuilt its options
  // from the installed app's record, which still listed the plugin.
  const p = cur();
  p.opts.plugins = (p.opts.plugins || []).filter((x) => x !== id);
  render();
}
/** Advanced › App icon › Choose: the picture shows at once and goes with the install. */
function choosePageIcon() {
  const p = cur();
  pickIcon((r) => { p.opts.icon = r.icon; p.opts.icon_url = r.url; render(); });
}
/** Photos or Files for an app's icon. The page makes it square (the middle of the picture), 512 px, on white
 *  (iOS shows an icon's see-through parts black), and BariStore keeps it; `done` gets {icon, url}. */
function pickIcon(done) {
  pickFile("image/*", async (file) => {
    try {
      const png = await squareIcon(file);
      const r = await (await timed(T + "/api/upload-icon", { method: "POST", body: png }, 60000)).json();
      if (r.ok) done(r); else toast(r.message, true);
    } catch (e) { toast("That picture cannot be used.", true); }
  }, "file");
}
function squareIcon(file) {
  return new Promise((resolve, reject) => {
    const img = new Image(), url = URL.createObjectURL(file);
    img.onload = () => {
      const side = Math.min(img.naturalWidth, img.naturalHeight), canvas = document.createElement("canvas");
      canvas.width = canvas.height = 512;
      const g = canvas.getContext("2d");
      g.fillStyle = "#fff"; g.fillRect(0, 0, 512, 512);
      g.drawImage(img, (img.naturalWidth - side) / 2, (img.naturalHeight - side) / 2, side, side, 0, 0, 512, 512);
      URL.revokeObjectURL(url);
      canvas.toBlob((b) => b ? resolve(b) : reject(new Error("no PNG")), "image/png");
    };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("not a picture")); };
    img.src = url;
  });
}
/** Whether LiveContainer is on this device, whoever installed it (the device's app list, asked when BariStore
 *  connects and with the App IDs; BariStore's own list before that): Install to LiveContainer is offered then
 *  (`app`: not for LiveContainer itself). */
const isLc = (id) => String(id || "").toLowerCase().startsWith("com.kdt.livecontainer");
const isLcKind = (kind) => kind === "livecontainer" || kind === "livecontainer+sidestore";
/** LiveContainer is on the device (BariStore installed it, or the device's apps last seen have it). */
function lcOnDevice() {
  return (S.installed || []).some((i) => isLcKind(i.kind))
    || (S.device_apps || []).some((d) => isLc(d.bundle_id) || d.name === "LiveContainer");
}
// Not on LiveContainer's own pages, its copies' (com.kdt.LiveContainer2, 3) too.
function hasLiveContainer(app) { return !app?.versions?.some(v=>v.account) && !isLc(app?.bundle_id) && lcOnDevice(); }
/** The main button (1.6.32): it signs first, then installs, so it says so in every case —
 *  a new app, an update over an installed one, an app beside LiveContainer. The separate
 *  "Install to LiveContainer" button beside it is unchanged. */
function installLabel(app, version, opts) {
  return t("Sign and install");
}
/** A version's name: its track as its source names it ("Nightly", in every language), "Stable" beside tracks,
 *  else its source. */
function channelName(a, x) {
  if (x.channel) return x.channel[0].toUpperCase() + x.channel.slice(1);
  return a.versions.some((v) => v.source_url === x.source_url && v.channel) ? t("Stable") : x.source;
}
/** A version as it shows beside its track's name: "nightly 2026-12-05" of Nightly is "2026-12-05" (it said "Nightly
 *  nightly 2026-12-05"). */
function versionOf(a, x) {
  const name = channelName(a, x).toLowerCase(), v = String(x.version || "");
  return v.toLowerCase().startsWith(name + " ") ? v.slice(name.length + 1) : v;
}
/** The device's iOS is older than a version asks for. */
function tooOld(minOs) {
  const have = String(S.ios || "").split(".").map(Number), want = String(minOs || "").split(".").map(Number);
  if (!S.ios || !minOs || !want[0]) return false;
  for (let i = 0; i < 3; i++) { if ((have[i] || 0) !== (want[i] || 0)) return (have[i] || 0) < (want[i] || 0); }
  return false;
}
/** The head of an install page: a big icon; beside it the name, Install and, small under it, Install to
 *  LiveContainer with LiveContainer's icon (owner, 1.4.0-alpha.2: the two buttons were out of proportion). */
function installHead(app, p, { title, sub, version, lc }) {
  const label = installLabel(app, version, p.opts);
  const lcApp = catalogApp("com.kdt.livecontainer");
  const lcLink = hasLiveContainer(app), targets = moduleTargets(app);
  return `<div class="dhead ins${lcLink || targets.length ? "" : " solo"}" id="dhead">${iconHtml(app, "i140")}<div class="col"><div class="title-line"><h1 dir="auto">${esc(p.opts.app_name || title)}</h1>
      <button class="circ editopt" aria-label="${esc(t("Options"))}" title="${esc(t("Options"))}" onclick="openInstallEditMenu(this)">${ic("edit")}</button></div>
      <div class="subrow"><span class="sub ell" dir="auto">${esc(sub)}</span></div>
      <div class="acts"><button class="btn dl" onclick="${p.kind === "app" ? "install()" : "installLocal()"}">${ic("dl")}<span class="ell">${label}</span></button>
        ${targets.length ? moduleInstallButton(targets, lcLink) : lcLink ? `<button class="lclink" onclick="${lc}">${lcApp ? iconHtml(lcApp, "i20") : ic("box")}<span class="ell">${t("Install to LiveContainer")}</span></button>` : ""}
      </div></div></div>`;
}
function focusEditor(id) {
  setTimeout(() => { const input = $("#" + id); input?.focus(); input?.select(); }, 60);
}
function currentInstallName(p) {
  if (p.opts.app_name) return p.opts.app_name;
  if (p.current_name) return p.current_name;
  if (p.kind === "local") return p.ipa.name || "";
  const app = appOf(p.key);
  return app?.versions[p.v]?.app_name || app?.name || "";
}
/** The version an install page shows: the custom one when set (1.6.32), else the app's own.
 *  For a re-sign from My Apps (a `target`, no kind) the installed record's version is the
 *  starting point. */
function currentInstallVersion(p) {
  if (p.opts.custom_version) return p.opts.custom_version;
  if (p.kind === "local") return p.ipa.version || "";
  if (p.kind === "app") { const app = appOf(p.key); return app?.versions[p.v]?.version || ""; }
  return p.current_version || "";
}
function installBundleId(p) {
  const o = p.opts, app = pageApp(p);
  if (o.bundle_id) return o.bundle_id;
  if (o.use_cert_id) return p.certificateAppId || S.setup.enterprise.find((c) => c.app_id && !c.app_id.endsWith("*"))?.app_id || app?.bundle_id || "";
  if (p.restore_bundle_id) return p.restore_bundle_id;
  return app?.bundle_id || "";
}
function editAppName(p) {
  let value = currentInstallName(p);
  ask({ title: "Edit app name", ok: "OK",
    html: () => `<input class="field" id="edit-app-name" maxlength="80" dir="auto" autocomplete="off" value="${esc(value)}" onkeydown="if(event.key==='Enter')confirmed()">`,
    check: () => { value = $("#edit-app-name")?.value || ""; return true; },
    run: () => { p.opts.app_name = value.trim().slice(0, 80); p.changed ||= {}; p.changed.app_name = true; render(); } });
  focusEditor("edit-app-name");
}
/** Edit version (1.6.32), like Edit Bundle ID: prefilled with the version the page shows,
 *  checked before it is kept (trimmed, non-empty, at most 40 characters of letters, digits
 *  and . - + _), and Reset clears it back to the app's own version. Only
 *  CFBundleShortVersionString is written at signing; the build number is untouched. */
function editVersion(p) {
  let value = currentInstallVersion(p);
  ask({ title: "Edit version", ok: "OK",
    html: () => `<input class="field" id="edit-version" maxlength="40" dir="ltr" autocapitalize="none" autocorrect="off" spellcheck="false" autocomplete="off" value="${esc(value)}" onkeydown="if(event.key==='Enter')confirmed()">
      <p>${t("Only the version number shown in Settings changes; the build number stays as it is.")}</p>`,
    check: () => {
      value = $("#edit-version")?.value.trim() || "";
      const valid = !!value && value.length <= 40 && [...value].every((c) => /[A-Za-z0-9.\-+_]/.test(c));
      if (!valid) { toast(t("Enter a valid version, such as 1.5.1."), true); return false; }
      return true;
    },
    run: () => { p.opts.custom_version = value; p.changed ||= {}; p.changed.custom_version = true; render(); },
    other: { label: t("Reset"), run: () => { p.opts.custom_version = ""; p.changed ||= {}; p.changed.custom_version = true; render(); } } });
  focusEditor("edit-version");
}
function editBundleId(p) {
  let value = installBundleId(p);
  ask({ title: "Edit Bundle ID", ok: "OK",
    html: () => `<input class="field" id="edit-bundle-id" maxlength="155" dir="ltr" autocapitalize="none" autocorrect="off" spellcheck="false" autocomplete="off" value="${esc(value)}" onkeydown="if(event.key==='Enter')confirmed()">
      <p>${t("Only certificate signing uses this value; Apple ID signing ignores it.")}</p><p>${t("The selected certificate profile must allow this Bundle ID.")}</p>`,
    check: () => {
      value = $("#edit-bundle-id")?.value.trim() || "";
      const parts = value.split("."), valid = value.length <= 155 && parts.length > 1 && parts.every((part) =>
        part && [...part].every((c) => /[A-Za-z0-9-]/.test(c)));
      if (!valid) { toast(t("Enter a valid Bundle ID, such as com.example.app."), true); return false; }
      return true;
    },
    run: () => { p.opts.bundle_id = value; p.opts.use_cert_id = false; p.changed ||= {}; p.changed.bundle_id = true; p.changed.use_cert_id = true; render(); },
    other: { label: t("Reset"), run: () => { p.opts.bundle_id = ""; p.opts.use_cert_id = false; p.changed ||= {}; p.changed.bundle_id = true; p.changed.use_cert_id = true; render(); } } });
  focusEditor("edit-bundle-id");
}
function editWorkspaceNote(p) {
  let value = p.opts.workspace_note || "";
  ask({ title: "Workspace note", ok: "OK",
    html: () => `<input class="field" id="edit-workspace-note" maxlength="160" dir="auto" autocomplete="off" value="${esc(value)}" onkeydown="if(event.key==='Enter')confirmed()">`,
    check: () => { value = $("#edit-workspace-note")?.value || ""; return true; },
    run: () => { p.opts.workspace_note = value.trim().slice(0, 160); p.changed ||= {}; p.changed.workspace_note = true; render(); } });
  focusEditor("edit-workspace-note");
}
function useCertificateBundleId(p) {
  const cert = p.signer ? S.setup.enterprise.find((c) => c.serial === p.signer) :
    S.setup.enterprise.find((c) => c.app_id && !c.app_id.endsWith("*"));
  if (!cert?.app_id || cert.app_id.endsWith("*")) {
    toast(t("Choose a certificate with an exact App ID."), true);
    return;
  }
  p.opts.use_cert_id = true;
  p.opts.bundle_id = "";
  p.certificateAppId = cert.app_id;
  p.changed ||= {};
  p.changed.use_cert_id = true;
  p.changed.bundle_id = true;
  render();
}
function openInstallEditMenu(button, target) {
  const p = target || cur();
  const items = [
    { id: "name", label: t("Edit app name"), icon: "edit" },
    { id: "version", label: t("Edit version"), icon: "edit" },
    ...(p.allowBundleId === false ? [] : [
      { id: "bundle", label: t("Edit Bundle ID"), icon: "idc" },
      { id: "cert", label: t("Use certificate's Bundle ID"), icon: "cert" },
    ]),
    { id: "note", label: t("Workspace note"), icon: "edit" },
  ];
  openActionMenu(button, items, (id) => {
    if (id === "name") editAppName(p);
    else if (id === "version") editVersion(p);
    else if (id === "bundle") editBundleId(p);
    else if (id === "cert") useCertificateBundleId(p);
    else if (id === "note") editWorkspaceNote(p);
  });
}
/** The bar's middle once the head is scrolled away: the icon and Install. */
function installBar(app, p, version) {
  return navBar(`${iconHtml(app, "i30")}`, `<button class="get fill late" onclick="${p.kind === "app" ? "install()" : "installLocal()"}">${installLabel(app, version, p.opts)}</button>`);
}
/** The screenshots shown on the page, and in the viewer in the same order. */
const appShots = (a) => (a.screenshots || []).map((u) => shotUrl(u, 1100)).filter((u) => !picFailed(u));
/** One of an app page's facts: what it is, its value. */
function showVersion(value, installed) {
  inform({ title: t("Version"), html: `<div class="full-version">${installed ? `<div class="muted small">${t("Installed {0}", ver(installed))}</div>` : ""}${ver(value)}</div>` });
}
function versionFact(value, installed = "") {
  return `<button data-version="${esc(value)}" data-installed="${esc(installed)}" onclick="showVersion(this.dataset.version,this.dataset.installed)">
    <span class="k">${t("Version")}${ic("right", "chev")}</span><span class="v" dir="ltr">${esc(value)}</span></button>`;
}
const factBox = (k, val) => `<div><div class="k">${k}</div><div class="v" dir="auto">${esc(val)}</div></div>`;
VIEWS.app = (p) => {
  const a = appOf(p.key);
  if (!a) return navBar() + `<div class="empty" style="padding-top:20vh">${S.refreshing || C.rev == null ? t("Loading sources…") : t("This app is no longer in your sources.")}</div>`;
  if (!p.opts) OPEN.app(p);
  if (p.offer && a.versions[p.v]?.offer !== p.offer) p.v = a.versions.findIndex((v) => v.offer === p.offer);
  const v = a.versions[p.v], info = p.info;
  if (!v || !p.offer) return pageHtml(a.name, `<div class="notice">${t("This version is no longer offered.")}</div>` + versionRows(a, p));
  const shots = appShots(a);
  const ext = info?.state === "ok" ? (info.extensions ? String(info.extensions) : t("None")) : info?.state === "loading" ? "…" : "—";
  const desc = plain(tr(a.description || "")), notes = plain(v?.notes, v?.version);
  return installBar(a, p, v?.version) + installHead(a, p, { title: v?.app_name || a.name, sub: a.developer || shortText(a), version: v?.version, lc: "installToLc()" })
    + (v?.warning ? `<div class="notice">${esc(tr(v.warning))}</div>` : "")
    + (tooOld(v?.min_os) ? `<div class="notice bad">${t("This version needs iOS {0}; this device has {1}.", esc(v.min_os), esc(S.ios))}</div>` : "")
    + `<div class="facts">${versionFact(currentInstallVersion(p) || v.version || "—", installedOf(idChoice(a, p.opts)?.id)?.version)}${factBox(t("Size"), v?.size ? Math.round(v.size / 1e6) + " MB" : "—")}
      ${factBox(t("Extensions"), ext)}${factBox(a.module?t("Module"):t("Source"), v?.source || "")}</div>`
    + (a.versions.length > 1 ? versionPicker(a, p, v) : "")
    + (shots.length ? `<div class="shots">${shots.map((u, i) => `<button class="pic${shownPics.has(u) ? "" : " loading"}" aria-label="${t("Screenshots")}" onclick="openViewer(${i})">${pic(u, true)}</button>`).join("")}</div>` : "")
    + (desc ? `<div class="desc${p.more ? " open" : ""}"><p dir="auto">${esc(desc.slice(0, 4000))}</p>
      ${!p.more && (desc.length > 150 || desc.includes("\n")) ? `<button class="morebtn" onclick="expandText(this,'more')">${t("more")}</button>` : ""}</div>` : "")
    + (notes ? `<div class="desc${p.notes ? " open" : ""}" style="padding-top:22px"><h3>${t("What's New")}<small>${ver(String(v.date || "").slice(0, 10) || v.version || "")}</small></h3>
      <p dir="auto">${esc(notes.slice(0, 4000))}</p>
      ${!p.notes && (notes.length > 150 || notes.includes("\n")) ? `<button class="morebtn" onclick="expandText(this,'notes')">${t("more")}</button>` : ""}</div>` : "")
    + advanced(a, p);
};
/** What the install sends: the App ID choice (a custom one as typed), "Extensions too" only when it is
 *  allowed; null (and a word why) when the custom App ID is not one. */
function installOpts(app, p) {
  const o = p.opts, c = idChoice(app, o);
  if (c?.custom && !customId(o.custom_id)) {
    if (!p.adv) { p.adv = true; render(); }
    toast("Type a custom App ID such as com.example.app.", true);
    return null;
  }
  return { processors: installSelection(p), remove_extensions: o.remove_extensions, increased_memory: o.increased_memory, icon: o.icon,
           main_profile: !!o.main_profile && !o.remove_extensions,
           keep_id: !!o.keep_id && !o.use_cert_id && !o.bundle_id,
           use_cert_id: !!o.use_cert_id, bundle_id: o.bundle_id, app_name: o.app_name, workspace_note: o.workspace_note,
           extended_virtual_addressing: !!o.extended_virtual_addressing, plugins: [...(o.plugins || [])],
           custom_version: o.custom_version || "",
           reuse_id: c?.custom ? "" : c?.id || "", custom_id: c?.custom ? o.custom_id.trim() : "",
           reuse_extensions: !!(o.reuse_extensions && extensionsToo(c, p)?.ok) };
}
function signerOptions(opts, signer) {
  return S.setup.enterprise.some((c) => c.serial === signer) ? opts : { ...opts, use_cert_id: false, bundle_id: "" };
}
function exactCertificate(signer) {
  const cert = S.setup.enterprise.find((c) => c.serial === signer);
  return !!cert?.app_id && !cert.app_id.endsWith("*");
}
function install() {
  const p = cur(), a = appOf(p.key), o = a && installOpts(a, p);
  if (!o) return;
  const { offer, v: version } = p;
  reviewInstall(a, o, async (signer) => {
    const signed = signerOptions(o, signer);
    if (signed.use_cert_id && !exactCertificate(signer)) {
      toast(t("Choose a certificate with an exact App ID."), true);
      return;
    }
    haptic();
    // 1.6.32: "Sign and install" opens the signing page (over this page, choices kept).
    // 1.6.34: this stage only signs and keeps the package; installing waits for the
    // page's own Install (the sheet's "Install now" or the foot's Install).
    signLog = { since: 0, lines: [], asked: 0 };
    signAsked = ""; signAskedFor = ""; signAutoLeft = "";
    push({ kind: "signing", name: a.name, app_name: p.opts.app_name || "", bundle_id: a.bundle_id || "",
           icon_url: a.icon_url || a.icon || "", icon: a.icon || "",
           version: p.opts.custom_version || a.versions[version]?.version || "" });
    const r = await act("install", { key: a.key, version, offer, name: a.name, signer, sign_only: true, ...signed });
    if (!r.ok) toast(r.message, true);
  });
}
/** With more than one way to sign (the Apple ID, enterprise certificates), Install asks which each time (owner,
 *  1.4.0, issue 41): the Apple ID first, with what it has left (App IDs, ones to reuse, apps on this device), then
 *  each certificate. One way: no question. */
function chooseSigner(app, then) {
  const all = signers();
  if (all.length < 2) return then(all[0] || "");
  loadAppIds(true);
  ask({ title: "Sign with", picks: all.map((s) => () => then(s)), html: () => signerRows(app) });
}
function signerRows(app) {
  const ids = S.app_ids, onDevice = (S.installed || []).filter((i) => !i.signer).length;
  const fact = (text, low) => `<span${low ? ' class="low"' : ""}>${esc(text)}</span>`;
  const apple = !S.setup.signed_in ? "" : `<button class="signer" onclick="picked(0)">${sq("person", COLOURS.brand)}<div class="grow">
      <div class="b ell">${t("Apple ID")}</div><div class="muted small ell">${esc(S.setup.email)}</div>
      <div class="facts2">${ids ? (ids.free ? fact(t("{0} of {1} App IDs left", ids.left, ids.max), !ids.left) : "")
        + fact(plural(idChoices(app).filter((c) => c.reused).length, "free App ID")) : fact(t("Loading your App IDs…"))}
        ${fact(freeTeam() ? t("{0} of 3 apps", onDevice) : plural(onDevice, "app"), freeTeam() && onDevice >= 3)}</div></div></button>`;
  const first = S.setup.signed_in ? 1 : 0;
  const certs = S.setup.enterprise.map((c, n) => {
    const apps = (S.installed || []).filter((i) => i.signer === c.serial).length;
    return `<button class="signer" onclick="picked(${n + first})">${sq("cert", COLOURS.purple)}<div class="grow">
      <div class="b ell" dir="auto">${esc(c.team_name)}</div><div class="muted small ell" dir="auto">${esc(c.name)}</div>
      <div class="facts2">${fact(t("until {0}", dateText(c.expires, true)), c.expires * 1000 - Date.now() < 7 * 86400000)}${fact(plural(apps, "app"))}</div></div></button>`;
  }).join("");
  return `<div class="signers">${apple}${certs ? `<div class="lab">${t("Certificates")}</div>${certs}` : ""}</div>`;
}
/** LiveContainer keeps the app in its own container: no App ID, no signing here. An app from one of your sources
 *  goes through LiveContainer's Sources (the source is given to it first when it does not list it). */
function installToLc() {
  const p = cur(), a = appOf(p.key);
  if (a) act("lc_install", { key: a.key, version: p.v, offer: p.offer, name: a.name }).then((r) => { if (!r.ok) toast(r.message, true); });
}

// ---------------------------------------------------------------- add IPA
/** Projects page (1.6.47): standalone tab mirroring LCSign's Projects library.
 *  Imported and downloaded IPAs stay in Documents/.baristore/projects/ with metadata,
 *  supporting multiple versions, search, top-left menu (Select / Reorder / Sort /
 *  Clear all), top-right + menu (System Files / Enter Link), and resumable Range downloads. */
function projPrefs() {
  return S?.projects_prefs || { order: [], sort: "default", group_same: false };
}
function projList() {
  return Array.isArray(S?.projects) ? S.projects : [];
}
function projDownloads() {
  return Array.isArray(S?.project_downloads) ? S.project_downloads : [];
}
function fmtBytes(n) {
  const v = Number(n) || 0;
  if (v <= 0) return "0 KB";
  if (v < 1024 * 1024) return Math.max(1, Math.round(v / 1024)) + " KB";
  return (v / (1024 * 1024)).toFixed(v < 10 * 1024 * 1024 ? 1 : 0) + " MB";
}
function orderedProjects(p, raw) {
  const list = (raw || projList()).slice();
  if (p?.reordering && Array.isArray(p.draftOrder)) {
    const byId = new Map(list.map((x) => [x.id, x]));
    const out = [];
    for (const id of p.draftOrder) if (byId.has(id)) { out.push(byId.get(id)); byId.delete(id); }
    for (const item of byId.values()) out.push(item);
    return out;
  }
  if ((projPrefs().sort || "default") === "name") {
    return list.sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")) || String(b.version || "").localeCompare(String(a.version || "")));
  }
  return list;
}
function filteredProjects(p, list) {
  const q = String(p?.q || "").trim().toLowerCase();
  if (!q) return list;
  return list.filter((x) => [x.name, x.bundle_id, x.version, x.filename].some((f) => String(f || "").toLowerCase().includes(q)));
}
function groupProjects(list) {
  const map = new Map(), groups = [];
  for (const item of list) {
    const k = String(item.bundle_id || "").toLowerCase() || ("id:" + item.id);
    if (!map.has(k)) { const g = { key: k, items: [] }; map.set(k, g); groups.push(g); }
    map.get(k).items.push(item);
  }
  return groups;
}
function projDownloadCard(d) {
  const got = Number(d.done ?? d.downloaded ?? 0) || 0;
  const pct = d.total > 0 ? Math.min(100, Math.floor(got * 100 / d.total)) : 0;
  const paused = d.status === "paused", failed = d.status === "error";
  const right = failed ? t("Failed") : paused ? t("Paused") : pct + "%";
  const sizeText = d.total > 0 ? `${fmtBytes(got)} / ${fmtBytes(d.total)}` : fmtBytes(got);
  const controls = failed
    ? `<button class="projdl-retry" data-id="${esc(d.id)}" onclick="projDownloadOp(this.dataset.id, 'resume')">${t("Try again")}</button>
       <button class="projdl-btn cancel" aria-label="${t("Remove")}" data-id="${esc(d.id)}" onclick="projDownloadOp(this.dataset.id, 'remove')">${ic("x")}</button>`
    : `<button class="projdl-btn pause" aria-label="${paused ? t("Resume") : t("Pause")}" data-id="${esc(d.id)}" onclick="projDownloadOp(this.dataset.id, '${paused ? "resume" : "pause"}')">${ic(paused ? "play" : "pause")}</button>
       <button class="projdl-btn cancel" aria-label="${t("Cancel")}" data-id="${esc(d.id)}" onclick="projDownloadOp(this.dataset.id, 'cancel')">${ic("x")}</button>`;
  return `<div class="projdl" data-dl="${esc(d.id)}">
    <div class="projdl-top"><div class="projdl-name ell" dir="ltr">${esc(d.filename || d.url)}</div><div class="projdl-pct">${esc(right)}</div></div>
    <div class="projdl-track${paused ? " paused" : failed ? " error" : ""}"><i style="width:${failed ? Math.max(pct, 100) : pct}%"></i></div>
    <div class="projdl-bot"><div class="projdl-size">${esc(sizeText)}</div>${controls}</div>
    ${d.note === "restarted" && !failed ? `<div class="projdl-note">${t("Server does not support resume; restarted from the beginning.")}</div>` : ""}
    ${failed && d.error ? `<div class="projdl-err">${esc(tr(d.error))}</div>` : ""}
  </div>`;
}
function projItemRow(item, p, opts = {}) {
  const selected = (p.selected || []).includes(item.id);
  const app = { name: item.name, icon_url: item.icon_url };
  if (p.selecting) {
    return `<div class="projcard"><button class="li projrow" data-id="${esc(item.id)}" data-name="${esc(item.name || item.filename)}" aria-pressed="${selected}" onclick="toggleProjSelect('${esc(item.id)}')">
      <span class="projchk${selected ? " on" : ""}" aria-hidden="true">${ic("check")}</span>
      ${iconHtml(app, "i44")}<div class="projmeta"><div class="projname ell" dir="auto">${esc(item.name)}</div>
      <div class="projbid ell" dir="ltr">${esc(item.bundle_id)}</div>
      <div class="projver ell">${ver(item.version || "—")}</div></div></button></div>`;
  }
  if (p.reordering) {
    const idx = opts.idx ?? 0, count = opts.count ?? 1;
    return `<div class="projcard" data-proj-id="${esc(item.id)}" onpointerdown="projDragStart(event, '${esc(item.id)}')">
      <div class="li projrow">
        <span class="grip" aria-hidden="true">${ic("grip")}</span>
        ${iconHtml(app, "i44")}<div class="projmeta"><div class="projname ell" dir="auto">${esc(item.name)}</div>
        <div class="projbid ell" dir="ltr">${esc(item.bundle_id)}</div>
        <div class="projver ell">${ver(item.version || "—")}</div></div>
        <div class="projmv">
          <button aria-label="${t("Move up")}" ${idx <= 0 ? "disabled" : ""} onclick="event.stopPropagation();moveProjItem('${esc(item.id)}', -1)">${ic("left")}</button>
          <button aria-label="${t("Move down")}" ${idx >= count - 1 ? "disabled" : ""} onclick="event.stopPropagation();moveProjItem('${esc(item.id)}', 1)">${ic("right")}</button>
        </div>
      </div></div>`;
  }
  return `<div class="projcard"><div class="swipe" data-proj-id="${esc(item.id)}">
    <div class="rowacts"><button class="del" data-id="${esc(item.id)}" data-name="${esc(item.name || item.filename)}" data-version="${esc(item.version || "")}" onclick="closeSwipe();confirmDeleteProject(this.dataset.id, this.dataset.name, this.dataset.version)">${t("Delete")}</button></div>
    <button class="li tap projrow" data-id="${esc(item.id)}" data-name="${esc(item.name || item.filename)}" data-version="${esc(item.version || "")}" onclick="openProject(this.dataset.id)">
      ${iconHtml(app, "i44")}<div class="projmeta"><div class="projname ell" dir="auto">${esc(item.name)}</div>
      <div class="projbid ell" dir="ltr">${esc(item.bundle_id)}</div>
      <div class="projver ell">${ver(item.version || "—")}</div></div>${chev()}</button></div></div>`;
}
function projGroupCard(group, p) {
  if (group.items.length === 1) return projItemRow(group.items[0], p);
  const head = group.items[0], expanded = !!(p.expanded && p.expanded[group.key]);
  const app = { name: head.name, icon_url: head.icon_url };
  const groupIds = group.items.map((x) => x.id).join(",");
  if (p.selecting) {
    const selSet = new Set(p.selected || []);
    const pickedCount = group.items.filter((x) => selSet.has(x.id)).length;
    const allOn = pickedCount === group.items.length;
    const partOn = pickedCount > 0 && !allOn;
    const stateAttr = allOn ? "true" : partOn ? "mixed" : "false";
    return `<div class="projcard">
      <div class="li projrow projgrp-selhead">
        <button class="projgrp-selbtn" data-group-key="${esc(group.key)}" data-group-name="${esc(head.name || head.bundle_id)}" data-group-ids="${esc(groupIds)}" aria-pressed="${stateAttr}" onclick="toggleProjSelectGroup(this.dataset.groupIds.split(',').filter(Boolean))">
          <span class="projchk${allOn ? " on" : partOn ? " part" : ""}" aria-hidden="true">${ic("check")}</span>
          ${iconHtml(app, "i44")}<div class="projmeta"><div class="projname ell" dir="auto">${esc(head.name)}</div>
          <div class="projbid ell" dir="ltr">${esc(head.bundle_id)}</div>
          <div class="projver ell">${ver(head.version || "—")}</div></div>
          <span class="projbadge">${t("{0} versions", group.items.length)}</span>
        </button>
        <button class="projgrp-tog" aria-expanded="${expanded}" aria-label="${esc(t("{0} versions", group.items.length))}" data-group-key="${esc(group.key)}" onclick="toggleProjGroupOpen('${esc(group.key)}')">${ic("right", "chev turn" + (expanded ? " on" : ""))}</button>
      </div>
      ${expanded ? `<div class="projgrp-kids">${group.items.map((item) => {
        const on = selSet.has(item.id);
        return `<button class="li projgrp-kid projgrp-kid-sel" data-id="${esc(item.id)}" data-name="${esc(item.name || item.filename)}" data-version="${esc(item.version || "")}" aria-pressed="${on}" onclick="toggleProjSelect('${esc(item.id)}')">
          <span class="projchk${on ? " on" : ""}" aria-hidden="true">${ic("check")}</span>
          <div class="grow"><div class="b small">${ver(item.version || "—")} · ${esc(fmtBytes(item.size))}</div>
          <div class="muted small ell" dir="ltr">${esc(item.filename)}</div></div></button>`;
      }).join("")}</div>` : ""}
    </div>`;
  }
  return `<div class="projcard">
    <div class="swipe" data-proj-id="grp:${esc(group.key)}">
      <div class="rowacts"><button class="del" data-group-key="${esc(group.key)}" data-group-name="${esc(head.name || head.bundle_id)}" data-group-ids="${esc(groupIds)}" onclick="closeSwipe();confirmDeleteProjectGroup(this.dataset.groupKey, this.dataset.groupName, this.dataset.groupIds.split(',').filter(Boolean))">${t("Delete")}</button></div>
      <button class="li tap projrow" aria-expanded="${expanded}" data-group-key="${esc(group.key)}" data-group-name="${esc(head.name || head.bundle_id)}" data-group-ids="${esc(groupIds)}" onclick="toggleProjGroupOpen('${esc(group.key)}')">
        ${iconHtml(app, "i44")}<div class="projmeta"><div class="projname ell" dir="auto">${esc(head.name)}</div>
        <div class="projbid ell" dir="ltr">${esc(head.bundle_id)}</div>
        <div class="projver ell">${ver(head.version || "—")}</div></div>
        <span class="projbadge">${t("{0} versions", group.items.length)}</span>${ic("right", "chev turn" + (expanded ? " on" : ""))}</button>
    </div>
    ${expanded ? `<div class="projgrp-kids">${group.items.map((item) => `<div class="swipe projkid-swipe" data-proj-id="kid:${esc(item.id)}">
      <div class="rowacts"><button class="del" data-id="${esc(item.id)}" data-name="${esc(item.name || item.filename)}" data-version="${esc(item.version || "")}" onclick="closeSwipe();confirmDeleteProject(this.dataset.id, this.dataset.name, this.dataset.version)">${t("Delete")}</button></div>
      <button class="li tap projgrp-kid" data-id="${esc(item.id)}" data-name="${esc(item.name || item.filename)}" data-version="${esc(item.version || "")}" onclick="openProject('${esc(item.id)}')">
        <div class="grow"><div class="b small">${ver(item.version || "—")} · ${esc(fmtBytes(item.size))}</div>
        <div class="muted small ell" dir="ltr">${esc(item.filename)}</div></div>${chev()}</button></div>`).join("")}</div>` : ""}
  </div>`;
}
VIEWS.home_projects = (p) => {
  const all = orderedProjects(p), dls = projDownloads(), shown = filteredProjects(p, all);
  const grouped = !p.reordering && !!projPrefs().group_same;
  const total = all.length;
  const allIds = new Set(all.map((x) => x.id));
  const selCount = (p.selected || []).filter((id) => allIds.has(id)).length;
  const allSelected = total > 0 && selCount === total;
  barHtml = p.selecting
    ? `<div class="projbar projbar-float"><button class="proj-act" onclick="exitProjSelect()">${t("Cancel")}</button><h1>${esc(t("{0} selected", selCount))}</h1>
       <button class="proj-act" onclick="toggleProjSelectAll()">${allSelected ? t("Deselect all") : t("Select all")}</button></div>`
    : p.reordering
    ? `<div class="projbar projbar-float"><button class="proj-act" onclick="exitProjReorder(false)">${t("Cancel")}</button><h1>${t("Reorder")}</h1>
       <button class="proj-act" onclick="exitProjReorder(true)">${t("Done")}</button></div>`
    : `<div class="projbar projbar-float projbar-home"><button class="circ" aria-label="${t("More")}" onclick="openProjMoreMenu(this)">${ic("dots")}</button>
       <h1>${t("Projects")}</h1>
       <div class="proj-end"><button class="proj-sel" ${total ? "" : "disabled"} onclick="projMenuPick('select')">${t("Select")}</button>
       <button class="circ" aria-label="${t("Add IPA")}" onclick="openProjAddMenu(this)">${ic("plus")}</button></div></div>`;
  const search = total || p.q ? `<div class="projsearch">${ic("search")}<input id="projq" type="search" autocomplete="off" spellcheck="false"
    placeholder="${t("Search projects")}" value="${esc(p.q || "")}" oninput="setProjQuery(this.value)">
    ${p.q ? `<button class="clearbtn" aria-label="${t("Clear")}" onclick="setProjQuery('')">${ic("x")}</button>` : ""}</div>` : "";
  const dlBlock = dls.length ? `<div class="projdls">${dls.map(projDownloadCard).join("")}</div>` : "";
  let body = "";
  if (!total && !dls.length) {
    body = `<div class="proj-empty"><div class="glyph">${ic("cube")}</div><h3>${t("No projects yet")}</h3>
      <p>${t("Tap + to import an IPA file or download from a link.")}</p></div>`;
  } else if (!shown.length && total) {
    body = `<div class="proj-empty"><div class="glyph">${ic("search")}</div><h3>${t("No matching projects")}</h3>
      <p>${t("Try another name, Bundle ID, or version.")}</p></div>`;
  } else if (shown.length) {
    const listHtml = grouped
      ? groupProjects(shown).map((g) => projGroupCard(g, p)).join("")
      : shown.map((item, idx) => projItemRow(item, p, { idx, count: shown.length })).join("");
    body = `<div class="projlist${p.reordering ? " proj-reorder-list" : ""}${p.selecting ? " proj-sel-list" : ""}">${listHtml}</div>`;
  }
  const selectBar = p.selecting ? `<div class="projselectbar"><div class="grow">${esc(t("{0} selected", selCount))}</div>
    <button class="btn bad" ${selCount ? "" : "disabled"} onclick="confirmDeleteSelectedProjects()">${t("Delete")}</button></div>` : "";
  return `<div class="projbar-gap"></div>` + search + dlBlock + body + selectBar;
};
VIEWS.addipa = (p) => VIEWS.home_projects(p);
function openProjAddMenu(anchor) {
  haptic();
  const r = anchor.getBoundingClientRect();
  menu = { kind: "proj-add", id: "proj-add-" + Date.now(), rect: { left: r.left, top: r.top, width: r.width, height: r.height } };
  renderOverlay();
}
function openProjMoreMenu(anchor) {
  haptic();
  const r = anchor.getBoundingClientRect();
  menu = { kind: "proj-more", id: "proj-more-" + Date.now(), sortOpen: false, rect: { left: r.left, top: r.top, width: r.width, height: r.height } };
  renderOverlay();
}
function projMenuPick(what) {
  closeMenu();
  if (what === "file") { pickIpa(); return; }
  if (what === "link") { openProjLinkModal(); return; }
  const p = cur();
  if (typeof closeSwipe === "function") closeSwipe();
  if (what === "select") { p.selecting = true; p.reordering = false; p.selected = []; render(); return; }
  if (what === "reorder") { p.reordering = true; p.selecting = false; p.draftOrder = projList().map((x) => x.id); render(); return; }
  if (what === "clear") { confirmClearAllProjects(); return; }
}
function toggleProjSortSub() {
  if (!menu || menu.kind !== "proj-more") return;
  menu.sortOpen = !menu.sortOpen;
  renderOverlay();
}
async function setProjSort(sort) {
  closeMenu();
  const r = await act("projects_prefs", { sort });
  if (!r.ok) toast(r.message, true);
}
async function toggleProjGroup() {
  const next = !projPrefs().group_same;
  closeMenu();
  const r = await act("projects_prefs", { group_same: next });
  if (!r.ok) toast(r.message, true);
}
function setProjQuery(q) {
  cur().q = q;
  render();
}
function toggleProjGroupOpen(key) {
  if (typeof closeSwipe === "function") closeSwipe();
  const p = cur();
  p.expanded ||= {};
  p.expanded[key] = !p.expanded[key];
  render();
}
function openProject(id) {
  if (typeof closeSwipe === "function") closeSwipe();
  const item = projList().find((x) => x.id === id);
  if (!item) return;
  push({ kind: "local", ipa: item });
}
function toggleProjSelect(id) {
  const p = cur();
  p.selected ||= [];
  const i = p.selected.indexOf(id);
  if (i >= 0) p.selected.splice(i, 1); else p.selected.push(id);
  render();
}
function toggleProjSelectGroup(ids) {
  const p = cur();
  const list = Array.isArray(ids) ? ids.filter(Boolean) : [];
  if (!list.length) return;
  p.selected ||= [];
  const set = new Set(p.selected);
  const allOn = list.every((id) => set.has(id));
  if (allOn) {
    const drop = new Set(list);
    p.selected = p.selected.filter((id) => !drop.has(id));
  } else {
    for (const id of list) if (!set.has(id)) { set.add(id); p.selected.push(id); }
  }
  render();
}
function toggleProjSelectAll() {
  const p = cur(), ids = projList().map((x) => x.id);
  const allIds = new Set(ids);
  const curCount = (p.selected || []).filter((id) => allIds.has(id)).length;
  p.selected = curCount === ids.length ? [] : ids;
  render();
}
function exitProjSelect() {
  const p = cur();
  p.selecting = false; p.selected = [];
  render();
}
function moveProjItem(id, delta) {
  const p = cur();
  p.draftOrder ||= projList().map((x) => x.id);
  const i = p.draftOrder.indexOf(id), j = i + delta;
  if (i < 0 || j < 0 || j >= p.draftOrder.length) return;
  const arr = p.draftOrder.slice();
  [arr[i], arr[j]] = [arr[j], arr[i]];
  p.draftOrder = arr;
  render();
}
let projDrag = null;
function projDragStart(e, id) {
  if (e.target.closest("button")) return;
  const p = cur();
  if (!p?.reordering) return;
  projDrag = { id, y: e.clientY };
  const card = e.currentTarget;
  card.classList.add("dragging");
  const move = (ev) => {
    if (!projDrag) return;
    const els = [...document.querySelectorAll(".proj-reorder-list .projcard")];
    const target = els.find((el) => {
      const r = el.getBoundingClientRect();
      return ev.clientY >= r.top && ev.clientY <= r.bottom;
    });
    const tid = target?.dataset.projId;
    if (tid && tid !== projDrag.id) {
      const arr = (p.draftOrder || projList().map((x) => x.id)).slice();
      const a = arr.indexOf(projDrag.id), b = arr.indexOf(tid);
      if (a >= 0 && b >= 0) {
        arr.splice(a, 1);
        arr.splice(b, 0, projDrag.id);
        p.draftOrder = arr;
        render();
      }
    }
  };
  const up = () => {
    projDrag = null;
    document.querySelectorAll(".proj-reorder-list .projcard.dragging").forEach((el) => el.classList.remove("dragging"));
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    window.removeEventListener("pointercancel", up);
  };
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
}
async function exitProjReorder(save) {
  const p = cur(), order = p.draftOrder;
  p.reordering = false; delete p.draftOrder;
  if (save && Array.isArray(order)) {
    const r = await act("projects_reorder", { order });
    if (!r.ok) toast(r.message, true);
  }
  render();
}
function confirmDeleteProject(id, name, version = "") {
  if (typeof closeSwipe === "function") closeSwipe();
  const msg = version
    ? t("Delete {0} ({1}) and its saved IPA file from Projects? This cannot be undone. Installed apps and signed packages stay untouched.", name, version)
    : t("Delete {0} and its saved IPA file from Projects? Installed apps and signed packages stay untouched.", name);
  ask({ title: t("Delete project?"), message: msg,
    ok: "Delete", danger: true, run: async () => {
      const r = await act("project_remove", { id });
      if (!r.ok) toast(r.message, true);
    } });
}
function confirmDeleteProjectGroup(key, name, ids) {
  if (typeof closeSwipe === "function") closeSwipe();
  const list = Array.isArray(ids) ? ids.filter(Boolean) : [];
  if (!list.length) return;
  ask({ title: t("Delete all {1} versions of {0}?", name, list.length),
    message: t("Delete all {1} saved IPA files for {0} from Projects? This cannot be undone. Installed apps and signed packages stay untouched.", name, list.length),
    ok: "Delete", danger: true, run: async () => {
      const r = await act("project_remove", { ids: list });
      if (!r.ok) { toast(r.message, true); return; }
      const p = cur();
      if (p?.expanded && key) delete p.expanded[key];
      render();
    } });
}
function confirmDeleteSelectedProjects() {
  const p = cur();
  const liveIds = new Set(projList().map((x) => x.id));
  const ids = (p.selected || []).filter((id) => liveIds.has(id));
  if (!ids.length) return;
  ask({ title: t("Delete selected projects?"), message: t("Delete {0} saved IPA files from Projects? Installed apps and signed packages stay untouched.", ids.length),
    ok: "Delete", danger: true, run: async () => {
      const r = await act("project_remove", { ids });
      if (!r.ok) { toast(r.message, true); return; }
      if (p.expanded) {
        const drop = new Set(ids);
        const counts = {};
        for (const item of projList()) {
          if (drop.has(item.id)) continue;
          const k = String(item.bundle_id || "").toLowerCase() || ("id:" + item.id);
          counts[k] = (counts[k] || 0) + 1;
        }
        for (const k of Object.keys(p.expanded)) {
          if ((counts[k] || 0) < 2) delete p.expanded[k];
        }
      }
      p.selecting = false; p.selected = [];
      render();
    } });
}
function confirmClearAllProjects() {
  ask({ title: t("Clear all projects?"), message: t("This deletes every saved IPA file in Projects. Installed apps and signed packages stay untouched."),
    ok: "Clear all", danger: true, run: async () => {
      const r = await act("projects_clear");
      if (!r.ok) toast(r.message, true);
      else { cur().selecting = false; cur().selected = []; render(); }
    } });
}
function normalizeOpenLink(raw) {
  let v = String(raw || "").trim();
  if (!v) return "";
  if (/^(javascript|file|data|vbscript):/i.test(v)) return "";
  if (!/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(v)) {
    if (/^(\d{1,3}(\.\d{1,3}){3}|localhost|[^/\s]+\.local|\[[^\]]+\])(:\d+)?([/?#]|$)/i.test(v) || /^[^/\s]+:\d+([/?#]|$)/.test(v)) {
      v = "http://" + v;
    } else {
      v = "https://" + v;
    }
  }
  try {
    const u = new URL(v);
    if (u.protocol !== "http:" && u.protocol !== "https:") return "";
    if (!u.hostname) return "";
    return u.toString();
  } catch (e) { return ""; }
}
function isIpaLink(url) {
  try {
    const u = new URL(url);
    return /\.ipa$/i.test(u.pathname) || /\.ipa([&#]|$)/i.test(u.search);
  } catch (e) { return false; }
}
function openProjLinkModal(initial = "", err = "") {
  let url = initial;
  ask({ title: t("Open Link"),
    message: err || t("IPA links are downloaded and imported into Projects. Other links open in your browser."),
    pill: true,
    html: `<input class="field" id="projlink" type="url" dir="ltr" autocomplete="off" spellcheck="false" autocapitalize="none"
      placeholder="https:// / http:// / 192.168.x.x" value="${esc(initial)}"
      onkeydown="if(event.key==='Enter'){event.preventDefault();confirmed();}">`,
    ok: "Open",
    check: () => {
      const normalized = normalizeOpenLink($("#projlink")?.value || "");
      if (!normalized) {
        toast(t("Enter a valid http://, https://, or local address."), true);
        $("#projlink")?.focus();
        return false;
      }
      url = normalized;
      return true;
    },
    run: async () => {
      if (isIpaLink(url)) { await startProjectDownload(url); }
      else { const r = await act("open_link", { url }, false); if (!r.ok) toast(r.message, true); }
    } });
}
async function startProjectDownload(url) {
  url = (url || "").trim();
  if (!url) return;
  haptic();
  const r = await act("project_download", { url });
  if (!r.ok) toast(r.message, true);
  poll();
}
async function projDownloadOp(id, op) {
  const r = await act("project_download_control", { id, op });
  if (!r.ok) toast(r.message, true);
}
/** Legacy task-based fetch kept for deep-link compatibility. */
async function fetchIpa(url) {
  url = (url || "").trim();
  if (!url) return;
  haptic();
  const r = await act("ipa_fetch", { url });
  if (!r.ok) toast(r.message, true);
  poll();
}
function ipaFromLink(url) {
  linkTo("projects", []);
  startProjectDownload(url);
}
let addedShown = 0;
function checkAdded() {
  const task = S?.task, a = S?.added;
  if (!task?.done || task.error || task.action !== "ipa_fetch" || !a || a.id === addedShown) return;
  addedShown = a.id;
  act("dismiss");
  prependImportedProjects([a]);
  if (tab !== "projects") tab = "projects";
  render();
  toast(t("Imported {0}", a.name || a.filename || "IPA"));
  poll();
}
function prependImportedProjects(entries) {
  if (!S || !entries.length) return;
  const curList = Array.isArray(S.projects) ? S.projects : [];
  const seen = new Set(entries.map((x) => x.id).filter(Boolean));
  S.projects = [...entries.filter((x) => x && x.id), ...curList.filter((x) => !seen.has(x.id))];
}
function importSummaryToast(imported, failed) {
  if (!imported.length && !failed.length) return;
  const brief = failed.slice(0, 2).map((f) => `${f.name}: ${tr(f.error || "Sending failed.")}`).join("; ");
  if (failed.length && !imported.length) {
    if (failed.length === 1) toast(tr(failed[0].error || "Sending failed."), true);
    else toast(t("Failed to import {0} IPAs: {1}", failed.length, brief), true);
    return;
  }
  if (failed.length) {
    toast(t("Imported {0}, failed {1}: {2}", imported.length, failed.length, brief), true);
    return;
  }
  if (imported.length === 1) {
    toast(t("Imported {0}", imported[0].name || imported[0].filename || "IPA"));
    return;
  }
  toast(t("Imported {0} IPAs", imported.length));
}
/** Files' picker. Its input stays in the page until it answers: iOS can drop a detached one, and its change event
 *  with it, while it copies a big file out of Files. The square says what is going on meanwhile. */
function pickIpa() {
  let input = null;
  const waiting = () => adding?.kind === "picking" && adding.input === input;
  input = pickFile(".ipa,application/octet-stream", (files) => { if (waiting()) uploadIpas(files); }, "files", true);
  input.addEventListener("change", () => { if ((!input.files || !input.files.length) && waiting()) { adding = null; renderOverlay(); } });
  input.addEventListener("cancel", () => { if (waiting()) { adding = null; renderOverlay(); } });
  adding = { kind: "picking", input };
  renderOverlay();
}
/** Sends one or more selected files sequentially to BariStore's Projects library.
 *  Partial failures do not abort the batch. Always stays on Projects and refreshes. */
function uploadIpa(file) {
  return file ? uploadIpas([file]) : Promise.resolve({ imported: [], failed: [] });
}
async function uploadIpas(fileList) {
  const files = Array.from(fileList || []).filter(Boolean);
  if (!files.length) { adding = null; renderOverlay(); return { imported: [], failed: [] }; }
  const batch = { canceled: false };
  const imported = [], failed = [];
  for (let i = 0; i < files.length; i++) {
    if (batch.canceled) break;
    const file = files[i];
    const r = file.size >= 512 * 1024 * 1024
      ? await sendOneIpaParts(file, i + 1, files.length, batch)
      : await sendOneIpaXhr(file, i + 1, files.length, batch);
    if (r?.canceled || batch.canceled) break;
    if (r?.ok) imported.push(r);
    else failed.push({ name: file.name || "IPA", error: r?.message || "Sending failed." });
  }
  if (adding?.batch === batch) {
    adding = null;
    renderOverlay();
  }
  if (imported.length) {
    prependImportedProjects(imported);
    if (tab !== "projects") tab = "projects";
    render();
    await poll();
  }
  if (!batch.canceled || imported.length) importSummaryToast(imported, batch.canceled ? [] : failed);
  return { imported, failed, canceled: batch.canceled };
}
function sendOneIpaXhr(file, batchIndex, batchTotal, batch) {
  return new Promise((resolve) => {
    const xhr = new XMLHttpRequest();
    const a = adding = { kind: "upload", name: file.name, size: file.size, sent: 0, reading: false, started: Date.now(), xhr, batch, batchIndex, batchTotal };
    renderOverlay();
    const mine = () => adding === a && !batch.canceled;
    xhr.upload.onprogress = (e) => { if (mine()) { a.sent = e.loaded; renderOverlay(); } };
    xhr.upload.onload = () => { if (mine()) { a.reading = true; renderOverlay(); } };
    xhr.onload = () => {
      if (batch.canceled) { resolve({ ok: false, canceled: true }); return; }
      let r = {};
      try { r = JSON.parse(xhr.responseText); } catch (e) { r = { ok: false, message: "BariStore did not answer." }; }
      resolve(r);
    };
    xhr.onerror = () => resolve(batch.canceled ? { ok: false, canceled: true } : { ok: false, message: "Sending failed." });
    xhr.onabort = () => resolve({ ok: false, canceled: true });
    xhr.open("POST", T + "/api/upload?name=" + encodeURIComponent(file.name || ""));
    xhr.send(file);
  });
}
async function sendOneIpaParts(file, batchIndex, batchTotal, batch) {
  const id = [...crypto.getRandomValues(new Uint8Array(16))].map(v=>v.toString(16).padStart(2,"0")).join("");
  const base = T + "/api/part?id=" + id + "&name=" + encodeURIComponent(file.name || ""), ctl = new AbortController();
  const a = adding = {kind:"upload", name:file.name, size:file.size, sent:0, reading:false, started:Date.now(), xhr:ctl, batch, batchIndex, batchTotal};
  renderOverlay();
  try {
    let r;
    while (a.sent < file.size) {
      if (batch.canceled) return { ok: false, canceled: true };
      const end = Math.min(a.sent+16*1024*1024,file.size);
      const response = await fetch(base+"&total="+file.size+"&offset="+a.sent,
        {method:"POST",body:file.slice(a.sent,end),signal:ctl.signal});
      r = await response.json();
      if (!r.ok || (end<file.size && r.next!==end)) throw Error(r.message || t("Sending failed."));
      if (adding!==a || batch.canceled) return { ok: false, canceled: true };
      a.sent=end; renderOverlay();
    }
    if (!r.path) throw Error(t("Sending failed."));
    return r;
  } catch(e) {
    fetch(base+"&cancel=1",{method:"POST",body:""}).catch(()=>{});
    if (batch.canceled) return { ok: false, canceled: true };
    return { ok: false, message: e.message || t("Sending failed.") };
  }
}
function cancelUpload() {
  const curAdding = adding;
  if (curAdding?.batch) curAdding.batch.canceled = true;
  adding = null;
  renderOverlay();
  curAdding?.xhr?.abort();
}
OPEN.local = (p) => {
  p.opts = freshOpts();
  p.info = { state: "ok", ...p.ipa.info };
  copyDefaults(p.ipa, p);
  loadAppIds(true);
};
VIEWS.local = (p) => {
  const ipa = p.ipa, app = { name: ipa.name, icon_url: ipa.icon_url, bundle_id: ipa.bundle_id };
  const info = p.info;
  return installBar(app, p, ipa.version) + installHead({ ...ipa, ...app }, p, { title: ipa.name, sub: installBundleId(p), version: ipa.version, lc: "installLocalToLc()" })
    + `<div class="facts">${versionFact(currentInstallVersion(p) || ipa.version || "—")}${factBox(t("Size"), Math.round(ipa.size / 1e6) + " MB")}
      ${factBox(t("Extensions"), info?.extensions ? String(info.extensions) : t("None"))}</div>`
    + advanced(ipa, p);
};
function installLocal() {
  const p = cur(), ipa = p.ipa, o = installOpts(ipa, p);
  if (!o) return;
  reviewInstall(ipa, o, async (signer) => {
    const signed = signerOptions(o, signer);
    if (signed.use_cert_id && !exactCertificate(signer)) {
      toast(t("Choose a certificate with an exact App ID."), true);
      return;
    }
    haptic();
    taskIpa = { name: ipa.name, icon_url: ipa.icon_url, action: "install_local" };
    signLog = { since: 0, lines: [], asked: 0 };
    signAsked = ""; signAskedFor = ""; signAutoLeft = "";
    push({ kind: "signing", name: ipa.name, app_name: p.opts.app_name || "", bundle_id: ipa.bundle_id || "",
           icon_url: ipa.icon_url || "", icon: "", version: p.opts.custom_version || ipa.version || "" });
    const r = await act("install_local", { path: ipa.path, name: ipa.name, url: ipa.url || "", signer, sign_only: true, ...signed });
    if (!r.ok) toast(r.message, true);
  });
}
/** BariStore hands the IPA to LiveContainer from its own address and waits until it has it all. */
function installLocalToLc() {
  const ipa = cur().ipa;
  taskIpa = { name: ipa.name, icon_url: ipa.icon_url, action: "lc_install_local" };
  actWithPip("lc", "lc_install_local", { path: ipa.path, name: ipa.name });
}

// ---------------------------------------------------------------- news
/** News: what the sources post (AltStore's and SideStore's News), newest first; BariStore's own source too (owner,
 *  1.4.3: BariStore's announcements). Opened from Featured's top (owner, 1.4.0-alpha.2: off the tab bar). A source chosen at the
 *  top shows its own. What was seen is kept on the device: a dot on Featured's button says there is news not seen
 *  yet. */
let newsFilter = "";
const seenNews = new Set((() => { try { return JSON.parse(localStorage.getItem("seen-news") || "[]"); } catch (e) { return []; } })());
/** A story in the page's language, where its source gives it so (BariStore's does). */
function told(n) {
  const l = n?.localized?.[LANG_CODE];
  return l?.title ? { ...n, title: l.title, caption: l.caption || n.caption } : n;
}
/** The news of the sources whose news is on (a source's news turned off keeps the source and its apps). */
function shownNews() {
  const off = new Set(S?.settings?.news_off || []);
  return (C.news || []).filter((n) => !off.has(n.source_url)).map(told);
}
const unseenNews = () => shownNews().some((n) => !seenNews.has(n.id + "|" + n.source_url));
function markNewsSeen() {
  if (!unseenNews()) return;
  for (const n of shownNews()) seenNews.add(n.id + "|" + n.source_url);
  try { localStorage.setItem("seen-news", JSON.stringify([...seenNews].slice(-600))); } catch (e) {}
}
const newsDate = (d) => { const ms = Date.parse(d); return ms ? dateText(ms / 1000, new Date(ms).getFullYear() !== new Date().getFullYear()) : ""; };
const newsTint = (n) => /^[0-9a-f]{6}$/i.test(n.tint || "") ? "#" + n.tint : "#5B6478";
/** The apps a news item is about (their bundle identifiers: an AltSource's appID, and more in BariStore's), those in
 *  the catalog. (`app`: news kept by 1.4.3-alpha.1.) */
let appsSeen = null, appsById = new Map();
function newsApps(n) {
  if (appsSeen !== C.apps) {
    appsSeen = C.apps;
    appsById = new Map();
    for (const a of C.apps) if (!appsById.has(a.bundle_id)) appsById.set(a.bundle_id, a);
  }
  return (n.apps || []).map((id) => appsById.get(id)).filter(Boolean);
}
/** A news item's picture; its app's icon is not one (sources often give it): the row shows that icon anyway. */
const newsPic = (n) => n.image && !newsApps(n).some((a) => (a.icon || a.icon_url) === n.image) ? n.image : "";
function newsSource(n) {
  return `<div class="srcl"><i style="background:${newsTint(n)}"></i><span class="ell" dir="auto">${esc(n.source)}</span>${n.date ? `<span>· ${esc(newsDate(n.date))}</span>` : ""}</div>`;
}
/** A news item opens its own page here (owner, 1.4.0-alpha.2: it opened its link, which was often another page or
 *  none that worked, or its app's page): its picture, all of its text, its app, and its link to open in Safari. */
function openNews(i) {
  const n = newsList()[i];
  if (n) push({ kind: "story", id: n.id, src: n.source_url });
}
const storyOf = (p) => told((C.news || []).find((n) => n.id === p.id && n.source_url === p.src));
/** A link worth offering: http(s) to a named host. */
function storyLink(n) {
  try {
    const u = new URL(n.url);
    return /^https?:$/.test(u.protocol) && u.hostname.includes(".") ? u : null;
  } catch (e) { return null; }
}
VIEWS.story = (p) => {
  const n = storyOf(p);
  if (!n) return navBar() + `<div class="empty" style="padding-top:20vh">${S.refreshing ? t("Loading sources…") : t("This story is no longer in your sources.")}</div>`;
  const apps = newsApps(n), link = storyLink(n), picture = newsPic(n);
  return navBar(`<span class="ell" dir="auto">${esc(n.title)}</span>`)
    + `<article class="story">${picture ? `<div class="pic loading">${pic(shotUrl(picture, 1100), true)}</div>` : ""}
      ${newsSource(n)}<h1 dir="auto">${esc(n.title)}</h1>${n.caption ? `<p dir="auto">${esc(plain(n.caption))}</p>` : ""}</article>`
    + (apps.length ? `<div class="card" style="margin-top:18px">${apps.map((app) => `<button class="lock" data-key="${esc(app.key)}" onclick="openApp(this.dataset.key)">${iconHtml(app, "i44")}
        <div class="grow"><div class="nm ell" dir="auto">${esc(app.name)}</div><div class="ds ell" dir="auto">${esc(app.developer || shortText(app))}</div></div>
        ${appMark(app)}</button>`).join("")}</div>` : "")
    + (link ? `<div class="btns"><button class="btn sec" onclick="openStoryLink()">${ic("share")}<span class="ell">${t("Open in Safari")}</span></button>
        <div class="foot center" style="padding:0" dir="ltr">${esc(link.hostname.replace(/^www\./, ""))}</div></div>` : "");
};
function openStoryLink() {
  const link = storyLink(storyOf(cur()) || {});
  if (link) openOut(link.href);
}
function newsList() { return shownNews().filter((n) => !newsFilter || n.source_url === newsFilter); }
OPEN.news = (p) => {
  newsFilter = "";
  const first = shownNews()[0];
  const key = first && first.id + "|" + first.source_url;
  p.feature = key && !seenNews.has(key) ? key : null;
  markNewsSeen();
};
VIEWS.news = (p) => {
  const all = shownNews(), list = newsList();
  const sources = [...new Map(all.map((n) => [n.source_url, n.source])).entries()];
  const head = pageHtml(t("News"), "", `<button class="circ" onclick="push({kind:'newssources'})" aria-label="${t("News sources")}">${ic("layers")}</button>`);
  if (!all.length) {
    if (moduleNews()) return head + moduleNews();
    return head + `<div class="empty" style="padding-top:16vh">${S.refreshing ? t("Loading sources…") : (C.news || []).length
      ? t("News is off for every source that posts it.") : t("No news yet. Sources that post news show it here.")}</div>`;
  }
  const chips = sources.length > 1 ? `<div class="chiprow"><button class="${newsFilter ? "" : "on"}" onclick="newsFilter='';cur().shown=BATCH;render()">${t("All")}</button>
    ${sources.map(([url, name]) => `<button class="${newsFilter === url ? "on" : ""}" data-url="${esc(url)}" onclick="newsFilter=this.dataset.url;cur().shown=BATCH;render()" dir="auto">${esc(name)}</button>`).join("")}</div>` : "";
  // The newest story, large when it has a picture (owner, 1.4.3: the first one with a picture, an old one, stood large
  // over the newer ones).
  const first = list.length && p.feature === list[0].id + "|" + list[0].source_url && newsPic(list[0]) ? 0 : -1;
  const card = first < 0 ? "" : (() => {
    const n = list[first];
    return `<button class="ncard" onclick="openNews(${first})"><div class="pic loading">${pic(shotUrl(newsPic(n), 1100), true)}</div>
      <div class="body">${newsSource(n)}<h3 dir="auto">${esc(n.title)}</h3>${n.caption ? `<p dir="auto">${esc(plain(n.caption))}</p>` : ""}</div></button>`;
  })();
  const rows = list.map((n, i) => ({ n, i })).filter(({ i }) => i !== first);
  return head + moduleNews() + chips + card + (rows.length ? `<div class="card">${batched(rows, p, ({ n, i }) => {
    const app = newsApps(n)[0];
    // Its picture over its colour and its app's icon (or a page), which show when the picture fails.
    const th = `<div class="th" style="background:${newsTint(n)}">${app ? iconHtml(app, "i44") : ic("news")}${newsPic(n) ? pic(iconUrl(newsPic(n))) : ""}</div>`;
    return `<button class="nrow" onclick="openNews(${i})">${th}<div class="grow">${newsSource(n)}<h4 dir="auto">${esc(n.title)}</h4>
      ${n.caption ? `<p dir="auto">${esc(plain(n.caption))}</p>` : ""}</div></button>`;
  })}</div>` : "");
};
/** News › its sources: each source that posts news, with a switch for its news; the sources themselves are the
 *  store's (Featured's), added and removed there. */
VIEWS.newssources = () => {
  const by = new Map();
  for (const n of C.news || []) {
    const c = by.get(n.source_url) || { name: n.source, tint: newsTint(n), count: 0 };
    c.count++;
    by.set(n.source_url, c);
  }
  const off = new Set(S.settings.news_off || []);
  const rows = [...by].map(([url, c]) => `<div class="li">${sq("news", c.tint)}
      <div class="grow"><div class="ell" dir="auto">${esc(c.name)}</div><div class="muted small">${plural(c.count, "story", "stories")}</div></div>
      <label class="switch"><input type="checkbox" switch data-url="${esc(url)}" ${off.has(url) ? "" : "checked"}
        onchange="newsOn(this.dataset.url, this.checked)"><span></span></label></div>`).join("");
  return pageHtml(t("News sources"), `<p class="foot" style="padding-top:0">${t("A source turned off here stays in the store with its apps; only its news is hidden.")}</p>
    <div class="card ics">${rows || `<div class="empty">${S.refreshing ? t("Loading sources…") : t("No source posts news.")}</div>`}</div>
    <div class="card ics">${navRow("push({kind:'sources'})", sq("layers", COLOURS.yellow), t("Sources"), String(C.sources.filter((s) => !s.off).length))}</div>`);
};
function newsOn(url, on) {
  const off = (S.settings.news_off || []).filter((u) => u !== url);
  if (!on) off.push(url);
  if (newsFilter === url) newsFilter = "";
  saveSettings({ news_off: off });
}
