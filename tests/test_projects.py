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
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from tests import helpers  # sets BARISTORE_HOME

from baristore import links, projects, state

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "baristore", "page")


def read_page(name):
    with open(os.path.join(PAGE, name), encoding="utf-8") as f:
        return f.read()


def make_test_ipa(path, name="Demo", bundle_id="com.example.demo", version="1.0.0"):
    plist = plistlib.dumps({
        "CFBundleName": name,
        "CFBundleDisplayName": name,
        "CFBundleIdentifier": bundle_id,
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "CFBundleExecutable": "Demo",
    })
    helpers.make_ipa(path, [
        ("Payload/Demo.app/Info.plist", plist, 0o644),
        ("Payload/Demo.app/Demo", helpers.macho(0x4000), 0o755),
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
        self.assertIn('local: () => t("Projects"), addipa: () => t("Projects")', nav)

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
        for label in ('t("Select")', 't("Reorder")', 't("Sort")', 't("Default")',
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


if __name__ == "__main__":
    unittest.main()
