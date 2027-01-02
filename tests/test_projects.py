"""Tests for 1.6.47: standalone Projects tab/library (persistent storage,
multi-version coexistence, ordering/sorting/grouping prefs, single/batch/clear
isolation from signed/ and installed records, Range-resumable download queue),
UI structure (Featured duplicate button removed, + menu has only System Files
and Enter Link, ... menu has 4 items with inline Sort submenu, Open Link modal
validation), auto-return after install completion on the signing page, and
Chinese log mappings in dialogs.js."""

import json
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib

from tests import helpers  # sets BARISTORE_HOME

from baristore import links, projects, state, web

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "baristore", "page")


def read_page(name):
    with open(os.path.join(PAGE, name), encoding="utf-8") as f:
        return f.read()


def _make_test_icon_png(size=16, rgba=(0x2F, 0x7C, 0xF6, 0xFF)):
    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )
    row = b"\x00" + bytes(rgba) * size
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(row * size))
        + chunk(b"IEND", b"")
    )


def make_test_ipa(path, name="Demo", bundle_id="com.example.demo", version="1.0.0"):
    plist = plistlib.dumps({
        "CFBundleName": name,
        "CFBundleDisplayName": name,
        "CFBundleIdentifier": bundle_id,
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "CFBundleExecutable": "Demo",
        "CFBundleIconFiles": ["AppIcon60x60@2x.png"],
    })
    helpers.make_ipa(path, [
        ("Payload/Demo.app/Info.plist", plist, 0o644),
        ("Payload/Demo.app/Demo", helpers.macho(0x4000), 0o755),
        ("Payload/Demo.app/AppIcon60x60@2x.png", _make_test_icon_png(), 0o644),
    ])


class FakeResponse:
    def __init__(self, status, data, headers=None, chunk_size=1024, gate=None):
        self.status = status
        self.ok = 200 <= status < 300
        self.headers = headers or {}
        self._data = data
        self._pos = 0
        self._chunk = chunk_size
        self._gate = gate
        self.closed = False

    def content_length(self):
        cl = self.headers.get("Content-Length")
        return int(cl) if cl is not None else len(self._data)

    def chunk(self):
        if self._gate and self._pos > 0:
            self._gate.wait(2.0)
        if self._pos >= len(self._data):
            return b""
        piece = self._data[self._pos:self._pos + self._chunk]
        self._pos += len(piece)
        return piece

    def close(self):
        self.closed = True


class FakeClient:
    def __init__(self, handler):
        self._handler = handler
        self.requests = []

    def get(self, url, headers=None):
        hdrs = dict(headers or {})
        self.requests.append((url, hdrs))
        return self._handler(url, hdrs)


def wait_until(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


class ProjectsStoreTests(unittest.TestCase):
    def setUp(self):
        self.orig_home = os.environ.get("BARISTORE_HOME")
        self.tmp = tempfile.mkdtemp(prefix="baristore-proj-test-")
        os.environ["BARISTORE_HOME"] = self.tmp
        state._read_cache.clear()

    def tearDown(self):
        if self.orig_home is None:
            os.environ.pop("BARISTORE_HOME", None)
        else:
            os.environ["BARISTORE_HOME"] = self.orig_home
        state._read_cache.clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _stage_ipa(self, name="Demo", bundle_id="com.example.demo", version="1.0.0", fname="demo.ipa"):
        p = os.path.join(self.tmp, fname)
        make_test_ipa(p, name=name, bundle_id=bundle_id, version=version)
        return p

    def test_persist_multiversion_and_isolation_from_cache_and_signed(self):
        v1 = projects.adopt(self._stage_ipa("MG Live", "com.saicmotor.mgapp", "1.0.0", "a.ipa"),
                            filename="MG.ipa", source="file")
        v2 = projects.adopt(self._stage_ipa("MG Live", "com.saicmotor.mgapp", "2.0.0", "b.ipa"),
                            filename="MG.ipa", source="link", url="https://example.com/MG.ipa")
        self.assertNotEqual(v1["id"], v2["id"])
        self.assertTrue(os.path.isfile(v1["path"]))
        self.assertTrue(os.path.isfile(v2["path"]))
        self.assertTrue(v1["path"].startswith(state.path("projects")))
        self.assertEqual(len(projects.listed()), 2)

        # Simulate ipas/ cache clearing and signed/ + installed records.
        ipas_dir = state.path("ipas")
        os.makedirs(ipas_dir, exist_ok=True)
        with open(os.path.join(ipas_dir, "cached.ipa"), "wb") as f:
            f.write(b"cache")
        signed_dir = state.path("signed")
        os.makedirs(signed_dir, exist_ok=True)
        signed_file = os.path.join(signed_dir, "MG-signed.ipa")
        with open(signed_file, "wb") as f:
            f.write(b"signed")
        installed_path = state.path("installed.json")
        with open(installed_path, "w", encoding="utf-8") as f:
            json.dump([{"bundle_id": "com.saicmotor.mgapp", "name": "MG Live"}], f)

        state.remove_tree(ipas_dir)
        state._read_cache.clear()
        self.assertEqual({x["version"] for x in projects.listed()}, {"1.0.0", "2.0.0"})

        # Single remove leaves v1, signed/, and installed.json intact.
        self.assertEqual(projects.remove(v2["id"]), [v2["id"]])
        self.assertEqual([x["id"] for x in projects.listed()], [v1["id"]])
        self.assertTrue(os.path.isfile(signed_file))
        self.assertTrue(os.path.isfile(installed_path))

        # Add more, persist order/sort/group_same, then clear_all keeps signed/ + installed.json + prefs.
        v3 = projects.adopt(self._stage_ipa("Alpha", "com.example.alpha", "1.0", "c.ipa"), filename="Alpha.ipa")
        v4 = projects.adopt(self._stage_ipa("Beta", "com.example.beta", "1.0", "d.ipa"), filename="Beta.ipa")
        projects.save_order([v3["id"], v1["id"], v4["id"]])
        self.assertEqual([x["id"] for x in projects.listed()], [v3["id"], v1["id"], v4["id"]])
        projects.save_prefs(sort="name", group_same=True)
        self.assertEqual(projects.prefs()["sort"], "name")
        self.assertTrue(projects.prefs()["group_same"])

        projects.remove([v3["id"], v4["id"]])
        self.assertEqual([x["id"] for x in projects.listed()], [v1["id"]])
        projects.clear_all()
        self.assertEqual(projects.listed(), [])
        self.assertTrue(os.path.isfile(signed_file))
        self.assertTrue(os.path.isfile(installed_path))
        self.assertEqual(projects.prefs()["sort"], "name")
        self.assertTrue(projects.prefs()["group_same"])
        self.assertEqual(projects.prefs()["order"], [])

    def test_ipa_url_validation(self):
        self.assertEqual(links.ipa_url("https://example.com/a.ipa"), "https://example.com/a.ipa")
        self.assertEqual(links.ipa_url("http://192.168.1.20:8080/app.ipa"), "http://192.168.1.20:8080/app.ipa")
        self.assertEqual(links.ipa_url("192.168.1.20/app.ipa"), "http://192.168.1.20/app.ipa")
        self.assertEqual(links.ipa_url("localhost:8000/app.ipa"), "http://localhost:8000/app.ipa")
        self.assertEqual(links.ipa_url("example.com/app.ipa"), "https://example.com/app.ipa")
        for bad in ("", "   ", "ftp://example.com/a.ipa", "https://user:pass@example.com/a.ipa",
                    "https://example.com:0/a.ipa", "https://example.com/a b.ipa", "https://example.com\\a.ipa"):
            with self.assertRaises(links.LinkError, msg=bad):
                links.ipa_url(bad)

    def test_downloads_pause_resume_206_and_concurrent(self):
        src1 = os.path.join(self.tmp, "dl1.ipa")
        src2 = os.path.join(self.tmp, "dl2.ipa")
        make_test_ipa(src1, "One", "com.example.one", "1.0")
        make_test_ipa(src2, "Two", "com.example.two", "2.0")
        with open(src1, "rb") as f:
            data1 = f.read()
        with open(src2, "rb") as f:
            data2 = f.read()
        gate1 = threading.Event()
        calls1 = {"n": 0}

        def handler(url, hdrs):
            if url.endswith("one.ipa"):
                calls1["n"] += 1
                if "Range" in hdrs:
                    start = int(hdrs["Range"].split("=")[1].split("-")[0])
                    return FakeResponse(206, data1[start:], {
                        "Content-Length": str(len(data1) - start),
                        "Content-Range": "bytes %d-%d/%d" % (start, len(data1) - 1, len(data1)),
                    }, chunk_size=512)
                return FakeResponse(200, data1, {
                    "Content-Length": str(len(data1)),
                    "Content-Disposition": 'attachment; filename="OneRenamed.ipa"',
                }, chunk_size=512, gate=gate1)
            return FakeResponse(200, data2, {"Content-Length": str(len(data2))}, chunk_size=4096)

        client = FakeClient(handler)
        dls = projects.ProjectDownloads(client_factory=lambda: client)
        item1 = dls.start("http://192.168.1.5/one.ipa")
        self.assertTrue(wait_until(lambda: any(x["id"] == item1["id"] and x["done"] > 0 for x in dls.snapshot())))
        item2 = dls.start("https://example.com/two.ipa")
        self.assertTrue(wait_until(lambda: not any(x["id"] == item2["id"] for x in dls.snapshot())))
        # Pause item1 while item2 already imported.
        self.assertTrue(dls.pause(item1["id"]))
        gate1.set()
        partial = dls._temp_path(item1["id"])
        self.assertTrue(wait_until(lambda: os.path.isfile(partial) and os.path.getsize(partial) > 0))
        snap1 = [x for x in dls.snapshot() if x["id"] == item1["id"]][0]
        self.assertEqual(snap1["status"], "paused")
        self.assertEqual(snap1["downloaded"], snap1["done"])
        self.assertGreater(snap1["downloaded"], 0)

        # Resume item1 via HTTP 206.
        self.assertTrue(dls.resume(item1["id"]))
        self.assertTrue(wait_until(lambda: not dls.snapshot()))
        self.assertTrue(any("Range" in h for u, h in client.requests if u.endswith("one.ipa")))
        got = {x["bundle_id"]: x for x in projects.listed()}
        self.assertEqual(set(got), {"com.example.one", "com.example.two"})
        self.assertEqual(got["com.example.one"]["filename"], "OneRenamed.ipa")

    def test_downloads_restart_on_200_and_416_and_cancel_and_retry(self):
        src = os.path.join(self.tmp, "r.ipa")
        make_test_ipa(src, "Restart", "com.example.restart", "1.0")
        with open(src, "rb") as f:
            data = f.read()

        for mode in ("200", "416"):
            seen_range = {"yes": False}
            saw_note = {"value": ""}
            gate = threading.Event()

            def handler(url, hdrs, mode=mode, seen_range=seen_range, gate=gate):
                if "Range" in hdrs:
                    seen_range["yes"] = True
                    if mode == "416":
                        return FakeResponse(416, b"", {})
                    return FakeResponse(200, data, {"Content-Length": str(len(data))}, chunk_size=1024)
                return FakeResponse(200, data, {"Content-Length": str(len(data))}, chunk_size=512, gate=gate)

            dls = projects.ProjectDownloads(client_factory=lambda h=handler: FakeClient(h))
            it = dls.start("https://example.com/%s.ipa" % mode)
            self.assertTrue(wait_until(lambda: any(x["id"] == it["id"] and x["done"] > 0 for x in dls.snapshot())))
            dls.pause(it["id"])
            gate.set()
            partial = dls._temp_path(it["id"])
            self.assertTrue(wait_until(lambda: os.path.isfile(partial) and os.path.getsize(partial) > 0))
            orig_adopt = projects.adopt

            def capture_adopt(*a, **kw):
                snap = [x for x in dls.snapshot() if x["id"] == it["id"]]
                if snap:
                    saw_note["value"] = snap[0].get("note", "")
                return orig_adopt(*a, **kw)

            projects.adopt = capture_adopt
            try:
                dls.resume(it["id"])
                self.assertTrue(wait_until(lambda: not dls.snapshot()))
            finally:
                projects.adopt = orig_adopt
            self.assertTrue(seen_range["yes"], mode)
            self.assertEqual(saw_note["value"], "restarted", mode)

        # Cancel deletes .partial and does not import.
        before = {x["id"] for x in projects.listed()}
        gate_c = threading.Event()
        dls_c = projects.ProjectDownloads(client_factory=lambda: FakeClient(
            lambda u, h: FakeResponse(200, data, {"Content-Length": str(len(data))}, chunk_size=512, gate=gate_c)))
        ic = dls_c.start("https://example.com/cancel.ipa")
        self.assertTrue(wait_until(lambda: any(x["id"] == ic["id"] and x["done"] > 0 for x in dls_c.snapshot())))
        pc = dls_c._temp_path(ic["id"])
        self.assertTrue(dls_c.cancel(ic["id"]))
        gate_c.set()
        self.assertTrue(wait_until(lambda: not os.path.exists(pc)))
        self.assertEqual(dls_c.snapshot(), [])
        self.assertEqual({x["id"] for x in projects.listed()}, before)

        # Failure retains card with error, then retry succeeds.
        fail = {"on": True}
        def flakey(u, h):
            if fail["on"]:
                return FakeResponse(503, b"", {})
            return FakeResponse(200, data, {"Content-Length": str(len(data))}, chunk_size=4096)

        dls_e = projects.ProjectDownloads(client_factory=lambda: FakeClient(flakey))
        ie = dls_e.start("https://example.com/retry.ipa")
        self.assertTrue(wait_until(lambda: any(x["id"] == ie["id"] and x["status"] == "error" for x in dls_e.snapshot())))
        self.assertIn("503", dls_e.snapshot()[0]["error"])
        fail["on"] = False
        self.assertTrue(dls_e.resume(ie["id"]))
        self.assertTrue(wait_until(lambda: not dls_e.snapshot()))
        self.assertEqual(len(projects.listed()), len(before) + 1)


class ProjectsUiAndSigningTests(unittest.TestCase):
    def test_nav_menus_featured_and_css(self):
        nav = read_page("nav.js")
        self.assertIn('const TABS = ["featured", "projects", "apps", "options"];', nav)
        self.assertIn('let tab = "projects", motion = "";', nav)
        self.assertIn('local: () => t("Projects"), addipa: () => t("Projects")', nav)
        setup_js = read_page("setup.js")
        options_js = read_page("options.js")
        self.assertIn('tab = "projects";', setup_js)
        self.assertIn('tab = "projects";', options_js)
        self.assertNotIn('tab = "featured"', nav)
        self.assertNotIn('tab = "featured"', setup_js)
        self.assertNotIn('tab = "featured"', options_js)

        store = read_page("store.js")
        feat_start = store.index("VIEWS.home_featured =")
        feat_end = store.index("function heroDots")
        feat_block = store[feat_start:feat_end]
        self.assertNotIn("addipa", feat_block)
        self.assertIn("VIEWS.home_projects = (p) =>", store)
        self.assertIn("VIEWS.addipa = (p) => VIEWS.home_projects(p);", store)
        self.assertIn('placeholder="https:// / http:// / 192.168.x.x"', store)
        self.assertIn("pill: true", store)
        self.assertIn("d.done ?? d.downloaded", store)

        mine = read_page("mine.js")
        add_start = mine.index('if (m.kind === "proj-add")')
        add_end = mine.index('if (m.kind === "proj-more")')
        add_block = mine[add_start:add_end]
        self.assertEqual(add_block.count("<button "), 2)
        self.assertIn('t("System Files")', add_block)
        self.assertIn('t("Enter Link")', add_block)
        self.assertNotIn("file manager", add_block.lower())
        self.assertNotIn("文件管理器", add_block)

        more_start = add_end
        more_end = mine.index("if (m.items)")
        more_block = mine[more_start:more_end]
        self.assertNotIn('t("Select")', more_block)
        for label in ('t("Reorder")', 't("Sort")', 't("Default")',
                      't("Name")', 't("Group same app")', 't("Clear all projects")'):
            self.assertIn(label, more_block)

        css = read_page("screens.css")
        self.assertIn(".signlogwhat { overflow-wrap: break-word; word-break: normal; }", css)
        self.assertNotIn(".signlogwhat { overflow-wrap: anywhere;", css)

    def test_signing_auto_return_and_zh_log_mappings(self):
        script = r"""
const fs = require("fs");
const src = fs.readFileSync(process.argv[1], "utf8");
const start = src.indexOf("const SIGN_ZH_CATS =");
const end = src.indexOf("function signCategoryZh(");
const fnZh = src.slice(start, end);
const autoStart = src.indexOf("let signAsked =");
const autoEnd = src.indexOf("/** Install the signed IPA kept for an app again");
const fnAuto = src.slice(autoStart, autoEnd);

let LANG_CODE = "zh";
let alertBox = null;
let calls = [];
let S = { task: null };
let page = { kind: "signing", name: "MG Live" };
let slide = { anims: null };
let touch = { mode: null };
const cur = () => page;
const signingName = (p) => p.name || "";
const t = (s, ...args) => s.replace(/\{(\d)\}/g, (_, i) => args[i]);
const act = (name, body, show) => { calls.push({ op: "act", name, show }); return Promise.resolve({ ok: true }); };
const goBack = () => { calls.push({ op: "goBack" }); page = { kind: "local" }; };
const toast = (msg) => { calls.push({ op: "toast", msg }); };
const ask = (opts) => { calls.push({ op: "ask", title: opts.title }); alertBox = opts; };
const installSignedAgainHere = () => {};

eval(fnZh);
eval(fnAuto);

const zhChecks = {
  hb: signLogZh("install", "heartbeat unavailable: the device closed the connection"),
  gen: signLogZh("install", "iOS GeneratingApplicationMap after 17.2 s"),
  ic: signLogZh("install", "iOS InstallComplete after 17.6 s"),
  comp: signLogZh("install", "iOS Complete after 17.6 s"),
  now: signLogZh("install", "MG Live is com.saicmotor.mgapp now; com.saicmotor.mgapp, signed by another team, stays until it expires"),
  done: signLogZh("task", "done Installing MG Live: MG Live is installed. Delete its old copy."),
};
LANG_CODE = "en";
const enChecks = {
  hb: signLogZh("install", "heartbeat unavailable: the device closed the connection"),
  gen: signLogZh("install", "iOS GeneratingApplicationMap after 17.2 s"),
};
LANG_CODE = "zh";

async function run() {
  // 1) Install finished -> dismiss + goBack + toast, no ask sheet.
  const instTask = {
    action: "install_signed_again", from_signing: true, done: true, error: "",
    started_ms: 100, signed_ipa: { bundle_id: "com.saicmotor.mgapp", app_name: "MG Live", name: "MG.ipa" },
  };
  S.task = instTask;
  maybeAskInstall(page, instTask);
  maybeAutoLeaveSigning(page, instTask);
  await new Promise((r) => setTimeout(r, 400));
  const instCalls = calls.slice();

  // 2) Sign-only finished -> stays on signing page and pops ask sheet.
  calls = []; alertBox = null; page = { kind: "signing", name: "MG Live" };
  signAsked = ""; signAskedFor = ""; signAutoLeft = "";
  const signTask = {
    action: "sign_only", from_signing: true, done: true, error: "",
    started_ms: 200, signed_ipa: { bundle_id: "com.saicmotor.mgapp", app_name: "MG Live", name: "MG.ipa" },
  };
  S.task = signTask;
  maybeAskInstall(page, signTask);
  maybeAutoLeaveSigning(page, signTask);
  await new Promise((r) => setTimeout(r, 400));
  const signCalls = calls.slice();

  // 3) Failed and cancelled -> stay on signing page, no dismiss/goBack.
  calls = []; alertBox = null; page = { kind: "signing", name: "MG Live" };
  signAsked = ""; signAskedFor = ""; signAutoLeft = "";
  for (const err of ["Device disconnected.", "Cancelled."]) {
    const failTask = { action: "install_signed_again", from_signing: true, done: true, error: err, started_ms: 300 };
    S.task = failTask;
    maybeAskInstall(page, failTask);
    maybeAutoLeaveSigning(page, failTask);
  }
  await new Promise((r) => setTimeout(r, 400));
  const failCalls = calls.slice();

  console.log(JSON.stringify({ zhChecks, enChecks, instCalls, signCalls, failCalls }));
}
run();
"""
        r = subprocess.run(["node", "-e", script, os.path.join(PAGE, "dialogs.js")],
                           capture_output=True, text=True, check=True, timeout=15)
        out = json.loads(r.stdout)

        zh = out["zhChecks"]
        self.assertEqual(zh["hb"], "心跳连接不可用：设备已关闭连接")
        self.assertEqual(zh["gen"], "生成应用索引 (17.2s)")
        self.assertEqual(zh["ic"], "安装完成 (17.6s)")
        self.assertEqual(zh["comp"], "完成 (17.6s)")
        self.assertEqual(zh["now"], "MG Live 现已使用 com.saicmotor.mgapp；由其他团队签名的 com.saicmotor.mgapp 会保留至过期")
        self.assertEqual(zh["done"], "全部完成。MG Live 已安装。请删除旧副本。")

        self.assertEqual(out["enChecks"]["hb"], "heartbeat unavailable: the device closed the connection")
        self.assertEqual(out["enChecks"]["gen"], "iOS GeneratingApplicationMap after 17.2 s")

        self.assertEqual(out["instCalls"], [
            {"op": "act", "name": "dismiss", "show": False},
            {"op": "goBack"},
            {"op": "toast", "msg": "MG Live is installed."},
        ])
        self.assertEqual(out["signCalls"], [{"op": "ask", "title": "Signing finished"}])
        self.assertEqual(out["failCalls"], [])


class FrontendRenderRegressionTests(unittest.TestCase):
    """Guard against syntax/parse errors (like 1.6.47's dialogs.js missing `)`)
    and runtime blank/black-screen regressions across baristore/page/*.js."""

    def test_every_page_js_file_parses_individually(self):
        js_files = sorted(f for f in os.listdir(PAGE) if f.endswith(".js"))
        self.assertGreaterEqual(len(js_files), 11)
        for name in js_files:
            path = os.path.join(PAGE, name)
            r = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=15)
            self.assertEqual(r.returncode, 0, f"node --check failed for {name}:\n{r.stderr}")

    def test_index_html_scripts_compile_together_and_are_served(self):
        html = read_page("index.html")
        scripts = re.findall(r'<script[^>]*\ssrc="page/([^"]+\.js)"', html)
        self.assertGreaterEqual(len(scripts), 11)
        for name in scripts:
            self.assertIn(name, web.PAGE_FILES, f"{name} missing from web.PAGE_FILES")
            self.assertTrue(os.path.isfile(os.path.join(PAGE, name)), f"{name} missing on disk")
        check_js = r"""
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const pageDir = process.argv[1];
const scripts = JSON.parse(process.argv[2]);
const combined = scripts.map(f => `\n// === ${f} ===\n` + fs.readFileSync(path.join(pageDir, f), 'utf8')).join('\n');
new vm.Script(combined, { filename: 'baristore_page_bundle.js' });
console.log('OK:' + scripts.length);
"""
        r = subprocess.run(["node", "-e", check_js, PAGE, json.dumps(scripts)],
                           capture_output=True, text=True, timeout=15)
        self.assertEqual(r.returncode, 0, f"combined vm.Script failed:\n{r.stderr}")
        self.assertEqual(r.stdout.strip(), f"OK:{len(scripts)}")

    def test_real_browser_renders_key_screens_without_errors(self):
        chrome = shutil.which("chromium") or "/usr/bin/chromium"
        if not os.path.isfile(chrome):
            self.skipTest("chromium not installed")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")

        server_code = r"""
import json, os, sys, threading
from baristore import app as app_mod, state, web
home = os.environ["BARISTORE_HOME"]
os.makedirs(home, exist_ok=True)
with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
    json.dump({"setup_done": True, "language": "zh", "theme": "dark", "oled": False}, f)
a = app_mod.App(reading=True)
key = "deadbeef01234567"
w = web.Web(a, 0, key, on_quit=lambda: None)
w.start()
port = w.server.server_address[1]
w.port = port
print(f"http://127.0.0.1:{port}/{key}", flush=True)
try:
    sys.stdin.readline()
finally:
    w.stop()
"""
        with tempfile.TemporaryDirectory(prefix="bs_render_test_") as td:
            env = os.environ.copy()
            env["BARISTORE_HOME"] = td
            env["PYTHONPATH"] = ROOT + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            proc = subprocess.Popen(
                [sys.executable, "-c", server_code],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env=env, cwd=ROOT,
            )
            try:
                base = proc.stdout.readline().strip()
                self.assertTrue(base.startswith("http://127.0.0.1:"), f"bad server url: {base!r}")
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, executable_path=chrome, args=["--no-sandbox"])
                    try:
                        ctx = browser.new_context(viewport={"width": 430, "height": 932})
                        page = ctx.new_page()
                        page_errors = []
                        console_errors = []
                        bad_responses = []
                        page.on("pageerror", lambda e: page_errors.append(str(e)))
                        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)

                        page.goto(base + "/", wait_until="networkidle", timeout=15000)
                        page.wait_for_timeout(400)

                        # Check globals loaded (catches dialogs.js / any script parse failure)
                        loaded = page.evaluate("""() => ({
                            renderOverlay: typeof renderOverlay,
                            ask: typeof ask,
                            signingView: typeof VIEWS?.signing,
                            projectsView: typeof VIEWS?.home_projects,
                            addipaView: typeof VIEWS?.addipa,
                            viewsLen: document.querySelectorAll('#views > *').length,
                        })""")
                        self.assertEqual(loaded["renderOverlay"], "function")
                        self.assertEqual(loaded["ask"], "function")
                        self.assertEqual(loaded["signingView"], "function")
                        self.assertEqual(loaded["projectsView"], "function")
                        self.assertEqual(loaded["addipaView"], "function")
                        self.assertGreater(loaded["viewsLen"], 0)

                        # Populate realistic state and verify key views render cleanly
                        states = page.evaluate("""async () => {
                            poll = () => {};
                            S = Object.assign({}, S, {
                                setup: Object.assign({}, S.setup, {
                                    paired: true, signed_in: true, wifi: true, loopback: true,
                                    enterprise: [{ serial: "ENT1", name: "Enterprise", team: "ENT", expires: "2027-01-01" }],
                                }),
                                settings: Object.assign({}, S.settings, { setup_done: true, language: "zh", theme: "dark", oled: false }),
                                projects: [
                                    { id: "project-1", path: "/tmp/a.ipa", filename: "MG_Live_5.1.ipa", name: "MG Live", bundle_id: "com.saicmotor.mgapp", version: "5.1.0", size: 185000000, icon_url: "", info: { extensions: [], removable: true } },
                                    { id: "project-2", path: "/tmp/b.ipa", filename: "MG_Live_5.0.ipa", name: "MG Live", bundle_id: "com.saicmotor.mgapp", version: "5.0.0", size: 180000000, icon_url: "", info: { extensions: [], removable: true } },
                                ],
                                project_downloads: [
                                    { id: "dl-1", url: "https://example.com/a.ipa", filename: "AppOne.ipa", status: "downloading", done: 5242880, total: 10485760, note: "" },
                                    { id: "dl-2", url: "https://example.com/b.ipa", filename: "AppTwo.ipa", status: "paused", done: 2097152, total: 8388608, note: "restarted" },
                                    { id: "dl-3", url: "https://example.com/c.ipa", filename: "AppThree.ipa", status: "error", done: 1048576, total: 4194304, error: "Network error" },
                                ],
                            });
                            await useLanguage("zh");
                            const out = {};
                            tab = "projects";
                            render();
                            out.projectsCards = document.querySelectorAll(".projdl").length;
                            const btns = document.querySelectorAll(".projbar .circ");
                            openProjAddMenu(btns[1]);
                            out.addMenuItems = Array.from(document.querySelectorAll("#ovl button")).map(b => b.textContent.trim()).filter(Boolean);
                            closeMenu();
                            openProjMoreMenu(btns[0]);
                            out.moreMenuCollapsed = Array.from(document.querySelectorAll("#ovl button")).map(b => b.textContent.trim()).filter(Boolean);
                            toggleProjSortSub();
                            out.moreMenuItems = Array.from(document.querySelectorAll("#ovl button")).map(b => b.textContent.trim()).filter(Boolean).length;
                            closeMenu();
                            openProjLinkModal();
                            out.linkModalVisible = !!document.querySelector("#ovl #projlink");
                            closeAlert();
                            await new Promise(r => setTimeout(r, 350));
                            signAsked = "";
                            signAskedFor = "";
                            push({ kind: "signing", name: "MG Live", app_name: "MG Live", bundle_id: "com.saicmotor.mgapp", icon_url: "", version: "5.1.0" });
                            await new Promise(r => setTimeout(r, 400));
                            S.task = {
                                action: "sign_only", title: "Signing finished", step: "Done", progress: 100, done: true, error: null, from_signing: true, started_ms: Date.now() - 3000,
                                signed_ipa: { name: "MG_Live_5.1.ipa", app_name: "MG Live", bundle_id: "com.saicmotor.mgapp", path: "/tmp/signed.ipa", size: 185000000 }
                            };
                            render();
                            await new Promise(r => setTimeout(r, 500));
                            out.sheetButtons = Array.from(document.querySelectorAll("#ovl .alert button")).map(b => b.textContent.trim());
                            closeAlert();
                            S.settings.theme = "light";
                            applyTheme();
                            out.lightBg = getComputedStyle(document.documentElement).backgroundColor;
                            return out;
                        }""")

                        self.assertEqual(states["projectsCards"], 3)
                        self.assertEqual(states["addMenuItems"], ["系统文件", "输入链接"])
                        self.assertEqual(states["moreMenuCollapsed"], ["调整顺序", "排序", "清空所有项目"])
                        self.assertGreaterEqual(states["moreMenuItems"], 4)
                        self.assertTrue(states["linkModalVisible"])
                        self.assertEqual(states["sheetButtons"], ["立即安装", "稍后"])
                        self.assertEqual(states["lightBg"], "rgb(242, 242, 247)")
                        self.assertEqual(page_errors, [], f"page errors: {page_errors}")
                        self.assertEqual(console_errors, [], f"console errors: {console_errors}")
                        self.assertEqual(bad_responses, [], f"bad HTTP responses: {bad_responses}")
                    finally:
                        browser.close()
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.write("\n")
                        proc.stdin.flush()
                    except OSError:
                        pass
                    proc.stdin.close()
                proc.wait(timeout=10)

    def test_multi_import_stays_on_projects_and_handles_partial_failure(self):
        store_js = read_page("store.js")
        self.assertNotIn('push({ kind: "local", ipa: a })', store_js)
        self.assertNotIn('push({ kind: "local", ipa: r })', store_js)
        self.assertNotIn('push({kind:"local",ipa:r})', store_js)

        for fn in sorted(os.listdir(os.path.join(ROOT, "baristore", "lang"))):
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(ROOT, "baristore", "lang", fn), encoding="utf-8") as f:
                d = json.load(f)
            for key in (
                "Choose one or more .ipa files.",
                "Adding IPA ({0}/{1})",
                "Imported {0}",
                "Imported {0} IPAs",
                "Imported {0}, failed {1}: {2}",
                "Failed to import {0} IPAs: {1}",
            ):
                self.assertIn(key, d, f"missing {key!r} in {fn}")

        chrome = shutil.which("chromium") or "/usr/bin/chromium"
        if not os.path.isfile(chrome):
            self.skipTest("chromium not installed")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")

        server_code = r"""
import json, os, sys
from baristore import app as app_mod, web
home = os.environ["BARISTORE_HOME"]
os.makedirs(home, exist_ok=True)
with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
    json.dump({"setup_done": True, "language": "zh", "theme": "dark", "oled": False}, f)
a = app_mod.App(reading=True)
key = "feedface01234567"
w = web.Web(a, 0, key, on_quit=lambda: None)
w.start()
port = w.server.server_address[1]
w.port = port
print(f"http://127.0.0.1:{port}/{key}", flush=True)
try:
    sys.stdin.readline()
finally:
    w.stop()
"""
        with tempfile.TemporaryDirectory(prefix="bs_multi_import_") as td:
            ipa1 = os.path.join(td, "MultiApp-1.0.ipa")
            ipa2 = os.path.join(td, "MultiApp-2.0.ipa")
            bad = os.path.join(td, "Broken.ipa")
            make_test_ipa(ipa1, name="MultiApp", bundle_id="com.example.multi", version="1.0.0")
            make_test_ipa(ipa2, name="MultiApp", bundle_id="com.example.multi", version="2.0.0")
            with open(bad, "wb") as f:
                f.write(b"not a valid zip/ipa")

            env = os.environ.copy()
            env["BARISTORE_HOME"] = td
            env["PYTHONPATH"] = ROOT + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            proc = subprocess.Popen(
                [sys.executable, "-c", server_code],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env=env, cwd=ROOT,
            )
            try:
                base = proc.stdout.readline().strip()
                self.assertTrue(base.startswith("http://127.0.0.1:"))
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, executable_path=chrome, args=["--no-sandbox"])
                    try:
                        ctx = browser.new_context(viewport={"width": 430, "height": 932})
                        page = ctx.new_page()
                        page_errors = []
                        console_errors = []
                        bad_responses = []
                        page.on("pageerror", lambda e: page_errors.append(str(e)))
                        def _on_console(m):
                            if m.type == "error" and "404 (Not Found)" not in m.text:
                                console_errors.append(m.text)
                        def _on_response(r):
                            if r.status >= 400 and not (r.status == 404 and "/icon?u=project%3A" in r.url):
                                bad_responses.append(f"{r.status} {r.url}")
                        page.on("console", _on_console)
                        page.on("response", _on_response)

                        page.goto(base + "/", wait_until="networkidle", timeout=15000)
                        page.wait_for_timeout(400)
                        page.evaluate("""async () => {
                            const origPoll = poll;
                            poll = async () => {
                                const resp = await fetch(T + "/api/state");
                                const data = await resp.json();
                                if (data && data.ok !== false && Array.isArray(data.projects)) {
                                    S.projects = data.projects;
                                    S.project_downloads = data.project_downloads || [];
                                    render();
                                }
                            };
                            void origPoll;
                            S = Object.assign({}, S, {
                                setup: Object.assign({}, S.setup, {
                                    paired: true, signed_in: true, wifi: true, loopback: true,
                                    enterprise: [{ serial: "ENT1", name: "Enterprise", team: "ENT", expires: "2027-01-01" }],
                                }),
                                settings: Object.assign({}, S.settings, { setup_done: true, language: "zh", theme: "dark", oled: false }),
                            });
                            await useLanguage("zh");
                            tab = "projects";
                            render();
                        }""")

                        # 1) Verify pickIpa() attaches input[type=file][multiple]
                        with page.expect_file_chooser() as fc_info:
                            page.evaluate("() => pickIpa()")
                        fc = fc_info.value
                        self.assertTrue(fc.is_multiple())

                        # 2) Multi-select 2 valid versions + 1 broken file via real file chooser -> real /api/upload
                        fc.set_files([ipa1, bad, ipa2])
                        page.wait_for_timeout(900)

                        res = page.evaluate("""() => ({
                            curKind: cur().kind,
                            tab,
                            projectCount: (S.projects || []).length,
                            versions: (S.projects || []).map(x => x.version).sort(),
                            domRows: document.querySelectorAll(".projrow").length,
                            toastText: document.querySelector(".toast")?.textContent?.trim() || "",
                            addingActive: !!adding,
                        })""")
                        self.assertEqual(res["curKind"], "home")
                        # (tab home pages use kind="home" and render VIEWS["home_" + tab])
                        self.assertEqual(res["tab"], "projects")
                        self.assertEqual(res["projectCount"], 2)
                        self.assertEqual(res["versions"], ["1.0.0", "2.0.0"])
                        self.assertEqual(res["domRows"], 2)
                        self.assertFalse(res["addingActive"])
                        self.assertIn("已导入 2 个，失败 1 个", res["toastText"])
                        self.assertIn("Broken.ipa", res["toastText"])

                        # 3) Single valid import via pickIpa() also stays on Projects
                        ipa3 = os.path.join(td, "SoloApp-3.0.ipa")
                        make_test_ipa(ipa3, name="SoloApp", bundle_id="com.example.solo", version="3.0.0")
                        with page.expect_file_chooser() as fc_info2:
                            page.evaluate("() => pickIpa()")
                        fc_info2.value.set_files([ipa3])
                        page.wait_for_timeout(700)

                        solo = page.evaluate("""() => ({
                            curKind: cur().kind,
                            projectCount: (S.projects || []).length,
                            domRows: document.querySelectorAll(".projrow").length,
                            toastText: document.querySelector(".toast")?.textContent?.trim() || "",
                        })""")
                        self.assertEqual(solo["curKind"], "home")
                        self.assertEqual(solo["projectCount"], 3)
                        self.assertEqual(solo["domRows"], 3)
                        self.assertIn("已导入 SoloApp", solo["toastText"])

                        # 4) Legacy checkAdded() (ipa_fetch) stays on Projects instead of pushing local
                        legacy = page.evaluate("""() => {
                            const entry = { id: "project-deadbeef1234", path: "/tmp/l.ipa", filename: "LinkApp.ipa", name: "LinkApp", bundle_id: "com.example.link", version: "1.0.0", size: 1000, icon_url: "", info: { extensions: 0, removable: false } };
                            S.task = { action: "ipa_fetch", done: true, error: "" };
                            S.added = entry;
                            checkAdded();
                            return { curKind: cur().kind, hasLinkApp: (S.projects || []).some(x => x.id === entry.id) };
                        }""")
                        self.assertEqual(legacy["curKind"], "home")
                        self.assertTrue(legacy["hasLinkApp"])

                        # 5) Clicking an item manually still opens local detail page
                        page.evaluate("() => openProject(S.projects[0].id)")
                        page.wait_for_timeout(400)
                        self.assertEqual(page.evaluate("() => cur().kind"), "local")

                        self.assertEqual(page_errors, [], f"page errors: {page_errors}")
                        self.assertEqual(console_errors, [], f"console errors: {console_errors}")
                        self.assertEqual(bad_responses, [], f"bad HTTP responses: {bad_responses}")
                    finally:
                        browser.close()
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.write("\n")
                        proc.stdin.flush()
                    except OSError:
                        pass
                    proc.stdin.close()
                proc.wait(timeout=10)

    def test_tab_bar_bottom_spacing_and_consistency(self):
        with open(os.path.join(ROOT, "baristore", "page", "base.css"), encoding="utf-8") as f:
            base_css = f.read()
        with open(os.path.join(ROOT, "baristore", "page", "screens.css"), encoding="utf-8") as f:
            screens_css = f.read()
        self.assertIn("--tab-bottom: max(20px, calc(env(safe-area-inset-bottom) - 10px));", base_css)
        self.assertIn("padding-bottom: calc(var(--tab-bottom) + 88px);", base_css)
        self.assertIn("bottom: var(--tab-bottom);", screens_css)
        self.assertIn("bottom: calc(74px + var(--tab-bottom));", screens_css)
        self.assertIn("--glass-bg:", base_css)
        self.assertIn("--glass-solo-on:", base_css)
        self.assertIn("-webkit-backdrop-filter: blur(22px) saturate(180%);", screens_css)
        self.assertIn(".projbar.projbar-float::before", screens_css)
        self.assertIn("#tabs .tabs-main", screens_css)
        self.assertIn("#tabs .tab-solo", screens_css)
        # Signing page footer remains independent
        self.assertIn("padding: calc(6px + env(safe-area-inset-top)) 16px calc(10px + env(safe-area-inset-bottom));", screens_css)
        self.assertIn(".pg:has(> .sc > .pc > .signpage) > .sc > .pc { height: 100%; padding-bottom: 0; }", screens_css)
        with open(os.path.join(ROOT, "baristore", "lang", "zh.json"), encoding="utf-8") as f:
            zh = json.load(f)
        self.assertEqual(zh["My Apps"], "应用")
        self.assertEqual(zh["Options"], "设置")
        self.assertEqual(zh["Install options"], "安装选项")

        chrome = shutil.which("chromium") or "/usr/bin/chromium"
        if not os.path.isfile(chrome):
            self.skipTest("chromium not installed")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")

        server_code = r"""
import json, os, sys
from baristore import app as app_mod, web
home = os.environ["BARISTORE_HOME"]
os.makedirs(home, exist_ok=True)
with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
    json.dump({"setup_done": True, "language": "zh", "theme": "dark", "oled": False}, f)
a = app_mod.App(reading=True)
key = "tabgap0123456789"
w = web.Web(a, 0, key, on_quit=lambda: None)
w.start()
port = w.server.server_address[1]
w.port = port
print(f"http://127.0.0.1:{port}/{key}", flush=True)
try:
    sys.stdin.readline()
finally:
    w.stop()
"""
        with tempfile.TemporaryDirectory(prefix="bs_tabgap_") as td:
            env = os.environ.copy()
            env["BARISTORE_HOME"] = td
            env["PYTHONPATH"] = ROOT + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            proc = subprocess.Popen(
                [sys.executable, "-c", server_code],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env=env, cwd=ROOT,
            )
            try:
                base = proc.stdout.readline().strip()
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, executable_path=chrome, args=["--no-sandbox"])
                    try:
                        ctx = browser.new_context(viewport={"width": 430, "height": 932})
                        page = ctx.new_page()
                        page_errors, console_errors, bad_responses = [], [], []
                        page.on("pageerror", lambda e: page_errors.append(str(e)))
                        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)
                        page.goto(base + "/", wait_until="networkidle", timeout=15000)
                        page.wait_for_timeout(300)

                        res = page.evaluate("""async () => {
                            poll = () => {};
                            const items = [];
                            for (let i = 1; i <= 11; i++) {
                                items.push({ id: `p-${i}`, path: `/tmp/p${i}.ipa`, filename: `App${i}.ipa`, name: `App ${i}`, bundle_id: `com.example.app${i}`, version: `1.0.${i}`, size: 50000000, icon_url: "", info: { extensions: [], removable: true } });
                            }
                            items.push({ id: "p-12", path: "/tmp/mglive.ipa", filename: "MGLive.ipa", name: "MG Live", bundle_id: "com.saicmotor.mgapp", version: "2.1.8", size: 185000000, icon_url: "", info: { extensions: [], removable: true } });
                            S = Object.assign({}, S, {
                                setup: Object.assign({}, S.setup, { paired: true, signed_in: true, wifi: true, loopback: true, enterprise: [{ serial: "ENT1", name: "Enterprise", team: "ENT", expires: "2027-01-01" }] }),
                                settings: Object.assign({}, S.settings, { setup_done: true, language: "zh", theme: "dark", oled: true }),
                                projects: items,
                                project_downloads: [],
                            });
                            await useLanguage("zh");
                            // 0px safe-area-inset-bottom (default in headless Chromium)
                            const tabsEl = document.getElementById("tabs");
                            const bottom0 = getComputedStyle(tabsEl).bottom;
                            // Simulate iPhone 15 Pro Max 34px safe-area-inset-bottom
                            document.documentElement.style.setProperty("--tab-bottom", "max(20px, calc(34px - 10px))");
                            void document.body.offsetWidth;
                            const bottom34 = getComputedStyle(tabsEl).bottom;
                            const rects = {};
                            for (const tname of ["featured", "projects", "apps", "options"]) {
                                tab = tname;
                                render();
                                const r = tabsEl.getBoundingClientRect();
                                rects[tname] = { top: Math.round(r.top), bottom: Math.round(r.bottom), height: Math.round(r.height), left: Math.round(r.left), width: Math.round(r.width) };
                            }
                            tab = "projects";
                            render();
                            const sc = document.querySelector(".pg:not([hidden]) > .sc");
                            const pc = sc.querySelector(".pc");
                            const padBottom = getComputedStyle(pc).paddingBottom;
                            sc.scrollTop = sc.scrollHeight;
                            const rows = sc.querySelectorAll(".projrow");
                            const lastRow = rows[rows.length - 1];
                            const lastRect = lastRow.getBoundingClientRect();
                            const tabsRect = tabsEl.getBoundingClientRect();
                            // Check nothing solid covers beneath #tabs except page background
                            const tabsParentId = tabsEl.parentElement.id;
                            const belowTabsBg = getComputedStyle(document.elementFromPoint(215, 926)).backgroundColor;
                            const mainEl = tabsEl.querySelector(".tabs-main");
                            const soloEl = tabsEl.querySelector(".tab-solo");
                            const mainBtns = Array.from(mainEl.querySelectorAll("button")).map(b => ({ tab: b.dataset.t, text: b.textContent.trim() }));
                            const mainRect = mainEl.getBoundingClientRect();
                            const soloRect = soloEl.getBoundingClientRect();
                            const soloGap = Math.round(soloRect.left - mainRect.right);
                            const soloAlignedBottom = Math.round(soloRect.bottom) === Math.round(mainRect.bottom);
                            const soloHasGearSvg = !!soloEl.querySelector("svg.i");
                            const soloAria = soloEl.getAttribute("aria-label");
                            const mainBackdrop = getComputedStyle(mainEl).backdropFilter || getComputedStyle(mainEl).webkitBackdropFilter || "";
                            const soloBackdrop = getComputedStyle(soloEl).backdropFilter || getComputedStyle(soloEl).webkitBackdropFilter || "";
                            // Switching to options hides left lens and lights solo button
                            tab = "options";
                            render();
                            const optLensOff = tabsEl.querySelector(".lens").classList.contains("off");
                            const optSoloOn = soloEl.classList.contains("on");
                            const optTitle = document.querySelector(".pg:not([hidden]) .large h1")?.textContent.trim() || "";
                            tab = "apps";
                            render();
                            const appsTitle = document.querySelector(".pg:not([hidden]) .large h1")?.textContent.trim() || "";
                            // Floating Projects header pinned inside .pbar across scroll positions + glass filter active
                            tab = "projects";
                            render();
                            const barEl = document.querySelector(".pg:not([hidden]) > .pbar .projbar.projbar-float");
                            const circs = barEl ? barEl.querySelectorAll(".circ") : [];
                            const sc2 = document.querySelector(".pg:not([hidden]) > .sc");
                            sc2.scrollTop = 0;
                            const barTop0 = barEl ? Math.round(barEl.getBoundingClientRect().top) : -1;
                            sc2.scrollTop = 320;
                            const barTopMid = barEl ? Math.round(barEl.getBoundingClientRect().top) : -1;
                            const moreBtnRect = circs[0].getBoundingClientRect();
                            openProjMoreMenu(circs[0]);
                            const moreMenuRect = document.querySelector("#ovl .proj-menu").getBoundingClientRect();
                            closeMenu();
                            const addBtnRect = circs[1].getBoundingClientRect();
                            openProjAddMenu(circs[1]);
                            const addMenuRect = document.querySelector("#ovl .proj-menu").getBoundingClientRect();
                            closeMenu();
                            const btnBackdrop = getComputedStyle(circs[0]).backdropFilter || getComputedStyle(circs[0]).webkitBackdropFilter || "";
                            const tabsBg = getComputedStyle(tabsEl).backgroundColor;
                            // 1.6.51: exposed Select button inside unified top-right glass capsule + centered title
                            const selBtn = barEl.querySelector(".proj-end .proj-sel");
                            const endEl = barEl.querySelector(".proj-end");
                            const endBackdrop = getComputedStyle(endEl).backdropFilter || getComputedStyle(endEl).webkitBackdropFilter || "";
                            const selLabel = selBtn ? selBtn.textContent.trim() : "";
                            const selDisabledWithItems = selBtn ? selBtn.disabled : true;
                            const h1El = barEl.querySelector("h1");
                            const moreR = circs[0].getBoundingClientRect();
                            const h1R = h1El.getBoundingClientRect();
                            const endR = endEl.getBoundingClientRect();
                            const layout430 = {
                                centerDelta: Math.abs((h1R.left + h1R.right) / 2 - window.innerWidth / 2),
                                leftGap: Math.round(h1R.left - moreR.right),
                                rightGap: Math.round(endR.left - h1R.right),
                            };
                            // Tap Select -> enters existing multi-select mode cleanly
                            selBtn.click();
                            const selBarNow = document.querySelector(".pg:not([hidden]) > .pbar .projbar.projbar-float");
                            const selModeEntered = !!cur().selecting && !!document.querySelector(".pg:not([hidden]) .projselectbar")
                                && (selBarNow.textContent.includes("取消") && selBarNow.textContent.includes("全选"));
                            exitProjSelect();
                            // Empty projects -> Select button disabled
                            const savedProjects = S.projects;
                            S.projects = [];
                            render();
                            const selDisabledEmpty = !!document.querySelector(".pg:not([hidden]) > .pbar .proj-end .proj-sel")?.disabled;
                            S.projects = savedProjects;
                            render();
                            return {
                                bottom0, bottom34, rects, padBottom,
                                lastBottom: Math.round(lastRect.bottom),
                                tabsTop: Math.round(tabsRect.top),
                                tabsBottomEdge: Math.round(window.innerHeight - tabsRect.bottom),
                                tabsParentId, belowTabsBg, tabsBg,
                                mainBtns, soloGap, soloAlignedBottom, soloHasGearSvg, soloAria,
                                mainBackdrop, soloBackdrop, optLensOff, optSoloOn, optTitle, appsTitle,
                                barTop0, barTopMid,
                                moreMenuGap: Math.round(moreMenuRect.top - moreBtnRect.bottom),
                                addMenuGap: Math.round(addMenuRect.top - addBtnRect.bottom),
                                btnBackdrop,
                                endBackdrop, selLabel, selDisabledWithItems, layout430, selModeEntered, selDisabledEmpty,
                                inPbar: !!(barEl && barEl.closest(".pbar")),
                                notInSc: !!(barEl && !barEl.closest(".sc")),
                            };
                        }""")
                        self.assertEqual(res["bottom0"], "20px")
                        self.assertEqual(res["bottom34"], "24px")
                        self.assertEqual(res["tabsBottomEdge"], 24)
                        self.assertEqual(res["padBottom"], "112px")
                        self.assertEqual(res["tabsParentId"], "app")
                        self.assertEqual(res["tabsBg"], "rgba(0, 0, 0, 0)")
                        self.assertEqual(res["mainBtns"], [
                            {"tab": "featured", "text": "精选"},
                            {"tab": "projects", "text": "项目"},
                            {"tab": "apps", "text": "应用"},
                        ])
                        self.assertEqual(res["soloGap"], 12)
                        self.assertTrue(res["soloAlignedBottom"])
                        self.assertTrue(res["soloHasGearSvg"])
                        self.assertEqual(res["soloAria"], "设置")
                        self.assertTrue(res["optLensOff"])
                        self.assertTrue(res["optSoloOn"])
                        self.assertEqual(res["optTitle"], "设置")
                        self.assertEqual(res["appsTitle"], "应用")
                        self.assertTrue(res["inPbar"])
                        self.assertTrue(res["notInSc"])
                        self.assertEqual(res["barTop0"], res["barTopMid"])
                        self.assertEqual(res["moreMenuGap"], 8)
                        self.assertEqual(res["addMenuGap"], 8)
                        self.assertIn("blur(", res["mainBackdrop"])
                        self.assertIn("blur(", res["soloBackdrop"])
                        self.assertIn("blur(", res["btnBackdrop"])
                        self.assertIn("blur(", res["endBackdrop"])
                        self.assertEqual(res["selLabel"], "选择")
                        self.assertFalse(res["selDisabledWithItems"])
                        self.assertTrue(res["selModeEntered"])
                        self.assertTrue(res["selDisabledEmpty"])
                        self.assertLessEqual(res["layout430"]["centerDelta"], 2)
                        self.assertGreater(res["layout430"]["leftGap"], 8)
                        self.assertGreater(res["layout430"]["rightGap"], 8)
                        # Narrow screen 375px check: title still centered without colliding with More or Select/+ capsule
                        page.set_viewport_size({"width": 375, "height": 812})
                        page.wait_for_timeout(120)
                        layout375 = page.evaluate("""() => {
                            const bar = document.querySelector(".pg:not([hidden]) > .pbar .projbar.projbar-home");
                            const moreR = bar.querySelector(".circ").getBoundingClientRect();
                            const h1R = bar.querySelector("h1").getBoundingClientRect();
                            const endR = bar.querySelector(".proj-end").getBoundingClientRect();
                            return {
                                centerDelta: Math.abs((h1R.left + h1R.right) / 2 - window.innerWidth / 2),
                                leftGap: Math.round(h1R.left - moreR.right),
                                rightGap: Math.round(endR.left - h1R.right),
                                overflow: bar.scrollWidth > bar.clientWidth,
                            };
                        }""")
                        self.assertLessEqual(layout375["centerDelta"], 2)
                        self.assertGreater(layout375["leftGap"], 8)
                        self.assertGreater(layout375["rightGap"], 8)
                        self.assertFalse(layout375["overflow"])
                        # Identical tab bar geometry across all 4 tabs
                        first = res["rects"]["featured"]
                        for tname in ("projects", "apps", "options"):
                            self.assertEqual(res["rects"][tname], first, f"tab {tname} drifted: {res['rects']}")
                        # Last item scrolled cleanly above the raised floating tab bar
                        self.assertLessEqual(res["lastBottom"], res["tabsTop"], f"last row overlapped tabs: {res}")
                        self.assertEqual(page_errors, [], f"page errors: {page_errors}")
                        self.assertEqual(console_errors, [], f"console errors: {console_errors}")
                        self.assertEqual(bad_responses, [], f"bad HTTP responses: {bad_responses}")
                    finally:
                        browser.close()
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.write("\n")
                        proc.stdin.flush()
                    except OSError:
                        pass
                    proc.stdin.close()
                proc.wait(timeout=10)

    def test_default_launch_opens_projects_tab(self):
        chrome = shutil.which("chromium") or "/usr/bin/chromium"
        if not os.path.isfile(chrome):
            self.skipTest("chromium not installed")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")

        server_code = r"""
import json, os, sys
from baristore import app as app_mod, web
home = os.environ["BARISTORE_HOME"]
os.makedirs(home, exist_ok=True)
with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
    json.dump({"setup_done": True, "language": "zh", "theme": "dark", "oled": False}, f)
a = app_mod.App(reading=True)
key = "defproj012345678"
w = web.Web(a, 0, key, on_quit=lambda: None)
w.start()
port = w.server.server_address[1]
w.port = port
print(f"http://127.0.0.1:{port}/{key}", flush=True)
try:
    sys.stdin.readline()
finally:
    w.stop()
"""
        with tempfile.TemporaryDirectory(prefix="bs_defproj_") as td:
            env = os.environ.copy()
            env["BARISTORE_HOME"] = td
            env["PYTHONPATH"] = ROOT + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            proc = subprocess.Popen(
                [sys.executable, "-c", server_code],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env=env, cwd=ROOT,
            )
            try:
                base = proc.stdout.readline().strip()
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, executable_path=chrome, args=["--no-sandbox"])
                    try:
                        def patch_state(route):
                            resp = route.fetch()
                            data = resp.json()
                            if isinstance(data, dict) and data.get("setup"):
                                data["setup"]["paired"] = True
                                data["setup"]["signed_in"] = True
                                data["setup"]["wifi"] = True
                                data["setup"]["loopback"] = True
                                data["setup"]["enterprise"] = [{
                                    "serial": "ENT1", "name": "Enterprise", "team": "ENT", "expires": "2027-01-01"
                                }]
                                data["settings"]["setup_done"] = True
                                data["settings"]["language"] = "zh"
                                data["projects"] = [
                                    {"id": "p-1", "path": "/tmp/a.ipa", "filename": "MG_Live_5.1.ipa",
                                     "name": "MG Live", "bundle_id": "com.saicmotor.mgapp", "version": "5.1.0",
                                     "size": 185000000, "icon_url": "", "info": {"extensions": [], "removable": True}},
                                ]
                                data["project_downloads"] = []
                            route.fulfill(response=resp, json=data)

                        # 1) Mobile cold start: lands directly on Projects with lens aligned
                        ctx = browser.new_context(viewport={"width": 430, "height": 932})
                        page = ctx.new_page()
                        page_errors, console_errors, bad_responses = [], [], []
                        page.on("pageerror", lambda e: page_errors.append(str(e)))
                        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)
                        page.route("**/api/state*", patch_state)
                        page.goto(base + "/", wait_until="networkidle", timeout=15000)
                        page.wait_for_timeout(450)

                        cold = page.evaluate("""() => {
                            const activeBtn = document.querySelector('#tabs .tabs-main button.on');
                            const lens = document.querySelector('#tabs .lens');
                            const btnR = activeBtn?.getBoundingClientRect();
                            const lensR = lens?.getBoundingClientRect();
                            const h1 = document.querySelector('.pg:not([hidden]) h1');
                            return {
                                tab,
                                h1Text: h1?.textContent?.trim() || '',
                                activeTab: activeBtn?.dataset?.t || '',
                                ariaCurrent: activeBtn?.getAttribute('aria-current') || '',
                                lensOff: !!lens?.classList.contains('off'),
                                leftDelta: (btnR && lensR) ? Math.abs(btnR.left - lensR.left) : 999,
                                widthDelta: (btnR && lensR) ? Math.abs(btnR.width - lensR.width) : 999,
                                projRows: document.querySelectorAll('.pg:not([hidden]) .projrow').length,
                            };
                        }""")
                        self.assertEqual(cold["tab"], "projects")
                        self.assertEqual(cold["h1Text"], "项目")
                        self.assertEqual(cold["activeTab"], "projects")
                        self.assertEqual(cold["ariaCurrent"], "page")
                        self.assertFalse(cold["lensOff"])
                        self.assertLessEqual(cold["leftDelta"], 1.5, f"lens misaligned: {cold}")
                        self.assertLessEqual(cold["widthDelta"], 1.5, f"lens width mismatch: {cold}")
                        self.assertEqual(cold["projRows"], 1)

                        # Explicit switching to other tabs still works cleanly
                        for tname, expected_title in (("featured", "精选"), ("apps", "应用"), ("options", "设置")):
                            page.evaluate(f"() => switchTab('{tname}')")
                            page.wait_for_timeout(180)
                            st = page.evaluate("""() => ({
                                tab,
                                h1: document.querySelector('.pg:not([hidden]) h1')?.textContent?.trim() || '',
                                lensOff: !!document.querySelector('#tabs .lens')?.classList.contains('off'),
                                onBtn: document.querySelector('#tabs button.on')?.dataset?.t || '',
                            })""")
                            self.assertEqual(st["tab"], tname)
                            self.assertEqual(st["onBtn"], tname)
                            self.assertEqual(st["h1"], expected_title)
                            self.assertEqual(st["lensOff"], tname == "options")

                        # 2) Session nav restore still honors explicit saved tab (featured)
                        ctx.close()
                        restore_ctx = browser.new_context(viewport={"width": 430, "height": 932})
                        restore_ctx.add_init_script("""
                            if (!sessionStorage.getItem('__test_seeded')) {
                                sessionStorage.setItem('__test_seeded', '1');
                                sessionStorage.setItem('nav', JSON.stringify({
                                    tab: 'featured', exit: false, stacks: { featured: [{ kind: 'home', y: 0 }] }
                                }));
                            }
                        """)
                        rpage = restore_ctx.new_page()
                        rpage.on("pageerror", lambda e: page_errors.append(str(e)))
                        rpage.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        rpage.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)
                        rpage.route("**/api/state*", patch_state)
                        rpage.goto(base + "/", wait_until="networkidle", timeout=15000)
                        rpage.wait_for_timeout(300)
                        self.assertEqual(rpage.evaluate("() => tab"), "featured")
                        self.assertEqual(rpage.evaluate("() => document.querySelector('#tabs .tabs-main button.on')?.dataset?.t"), "featured")
                        restore_ctx.close()

                        # 3) iPad/wide cold start: sidebar highlights projects
                        ipad_ctx = browser.new_context(viewport={"width": 1024, "height": 768})
                        ipad_page = ipad_ctx.new_page()
                        ipad_page.on("pageerror", lambda e: page_errors.append(str(e)))
                        ipad_page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        ipad_page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)
                        ipad_page.route("**/api/state*", patch_state)
                        ipad_page.goto(base + "/", wait_until="networkidle", timeout=15000)
                        ipad_page.wait_for_timeout(400)
                        ipad = ipad_page.evaluate("""() => ({
                            tab,
                            sideOn: document.querySelector('#side .it.on')?.dataset?.t || '',
                            sideAria: document.querySelector('#side .it.on')?.getAttribute('aria-current') || '',
                            h1: document.querySelector('.pg:not([hidden]) h1')?.textContent?.trim() || '',
                        })""")
                        self.assertEqual(ipad["tab"], "projects")
                        self.assertEqual(ipad["sideOn"], "projects")
                        self.assertEqual(ipad["sideAria"], "page")
                        self.assertEqual(ipad["h1"], "项目")
                        ipad_ctx.close()

                        self.assertEqual(page_errors, [], f"page errors: {page_errors}")
                        self.assertEqual(console_errors, [], f"console errors: {console_errors}")
                        self.assertEqual(bad_responses, [], f"bad HTTP responses: {bad_responses}")
                    finally:
                        browser.close()
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.write("\n")
                        proc.stdin.flush()
                    except OSError:
                        pass
                    proc.stdin.close()
                proc.wait(timeout=10)

    def test_swipe_left_delete_with_double_confirmation(self):
        # Verify all 9 language catalogs contain the confirmation keys with identical placeholders
        lang_dir = os.path.join(ROOT, "baristore", "lang")
        for fn in sorted(os.listdir(lang_dir)):
            if not fn.endswith(".json"):
                continue
            with open(os.path.join(lang_dir, fn), encoding="utf-8") as f:
                d = json.load(f)
            for key in (
                "Delete {0} ({1}) and its saved IPA file from Projects? This cannot be undone. Installed apps and signed packages stay untouched.",
                "Delete all {1} versions of {0}?",
                "Delete all {1} saved IPA files for {0} from Projects? This cannot be undone. Installed apps and signed packages stay untouched.",
            ):
                self.assertIn(key, d, f"missing {key!r} in {fn}")

        store_js = read_page("store.js")
        self.assertNotIn("projHoldTimer", store_js)
        self.assertNotIn("openProjHoldConfirm", store_js)
        self.assertNotIn('addEventListener("contextmenu"', store_js)
        self.assertIn('class="swipe projkid-swipe"', store_js)
        self.assertIn('data-proj-id="grp:', store_js)

        screens_css = read_page("screens.css")
        self.assertIn(".projcard .projgrp-kids .swipe", screens_css)
        self.assertIn(".projcard .swipe .rowacts .del", screens_css)

        chrome = shutil.which("chromium") or "/usr/bin/chromium"
        if not os.path.isfile(chrome):
            self.skipTest("chromium not installed")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")

        server_code = r"""
import json, os, sys
from baristore import app as app_mod, projects, web
home = os.environ["BARISTORE_HOME"]
os.makedirs(home, exist_ok=True)
with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
    json.dump({"setup_done": True, "language": "zh", "theme": "dark", "oled": False}, f)
projects.save_prefs(group_same=True)
a = app_mod.App(reading=True)
for ipa in json.loads(os.environ["TEST_IPAS"]):
    r = projects.adopt(ipa["path"], filename=ipa["filename"], source="file")
    assert r.get("id"), f"failed to seed project {ipa}: {r}"
key = "swipedel01234567"
w = web.Web(a, 0, key, on_quit=lambda: None)
w.start()
port = w.server.server_address[1]
w.port = port
print(f"http://127.0.0.1:{port}/{key}", flush=True)
try:
    sys.stdin.readline()
finally:
    w.stop()
"""
        with tempfile.TemporaryDirectory(prefix="bs_swipe_del_") as td:
            specs = [
                ("Awe_1.1.8.ipa", "Awe", "com.example.awe", "1.1.8"),
                ("Awe_1.1.2.ipa", "Awe", "com.example.awe", "1.1.2"),
                ("jinsb_2.6.0.ipa", "jinsb", "com.example.jinsb", "2.6.0"),
                ("Coda_1.7.4.ipa", "Coda", "com.example.coda", "1.7.4"),
                ("Coda_1.7.3.ipa", "Coda", "com.example.coda", "1.7.3"),
                ("Coda_1.7.2.ipa", "Coda", "com.example.coda", "1.7.2"),
            ]
            ipas = []
            for fn, name, bid, ver in specs:
                p_ipa = os.path.join(td, fn)
                make_test_ipa(p_ipa, name=name, bundle_id=bid, version=ver)
                ipas.append({"filename": fn, "path": p_ipa})

            env = os.environ.copy()
            env["BARISTORE_HOME"] = td
            env["TEST_IPAS"] = json.dumps(ipas)
            env["PYTHONPATH"] = ROOT + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            proc = subprocess.Popen(
                [sys.executable, "-c", server_code],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env=env, cwd=ROOT,
            )
            try:
                base = proc.stdout.readline().strip()
                if not base.startswith("http://127.0.0.1:"):
                    err = proc.stderr.read() if proc.poll() is not None else ""
                    self.fail(f"server failed: {base!r} {err}")
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, executable_path=chrome, args=["--no-sandbox"])
                    try:
                        ctx = browser.new_context(viewport={"width": 430, "height": 932})
                        page = ctx.new_page()
                        page_errors, console_errors, bad_responses = [], [], []
                        page.on("pageerror", lambda e: page_errors.append(str(e)))
                        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)

                        def patch_state(route):
                            resp = route.fetch()
                            data = resp.json()
                            if isinstance(data, dict) and data.get("setup"):
                                data["setup"]["paired"] = True
                                data["setup"]["signed_in"] = True
                                data["setup"]["wifi"] = True
                                data["setup"]["loopback"] = True
                                data["setup"]["enterprise"] = [{
                                    "serial": "ENT1", "name": "Enterprise", "team": "ENT", "expires": "2027-01-01"
                                }]
                                data["settings"]["setup_done"] = True
                                data["settings"]["language"] = "zh"
                            route.fulfill(response=resp, json=data)

                        page.route("**/api/state*", patch_state)
                        page.goto(base + "/", wait_until="networkidle", timeout=15000)
                        page.wait_for_timeout(450)

                        page.evaluate("""async () => {
                            await useLanguage("zh");
                            tab = "projects";
                            render();
                        }""")
                        page.wait_for_timeout(200)
                        self.assertEqual(page.evaluate("() => S.projects.length"), 6)

                        def swipe_drag(selector, dx=-110, dy=0):
                            box = page.locator(selector).first.bounding_box()
                            self.assertIsNotNone(box, f"selector not visible: {selector}")
                            sx = box["x"] + box["width"] * 0.72
                            sy = box["y"] + box["height"] / 2
                            page.mouse.move(sx, sy)
                            page.mouse.down()
                            page.mouse.move(sx + dx, sy + dy, steps=8)
                            page.mouse.up()
                            page.wait_for_timeout(380)

                        def swipe_touch(selector, dx=-110, dy=0):
                            return page.evaluate("""({sel, dx, dy}) => {
                                const el = document.querySelector(sel);
                                if (!el) return false;
                                const r = el.getBoundingClientRect();
                                const sx = r.left + r.width * 0.72, sy = r.top + r.height / 2;
                                const mk = (x, y) => new Touch({ identifier: 1, target: el, clientX: x, clientY: y, pageX: x, pageY: y });
                                el.dispatchEvent(new TouchEvent('touchstart', { bubbles: true, cancelable: true, touches: [mk(sx, sy)], changedTouches: [mk(sx, sy)] }));
                                for (let i = 1; i <= 6; i++) {
                                    const nx = sx + dx * i / 6, ny = sy + dy * i / 6;
                                    el.dispatchEvent(new TouchEvent('touchmove', { bubbles: true, cancelable: true, touches: [mk(nx, ny)], changedTouches: [mk(nx, ny)] }));
                                }
                                el.dispatchEvent(new TouchEvent('touchend', { bubbles: true, cancelable: true, touches: [], changedTouches: [mk(sx + dx, sy + dy)] }));
                                return true;
                            }""", {"sel": selector, "dx": dx, "dy": dy})

                        # 1) Long-press (600ms) and contextmenu must NO LONGER trigger delete confirmation
                        jbox = page.locator('.projlist .projrow[data-name="jinsb"]').bounding_box()
                        page.mouse.move(jbox["x"] + jbox["width"] / 2, jbox["y"] + jbox["height"] / 2)
                        page.mouse.down()
                        page.wait_for_timeout(600)
                        self.assertIsNone(page.evaluate("() => document.querySelector('#ovl .alert')"))
                        page.mouse.up()
                        page.wait_for_timeout(120)
                        if page.evaluate("() => cur().kind") != "home":
                            page.evaluate("() => goBack()")
                            page.wait_for_function("() => !slide?.anims && !touch?.mode", timeout=3000)
                            page.wait_for_timeout(100)
                        page.locator('.projlist .projrow[data-group-name="Coda"]').dispatch_event("contextmenu")
                        page.wait_for_timeout(150)
                        self.assertIsNone(page.evaluate("() => document.querySelector('#ovl .alert')"))

                        # 2) Vertical scroll gesture and rightward swipe must NOT open swipe delete
                        swipe_drag('.projlist .projrow[data-name="jinsb"]', dx=-12, dy=-80)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 0)
                        swipe_drag('.projlist .projrow[data-name="jinsb"]', dx=100, dy=0)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 0)

                        # 3) Multi-select and reorder modes disable swipe delete
                        page.evaluate("() => { projMenuPick('select'); }")
                        page.wait_for_timeout(100)
                        self.assertEqual(page.locator('.projlist .swipe').count(), 0)
                        page.evaluate("() => { exitProjSelect(); }")
                        page.wait_for_timeout(100)
                        page.evaluate("() => { projMenuPick('reorder'); }")
                        page.wait_for_timeout(100)
                        self.assertEqual(page.locator('.projlist .swipe').count(), 0)
                        page.evaluate("() => { exitProjReorder(false); }")
                        page.wait_for_timeout(100)

                        # 4) Single ordinary row (jinsb): left-swipe via pointer reveals red 删除 aligned with row height
                        swipe_drag('.projlist .projrow[data-name="jinsb"]', dx=-120)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 1)
                        geom_single = page.evaluate("""() => {
                            const w = document.querySelector('.projlist .swipe.open');
                            const r = w.getBoundingClientRect();
                            const del = w.querySelector('.rowacts .del');
                            const dr = del.getBoundingClientRect();
                            return { wrapH: Math.round(r.height), delH: Math.round(dr.height), delText: del.textContent.trim(), delW: Math.round(dr.width) };
                        }""")
                        self.assertEqual(geom_single["delText"], "删除")
                        self.assertGreaterEqual(geom_single["delW"], 80)
                        self.assertLessEqual(abs(geom_single["wrapH"] - geom_single["delH"]), 2)
                        page.screenshot(path="/tmp/bs_1656_swipe_single_dark.png")

                        # Tap open row body -> closes ONLY, does NOT navigate to detail page
                        jbox_open = page.locator('.projlist .projrow[data-name="jinsb"]').bounding_box()
                        page.mouse.click(jbox_open["x"] + 60, jbox_open["y"] + jbox_open["height"] / 2)
                        page.wait_for_timeout(200)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 0)
                        self.assertEqual(page.evaluate("() => cur().kind"), "home")

                        # Open jinsb again, then tap Coda group row -> closes jinsb without expanding Coda
                        swipe_drag('.projlist .projrow[data-name="jinsb"]', dx=-120)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 1)
                        page.locator('.projlist .projrow[data-group-name="Coda"]').click()
                        page.wait_for_timeout(180)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 0)
                        self.assertEqual(page.locator('.projlist .projrow[data-group-name="Coda"]').get_attribute("aria-expanded"), "false")

                        # Open jinsb via touch swipe, then scroll -> closes automatically
                        self.assertTrue(swipe_touch('.projlist .projrow[data-name="jinsb"]', dx=-120))
                        page.wait_for_timeout(250)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 1)
                        page.evaluate("""() => {
                            document.dispatchEvent(new Event('scroll', { bubbles: true }));
                        }""")
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 0)

                        # Swipe jinsb -> click red 删除 -> verify double confirm -> cancel -> swipe -> confirm delete
                        swipe_drag('.projlist .projrow[data-name="jinsb"]', dx=-120)
                        page.locator('.projlist .swipe.open .rowacts .del').click()
                        page.wait_for_timeout(180)
                        solo_alert = page.evaluate("""() => ({
                            title: document.querySelector('#ovl .alert h3')?.textContent?.trim() || '',
                            msg: document.querySelector('#ovl .alert p')?.textContent?.trim() || '',
                            curKind: cur().kind,
                        })""")
                        self.assertEqual(solo_alert["title"], "删除项目？")
                        self.assertIn("jinsb", solo_alert["msg"])
                        self.assertIn("2.6.0", solo_alert["msg"])
                        self.assertIn("不可撤销", solo_alert["msg"])
                        self.assertEqual(solo_alert["curKind"], "home")
                        page.locator('#ovl .alert button', has_text="取消").click()
                        page.wait_for_timeout(120)
                        self.assertEqual(page.evaluate("() => S.projects.filter(x => x.name === 'jinsb').length"), 1)

                        swipe_drag('.projlist .projrow[data-name="jinsb"]', dx=-120)
                        page.locator('.projlist .swipe.open .rowacts .del').click()
                        page.wait_for_timeout(180)
                        page.locator('#ovl .alert button.bad').click()
                        page.wait_for_timeout(350)
                        self.assertEqual(page.evaluate("() => S.projects.filter(x => x.name === 'jinsb').length"), 0)

                        # 5) Expand Awe group and verify single child version left-swipe delete
                        page.locator('.projlist .projrow[data-group-name="Awe"]').click()
                        page.wait_for_timeout(180)
                        self.assertEqual(page.locator('.projlist .projgrp-kid[data-name="Awe"]').count(), 2)

                        swipe_drag('.projlist .projgrp-kid[data-name="Awe"][data-version="1.1.2"]', dx=-120)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 1)
                        # Mutex check: swiping Coda group closes Awe child row
                        swipe_drag('.projlist .projrow[data-group-name="Coda"]', dx=-120)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 1)
                        self.assertEqual(page.locator('.projlist .swipe.open').get_attribute("data-proj-id"), "grp:com.example.coda")

                        # Back to Awe child 1.1.2 for screenshot & delete confirmation
                        swipe_drag('.projlist .projgrp-kid[data-name="Awe"][data-version="1.1.2"]', dx=-120)
                        geom_kid = page.evaluate("""() => {
                            const w = document.querySelector('.projlist .swipe.open');
                            const r = w.getBoundingClientRect();
                            const dr = w.querySelector('.rowacts .del').getBoundingClientRect();
                            return { wrapH: Math.round(r.height), delH: Math.round(dr.height), bg: getComputedStyle(w.querySelector('.li')).backgroundColor };
                        }""")
                        self.assertLessEqual(abs(geom_kid["wrapH"] - geom_kid["delH"]), 2)
                        page.screenshot(path="/tmp/bs_1656_swipe_kid_dark.png")

                        page.locator('.projlist .swipe.open .rowacts .del').click()
                        page.wait_for_timeout(180)
                        kid_alert = page.evaluate("""() => ({
                            title: document.querySelector('#ovl .alert h3')?.textContent?.trim() || '',
                            msg: document.querySelector('#ovl .alert p')?.textContent?.trim() || '',
                        })""")
                        self.assertEqual(kid_alert["title"], "删除项目？")
                        self.assertIn("Awe", kid_alert["msg"])
                        self.assertIn("1.1.2", kid_alert["msg"])
                        self.assertNotIn("<bdi", kid_alert["msg"])
                        self.assertIn("不可撤销", kid_alert["msg"])
                        page.locator('#ovl .alert button', has_text="取消").click()
                        page.wait_for_timeout(120)
                        self.assertEqual(page.evaluate("() => S.projects.filter(x => x.name === 'Awe').length"), 2)

                        swipe_drag('.projlist .projgrp-kid[data-name="Awe"][data-version="1.1.2"]', dx=-120)
                        page.locator('.projlist .swipe.open .rowacts .del').click()
                        page.wait_for_timeout(180)
                        page.locator('#ovl .alert button.bad').click()
                        page.wait_for_timeout(350)
                        self.assertEqual(page.evaluate("() => S.projects.filter(x => x.name === 'Awe').map(x => x.version)"), ["1.1.8"])

                        # 6) Multi-version group header (Coda, 3 versions): collapsed left-swipe, dark & light screenshots,
                        #    confirm deletes entire group and cleans expanded state
                        self.assertEqual(page.locator('.projlist .projrow[data-group-name="Coda"]').get_attribute("aria-expanded"), "false")
                        swipe_drag('.projlist .projrow[data-group-name="Coda"]', dx=-120)
                        self.assertEqual(page.locator('.projlist .swipe.open').count(), 1)
                        page.screenshot(path="/tmp/bs_1656_swipe_group_dark.png")

                        # OLED theme check
                        page.evaluate("""() => { S.settings.theme = "dark"; S.settings.oled = true; applyTheme(); }""")
                        page.wait_for_timeout(120)
                        oled_bg = page.evaluate("""() => getComputedStyle(document.documentElement).backgroundColor""")
                        self.assertEqual(oled_bg, "rgb(0, 0, 0)")

                        # Light mode screenshot of swiped group header
                        page.evaluate("""() => { S.settings.theme = "light"; S.settings.oled = false; applyTheme(); }""")
                        page.wait_for_timeout(150)
                        page.screenshot(path="/tmp/bs_1656_swipe_group_light.png")

                        # Switch back to dark for group confirmation dialog screenshot
                        page.evaluate("""() => { S.settings.theme = "dark"; S.settings.oled = false; applyTheme(); }""")
                        page.wait_for_timeout(120)
                        page.locator('.projlist .swipe.open .rowacts .del').click()
                        page.wait_for_timeout(180)
                        grp_alert = page.evaluate("""() => ({
                            title: document.querySelector('#ovl .alert h3')?.textContent?.trim() || '',
                            msg: document.querySelector('#ovl .alert p')?.textContent?.trim() || '',
                            expanded: document.querySelector('.projlist .projrow[data-group-name="Coda"]')?.getAttribute('aria-expanded'),
                        })""")
                        self.assertEqual(grp_alert["title"], "删除“Coda”的全部 3 个版本？")
                        self.assertIn("Coda", grp_alert["msg"])
                        self.assertIn("3", grp_alert["msg"])
                        self.assertIn("不可撤销", grp_alert["msg"])
                        self.assertEqual(grp_alert["expanded"], "false")
                        page.screenshot(path="/tmp/bs_1656_confirm_group_dark.png")

                        # Cancel keeps all 3 Coda versions
                        page.locator('#ovl .alert button', has_text="取消").click()
                        page.wait_for_timeout(120)
                        self.assertEqual(page.evaluate("() => S.projects.filter(x => x.name === 'Coda').length"), 3)

                        # Expand Coda group and swipe its header open while expanded, then confirm delete all 3
                        page.locator('.projlist .projrow[data-group-name="Coda"]').click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projlist .projrow[data-group-name="Coda"]').get_attribute("aria-expanded"), "true")
                        swipe_drag('.projlist .projrow[data-group-name="Coda"]', dx=-120)
                        page.locator('.projlist .swipe.open .rowacts .del').click()
                        page.wait_for_timeout(180)
                        page.locator('#ovl .alert button.bad').click()
                        page.wait_for_timeout(400)
                        remaining = page.evaluate("() => S.projects.map(x => `${x.name}:${x.version}`)")
                        self.assertEqual(remaining, ["Awe:1.1.8"])
                        self.assertFalse(page.evaluate("() => !!(cur().expanded && cur().expanded['com.example.coda'])"))

                        self.assertEqual(page_errors, [], f"page errors: {page_errors}")
                        self.assertEqual(console_errors, [], f"console errors: {console_errors}")
                        self.assertEqual(bad_responses, [], f"bad HTTP responses: {bad_responses}")
                    finally:
                        browser.close()
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.write("\n")
                        proc.stdin.flush()
                    except OSError:
                        pass
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                proc.wait(timeout=10)

    def test_select_mode_preserves_grouping_and_tri_state(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright not installed")
        chrome = shutil.which("chromium") or "/usr/bin/chromium"
        if not os.path.exists(chrome):
            self.skipTest("chromium not installed")

        server_code = r"""
import json, os, sys
from baristore import app as app_mod, projects, web

home = os.environ["BARISTORE_HOME"]
os.makedirs(home, exist_ok=True)
with open(os.path.join(home, "settings.json"), "w", encoding="utf-8") as f:
    json.dump({"setup_done": True, "language": "zh", "theme": "dark", "oled": False}, f)
projects.save_prefs(group_same=True)

a = app_mod.App(reading=True)
for ipa in json.loads(os.environ["TEST_IPAS"]):
    projects.adopt(ipa["path"], filename=ipa["filename"], source="file")

key = "selgrp0123456789"
w = web.Web(a, 0, key, on_quit=lambda: None)
w.start()
w.port = w.server.server_address[1]
print(f"http://127.0.0.1:{w.port}/{key}", flush=True)
sys.stdin.readline()
w.stop()
"""
        with tempfile.TemporaryDirectory() as td:
            ipas = []
            specs = [
                ("Facet_0.4.12.ipa", "Facet", "com.huami.facet", "0.4.12"),
                ("Facet_0.4.9.ipa", "Facet", "com.huami.facet", "0.4.9"),
                ("Coda_0.1.36.ipa", "Coda", "wow.caicai.coda", "0.1.36"),
                ("Coda_0.1.35.ipa", "Coda", "wow.caicai.coda", "0.1.35"),
                ("Coda_0.1.34.ipa", "Coda", "wow.caicai.coda", "0.1.34"),
                ("jinsb_2.6.0.ipa", "jinsb", "com.example.jinsb", "2.6.0"),
            ]
            for fn, name, bid, ver in specs:
                p = os.path.join(td, fn)
                make_test_ipa(p, name, bid, ver)
                ipas.append({"filename": fn, "path": p})

            env = os.environ.copy()
            env["BARISTORE_HOME"] = td
            env["TEST_IPAS"] = json.dumps(ipas)
            env["PYTHONPATH"] = ROOT + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            proc = subprocess.Popen(
                [sys.executable, "-c", server_code],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, env=env, cwd=ROOT,
            )
            try:
                base = proc.stdout.readline().strip()
                if not base.startswith("http://127.0.0.1:"):
                    err = proc.stderr.read() if proc.poll() is not None else ""
                    self.fail(f"server failed: {base!r} {err}")
                with sync_playwright() as p:
                    browser = p.chromium.launch(headless=True, executable_path=chrome, args=["--no-sandbox"])
                    try:
                        ctx = browser.new_context(viewport={"width": 430, "height": 932})
                        page = ctx.new_page()
                        page_errors, console_errors, bad_responses = [], [], []
                        page.on("pageerror", lambda e: page_errors.append(str(e)))
                        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                        page.on("response", lambda r: bad_responses.append(f"{r.status} {r.url}") if r.status >= 400 else None)

                        def patch_state(route):
                            resp = route.fetch()
                            data = resp.json()
                            if isinstance(data, dict) and data.get("setup"):
                                data["setup"]["paired"] = True
                                data["setup"]["signed_in"] = True
                                data["setup"]["wifi"] = True
                                data["setup"]["loopback"] = True
                                data["setup"]["enterprise"] = [{
                                    "serial": "ENT1", "name": "Enterprise", "team": "ENT", "expires": "2027-01-01"
                                }]
                                data["settings"]["setup_done"] = True
                                data["settings"]["language"] = "zh"
                            route.fulfill(response=resp, json=data)

                        page.route("**/api/state*", patch_state)
                        page.goto(base + "/", wait_until="networkidle", timeout=15000)
                        page.wait_for_timeout(450)
                        page.evaluate("""async () => {
                            await useLanguage("zh");
                            tab = "projects";
                            render();
                        }""")
                        page.wait_for_timeout(200)
                        self.assertEqual(page.evaluate("() => S.projects.length"), 6)
                        self.assertEqual(page.locator('.projlist .projcard').count(), 3)

                        # Expand Facet in normal mode, keep Coda collapsed
                        page.locator('.projlist .projrow[data-group-name="Facet"]').click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projlist .projgrp-kid[data-name="Facet"]').count(), 2)

                        # Enter select mode: grouping & Facet expansion MUST remain intact, NO swipe wrappers
                        page.locator('.projbar .proj-sel').click()
                        page.wait_for_timeout(200)
                        self.assertEqual(page.locator('.projlist .projcard').count(), 3)
                        self.assertEqual(page.locator('.projlist .swipe').count(), 0)
                        self.assertEqual(page.locator('.projlist .projgrp-kid-sel[data-name="Facet"]').count(), 2)
                        self.assertEqual(page.locator('.projlist .projgrp-tog[data-group-key="com.huami.facet"]').get_attribute("aria-expanded"), "true")
                        self.assertEqual(page.locator('.projlist .projgrp-tog[data-group-key="wow.caicai.coda"]').get_attribute("aria-expanded"), "false")
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 0 项")

                        # Tap collapsed Coda group header -> selects all 3 Coda versions
                        page.locator('.projlist .projgrp-selbtn[data-group-name="Coda"]').click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projlist .projgrp-selbtn[data-group-name="Coda"]').get_attribute("aria-pressed"), "true")
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 3 项")
                        self.assertEqual(page.locator('.projselectbar .grow').inner_text().strip(), "已选 3 项")

                        # Tap one Facet child version -> Facet group enters indeterminate (part) state, count becomes 4
                        page.locator('.projlist .projgrp-kid-sel[data-name="Facet"][data-version="0.4.9"]').click()
                        page.wait_for_timeout(150)
                        facet_btn = page.locator('.projlist .projgrp-selbtn[data-group-name="Facet"]')
                        self.assertEqual(facet_btn.get_attribute("aria-pressed"), "mixed")
                        self.assertEqual(facet_btn.locator('.projchk.part').count(), 1)
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 4 项")
                        page.screenshot(path="/tmp/bs_1657_select_grouped_dark.png")

                        # Check OLED background & scrolled top-bar veil readability
                        page.evaluate("""() => { S.settings.theme = "dark"; S.settings.oled = true; applyTheme(); }""")
                        page.wait_for_timeout(120)
                        self.assertEqual(page.evaluate("() => getComputedStyle(document.documentElement).backgroundColor"), "rgb(0, 0, 0)")
                        page.screenshot(path="/tmp/bs_1657_select_grouped_oled.png")

                        # Light mode screenshot showing grouped full-select + half-select
                        page.evaluate("""() => { S.settings.theme = "light"; S.settings.oled = false; applyTheme(); }""")
                        page.wait_for_timeout(150)
                        page.screenshot(path="/tmp/bs_1657_select_grouped_light.png")

                        # Back to dark, test tapping chevron on Coda toggles expand without changing Coda's selection
                        page.evaluate("""() => { S.settings.theme = "dark"; S.settings.oled = false; applyTheme(); }""")
                        page.wait_for_timeout(100)
                        page.locator('.projlist .projgrp-tog[data-group-key="wow.caicai.coda"]').click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projlist .projgrp-kid-sel[data-name="Coda"]').count(), 3)
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 4 项")

                        # Tapping Facet group header when half-selected selects remaining Facet version (full group select -> 5)
                        facet_btn.click()
                        page.wait_for_timeout(150)
                        self.assertEqual(facet_btn.get_attribute("aria-pressed"), "true")
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 5 项")

                        # Select all / Deselect all button accuracy
                        page.locator('.projbar .proj-act', has_text="全选").click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 6 项")
                        self.assertEqual(page.locator('.projbar .proj-act', has_text="取消全选").count(), 1)
                        page.locator('.projbar .proj-act', has_text="取消全选").click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 0 项")

                        # Select Coda (3 items) + Facet 0.4.9 (1 item) = 4 items, delete selected -> keep Facet 0.4.12 + jinsb
                        page.locator('.projlist .projgrp-selbtn[data-group-name="Coda"]').click()
                        page.locator('.projlist .projgrp-kid-sel[data-name="Facet"][data-version="0.4.9"]').click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.locator('.projbar h1').inner_text().strip(), "已选 4 项")
                        page.locator('.projselectbar button.bad').click()
                        page.wait_for_timeout(180)
                        msg = page.evaluate("() => document.querySelector('#ovl .alert p')?.textContent?.trim() || ''")
                        self.assertIn("4", msg)
                        page.locator('#ovl .alert button.bad').click()
                        page.wait_for_timeout(400)
                        remaining = sorted(page.evaluate("() => S.projects.map(x => `${x.name}:${x.version}`)"))
                        self.assertEqual(remaining, ["Facet:0.4.12", "jinsb:2.6.0"])
                        self.assertFalse(page.evaluate("() => !!cur().selecting"))
                        self.assertFalse(page.evaluate("() => !!(cur().expanded && cur().expanded['com.huami.facet'])"))
                        self.assertFalse(page.evaluate("() => !!(cur().expanded && cur().expanded['wow.caicai.coda'])"))

                        self.assertEqual(page_errors, [], f"page errors: {page_errors}")
                        self.assertEqual(console_errors, [], f"console errors: {console_errors}")
                        self.assertEqual(bad_responses, [], f"bad HTTP responses: {bad_responses}")
                    finally:
                        browser.close()
            finally:
                if proc.stdin:
                    try:
                        proc.stdin.write("\n")
                        proc.stdin.flush()
                    except OSError:
                        pass
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                proc.wait(timeout=10)

if __name__ == "__main__":
    unittest.main()
