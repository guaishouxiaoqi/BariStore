"""插件注入（实验版 1.6.27，参考 LCSign）：给 Mach-O 加加载命令、.dylib/.deb
插件文件解析、插件存取、Options 透传、装进 IPA 后签名，以及上传接口。

    python3 -I tests/test_inject.py"""
import gzip
import io
import json
import os
import plistlib
import struct
import sys
import tarfile
import unittest
import zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers  # noqa: E402
from helpers import blob_at, fat, identity, macho, make_ipa, scratch  # noqa: E402
from baristore import install, plugins  # noqa: E402
from baristore.sign import bundle, codesign, inject  # noqa: E402


def info(identifier, exe):
    return plistlib.dumps({"CFBundleIdentifier": identifier, "CFBundleExecutable": exe})


def deb_fixture():
    """A .deb (ar archive) whose data.tar.gz carries one .dylib, like
    LCSign's DyKit-1.3.0-rootful.deb."""
    payload = macho(0xC000)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in (("./var/mobile/Library/MobileSubstrate/DynamicLibraries/DyKit.dylib", payload),
                           ("./etc/dykit.conf", b"on")):
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))

    def member(name, data):
        head = ("%-16s%-12d%-6d%-6d%-8d%-10d`\n" % (name, 0, 0, 0, 100644, len(data))).encode()
        return head + data + (b"\n" if len(data) % 2 else b"")

    return b"!<arch>\n" + member("debian-binary/", b"2.0\n") + \
        member("data.tar.gz/", gzip.compress(buf.getvalue())) + member("control.tar.gz/", b"xx")


def tiny_ipa():
    d = scratch("inject")
    src = os.path.join(d, "in.ipa")
    make_ipa(src, [("Payload/A.app/Info.plist", info("com.a", "A"), 0o644),
                   ("Payload/A.app/A", macho(0x8000), 0o755)])
    return d, src


class MachOCommands(unittest.TestCase):
    def test_thin_gets_a_weak_load_and_an_rpath(self):
        out = inject.add_load_commands(macho(0x8000), ["@rpath/DySkin.dylib"], ["@executable_path/Frameworks"])
        self.assertEqual(inject.loaded_libraries(out), ["@rpath/DySkin.dylib", "@executable_path/Frameworks"])
        self.assertEqual(inject.rpaths(out), ["@executable_path/Frameworks"])
        thin = codesign.Thin(out, len(out))          # the signer can still parse it
        self.assertEqual(thin.ncmds, 4)   # __TEXT, __LINKEDIT, the weak load, the rpath

    def test_adding_twice_changes_nothing_the_second_time(self):
        once = inject.add_load_commands(macho(0x8000), ["@rpath/A.dylib"], ["@executable_path/Frameworks"])
        twice = inject.add_load_commands(once, ["@rpath/A.dylib"], ["@executable_path/Frameworks"])
        self.assertEqual(twice, once)

    def test_fat_gets_every_64bit_slice(self):
        out = inject.add_load_commands(fat(macho(0x8000), macho(0x8000)), ["@rpath/A.dylib"], [])
        count = struct.unpack_from(">I", out, 4)[0]
        for i in range(count):
            off, size = struct.unpack_from(">II", out, 8 + i * 20 + 8)
            self.assertEqual(inject.loaded_libraries(out[off:off + size]), ["@rpath/A.dylib"])

    def test_no_room_is_an_error_not_a_guess(self):
        # A binary whose first section starts right after its load commands.
        d = bytearray(macho(0x8000))
        struct.pack_into("<I", d, 32 + 72 + 48, 32 + 224)   # __text offset: no padding left
        with self.assertRaises(inject.InjectError):
            inject.add_load_commands(bytes(d), ["@rpath/A.dylib"], [])


class PluginFiles(unittest.TestCase):
    def test_a_dylib_is_checked(self):
        pairs = inject.plugin_dylibs("DySkin_v1.8.8.dylib", macho(0x8000))
        self.assertEqual([n for n, _ in pairs], ["DySkin_v1.8.8.dylib"])
        with self.assertRaises(inject.InjectError):
            inject.plugin_dylibs("nope.dylib", b"not a library")
        with self.assertRaises(inject.InjectError):
            inject.plugin_dylibs("nope.zip", macho(0x8000))

    def test_a_deb_gives_up_its_dylibs(self):
        pairs = inject.plugin_dylibs("DyKit-1.3.0-rootful.deb", deb_fixture())
        self.assertEqual([n for n, _ in pairs], ["DyKit.dylib"])
        with self.assertRaises(inject.InjectError):
            inject.plugin_dylibs("empty.deb", b"!<arch>\nnothing here")

    def test_saved_plugins_keep_their_original_names(self):
        saved = plugins.save("DySkin_v1.8.8.dylib", macho(0xC000))
        self.assertEqual(saved["kind"], "dylib")
        self.assertEqual(saved["dylibs"][0]["name"], "DySkin_v1.8.8.dylib")
        self.assertEqual([n for n, _ in plugins.dylibs_for([saved["id"]])], ["DySkin_v1.8.8.dylib"])
        deb = plugins.save("DyKit-1.3.0-rootful.deb", deb_fixture())
        self.assertEqual(deb["kind"], "deb")
        self.assertEqual([n for n, _ in plugins.dylibs_for([deb["id"]])], ["DyKit.dylib"])
        self.assertTrue(plugins.remove(deb["id"]))
        self.assertFalse(os.path.exists(plugins.plugin_path(deb["id"])))
        with self.assertRaises(inject.InjectError):      # a chosen plugin that is gone
            plugins.dylibs_for([deb["id"]])

    def test_ids_are_cleaned(self):
        self.assertEqual(plugins.clean_ids(["plugin-a.dylib", "../evil", "plugin-a.dylib", 3]),
                         ["plugin-a.dylib"])

    def test_a_plugin_with_a_missing_strong_dependency_is_rejected(self):
        # 1.6.29: PrisonFLEX 这类越狱插件强依赖 @rpath/CydiaSubstrate，
        # 未越狱侧载环境里没有这个库，dyld 启动时直接终止进程（打开闪退）。
        # 主程序那条弱加载只保护插件本身，保护不了插件内部的强依赖，
        # 所以在保存/注入时就拦下并明确报错，而不是装进去再闪退。
        def with_dep(path, weak=False):
            base = bytearray(macho(0x8000))
            raw = path.encode()
            size = (24 + len(raw) + 1 + 7) & ~7
            cmd = struct.pack("<IIIIII", 0x80000018 if weak else 0xC, size, 24, 0, 0, 0) + raw + b"\0"
            cmd += b"\0" * (size - len(cmd))
            at = 32 + struct.unpack_from("<I", base, 20)[0]
            base[at:at + size] = cmd
            struct.pack_into("<II", base, 16, struct.unpack_from("<I", base, 16)[0] + 1,
                             struct.unpack_from("<I", base, 20)[0] + size)
            return bytes(base)

        # 强依赖系统库：放行。弱依赖缺失库：dyld 不终止，也放行。
        self.assertEqual(inject.plugin_dylibs("A.dylib", with_dep("/usr/lib/libobjc.A.dylib"))[0][0], "A.dylib")
        self.assertEqual(inject.plugin_dylibs(
            "A.dylib", with_dep("@rpath/CydiaSubstrate.framework/CydiaSubstrate", weak=True))[0][0], "A.dylib")
        # 强依赖设备上不存在的库：拦截（上传保存走 plugins.save 同样会拦）。
        with self.assertRaises(inject.InjectError):
            inject.plugin_dylibs("PrisonFLEX.dylib", with_dep("@rpath/CydiaSubstrate.framework/CydiaSubstrate"))
        with self.assertRaises(inject.InjectError):
            plugins.save("PrisonFLEX.dylib", with_dep("@rpath/CydiaSubstrate.framework/CydiaSubstrate"))
        # 同批一起注入的库不算缺失。
        a = with_dep("@rpath/B.dylib")
        self.assertEqual(inject.missing_strong_deps([("A.dylib", a), ("B.dylib", macho(0x8000))]), [])
        self.assertEqual(inject.missing_strong_deps([("A.dylib", a)]),
                         [("A.dylib", "@rpath/B.dylib")])


class OptionsCarry(unittest.TestCase):
    def test_plugins_round_trip_and_old_records_stay_clean(self):
        opts = install.Options(plugins=["plugin-a.dylib"])
        self.assertEqual(install.Options.of(opts.json()).plugins, ["plugin-a.dylib"])
        self.assertNotIn("plugins", install.Options().json())
        entry = install.Installed(options=opts)
        self.assertEqual(entry.signing_options().plugins, ["plugin-a.dylib"])


class SignedIPA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.id, _, _ = identity()

    def sign(self, ipa, main, out):
        plan = bundle.Plan(self.id, {main.dir: bundle.Signing(
            "com.a.T", b"profile", {"application-identifier": "T.com.a.T"})})
        packing = bundle.sign(ipa, plan, out)
        ipa.write(packing)

    def test_a_plugin_is_injected_signed_and_sealed(self):
        saved = plugins.save("DySkin_v1.8.8.dylib", macho(0xC000))
        d, src = tiny_ipa()
        ipa, main = install.read_ipa(src, install.Options(plugins=[saved["id"]]), "TEAMID1234",
                                     lambda *a: None, lambda *a: None)
        exe = main.dir + "/" + main.executable
        self.assertEqual(inject.loaded_libraries(ipa.files[exe].data),
                         ["@rpath/DySkin_v1.8.8.dylib", "@executable_path/Frameworks"])
        self.assertIn(main.dir + "/Frameworks/DySkin_v1.8.8.dylib", ipa.files)
        out = os.path.join(d, "out.ipa")
        self.sign(ipa, main, out)
        with zipfile.ZipFile(out) as z:
            signed_exe = z.read(exe)
            signed_plugin = z.read(main.dir + "/Frameworks/DySkin_v1.8.8.dylib")
            self.assertEqual(inject.loaded_libraries(signed_exe),
                             ["@rpath/DySkin_v1.8.8.dylib", "@executable_path/Frameworks"])
            self.assertIsNotNone(blob_at(signed_exe, 0))
            self.assertIsNotNone(blob_at(signed_plugin, 0))
            sealed = plistlib.loads(z.read(main.dir + "/_CodeSignature/CodeResources"))
            self.assertIn("Frameworks/DySkin_v1.8.8.dylib", sealed["files2"])

    def test_without_plugins_nothing_changes(self):
        _, src = tiny_ipa()
        ipa, main = install.read_ipa(src, install.Options(), "TEAMID1234",
                                     lambda *a: None, lambda *a: None)
        self.assertEqual(inject.loaded_libraries(ipa.files[main.dir + "/" + main.executable].data), [])

    def test_a_missing_plugin_file_stops_the_install(self):
        _, src = tiny_ipa()
        with self.assertRaises(Exception):
            install.read_ipa(src, install.Options(plugins=["plugin-deadbeef.dylib"]), "TEAMID1234",
                             lambda *a: None, lambda *a: None)


class UploadRoute(unittest.TestCase):
    def test_upload_plugin_and_remove(self):
        from baristore import app as app_mod, web
        import http.client, socket, threading
        port_holder = {}
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port_holder["port"] = s.getsockname()[1]
        server_app = app_mod.App()
        w = web.Web(server_app, port_holder["port"], "a" * 32, lambda: None)
        w.start()
        try:
            def call(method, path, body=None):
                c = http.client.HTTPConnection("127.0.0.1", port_holder["port"], timeout=30)
                c.request(method, path, body=body, headers={"Host": "127.0.0.1:%d" % port_holder["port"]})
                r = c.getresponse()
                data = r.read()
                c.close()
                return json.loads(data)

            up = call("POST", "/%s/api/upload-plugin?name=DySkin.dylib" % ("a" * 32), macho(0xC000))
            self.assertTrue(up["ok"], up)
            self.assertEqual(up["dylibs"][0]["name"], "DySkin.dylib")
            bad = call("POST", "/%s/api/upload-plugin?name=nope.zip" % ("a" * 32), macho(0x8000))
            self.assertFalse(bad["ok"])
            gone = call("POST", "/%s/api/action" % ("a" * 32),
                        json.dumps({"action": "plugin_remove", "id": up["id"]}).encode())
            self.assertTrue(gone["ok"], gone)
            self.assertFalse(os.path.exists(plugins.plugin_path(up["id"])))
        finally:
            w.stop()


class OneCustomName(unittest.TestCase):
    """1.6.28: the two rename entries are one. app_name is the only custom name;
    an old record's rename still works, as app_name, and is not written back."""

    def test_old_rename_becomes_app_name(self):
        opts = install.Options.of({"rename": "旧名字", "app_name": ""})
        self.assertEqual(opts.app_name, "旧名字")
        self.assertNotIn("rename", opts.json())
        self.assertEqual(opts.json()["app_name"], "旧名字")

    def test_app_name_wins_when_both_are_saved(self):
        opts = install.Options.of({"rename": "旧", "app_name": "新名字"})
        self.assertEqual(opts.app_name, "新名字")

    def test_a_refresh_keeps_the_old_custom_name(self):
        entry = install.Installed(options=install.Options.of({"rename": "旧名字"}))
        self.assertEqual(entry.signing_options().app_name, "旧名字")

    def test_the_page_has_only_the_edit_app_name_entry(self):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "page")
        page = "\n".join(open(os.path.join(folder, n), encoding="utf-8").read()
                          for n in sorted(os.listdir(folder)))
        self.assertNotIn('navRow("renameApp()"', page)       # the advanced row is gone
        self.assertNotIn("function renameApp(", page)        # its dialog is gone
        self.assertNotIn("renameField", page)
        self.assertIn("editAppName(p)", page)                # the top entry stays
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "modules.py"),
                   encoding="utf-8").read()
        self.assertIn("renameChoices", src)                  # modules' own rename processor stays

    def test_read_ipa_writes_both_names_from_app_name(self):
        d = scratch("onename")
        src = os.path.join(d, "in.ipa")
        make_ipa(src, [("Payload/A.app/Info.plist",
                        plistlib.dumps({"CFBundleIdentifier": "com.a", "CFBundleExecutable": "A",
                                        "CFBundleName": "Old", "CFBundleDisplayName": "Old"}), 0o644),
                       ("Payload/A.app/A", macho(0x8000), 0o755),
                       ("Payload/A.app/en.lproj/InfoPlist.strings",
                        plistlib.dumps({"CFBundleName": "Old", "CFBundleDisplayName": "Old"},
                                       fmt=plistlib.FMT_BINARY), 0o644)])
        ipa, main = install.read_ipa(src, install.Options.of({"rename": "新名字"}), "TEAMID1234",
                                     lambda *a: None, lambda *a: None)
        info = plistlib.loads(ipa.files[main.dir + "/Info.plist"].data)
        self.assertEqual((info["CFBundleName"], info["CFBundleDisplayName"]), ("新名字", "新名字"))
        local = plistlib.loads(ipa.files[main.dir + "/en.lproj/InfoPlist.strings"].data)
        self.assertEqual((local["CFBundleName"], local["CFBundleDisplayName"]), ("新名字", "新名字"))


class PluginRemoval(unittest.TestCase):
    """1.6.31: remove only un-chooses for this install; deleting a plugin file
    also drops its id from installed records, so it is not injected again."""

    def test_remove_clears_installed_records(self):
        saved = plugins.save("Flex.dylib", macho(0xC000))
        entry = install.Installed(bundle_id="example.app",
                                  options=install.Options(plugins=[saved["id"]]))
        install.save_installed([entry])
        self.assertTrue(plugins.remove(saved["id"]))
        kept = install.installed()[0]
        self.assertEqual(kept.options.plugins, [])
        self.assertEqual(kept.signing_options().plugins, [])
        self.assertFalse(os.path.exists(plugins.plugin_path(saved["id"])))

    def test_removed_plugin_is_not_injected(self):
        saved = plugins.save("Flex.dylib", macho(0xC000))
        entry = install.Installed(bundle_id="example.app",
                                  options=install.Options(plugins=[saved["id"]]))
        install.save_installed([entry])
        plugins.remove(saved["id"])
        opts = install.installed()[0].signing_options()
        self.assertEqual(opts.plugins, [])
        self.assertEqual(plugins.dylibs_for(opts.plugins), [])

    def test_page_remove_only_unchooses(self):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "page")
        src = open(os.path.join(folder, "store.js"), encoding="utf-8").read()
        start = src.index("function removePlugin"); fn = src[start:src.index("/** Advanced", start + 10)]
        self.assertNotIn("plugin_remove", fn)
        self.assertIn("filter((x) => x !== id)", fn)
        self.assertIn("pluginsBase", src)
        self.assertIn("addedCount", src)


class CustomVersion(unittest.TestCase):
    """1.6.32: 编辑版本号 — only CFBundleShortVersionString is written at signing;
    the build number and the source pair in the record stay as they are, so refresh
    identity and update checks are untouched. No custom version: as before."""

    def test_options_round_trip_and_default(self):
        self.assertEqual(install.Options().custom_version, "")
        self.assertNotIn("custom_version", install.Options().json())
        opts = install.Options(custom_version="2.0.1")
        self.assertEqual(opts.json()["custom_version"], "2.0.1")
        self.assertEqual(install.Options.of(opts.json()).custom_version, "2.0.1")
        self.assertEqual(install.Options.of({}).custom_version, "")

    def test_options_clean_the_version(self):
        self.assertEqual(install.Options(custom_version=" 1.5.1 beta! ").custom_version, "1.5.1beta")
        self.assertEqual(install.Options(custom_version="v" * 50).custom_version, "v" * 40)
        self.assertEqual(install.Options(custom_version=3).custom_version, "")

    def test_read_ipa_writes_only_the_short_version(self):
        d = scratch("customversion")
        src = os.path.join(d, "in.ipa")
        make_ipa(src, [("Payload/A.app/Info.plist",
                        plistlib.dumps({"CFBundleIdentifier": "com.a", "CFBundleExecutable": "A",
                                        "CFBundleShortVersionString": "1.5.1",
                                        "CFBundleVersion": "42"}), 0o644),
                       ("Payload/A.app/A", macho(0x8000), 0o755)])
        ipa, main = install.read_ipa(src, install.Options(custom_version="9.9"), "TEAMID1234",
                                     lambda *a: None, lambda *a: None)
        info = plistlib.loads(ipa.files[main.dir + "/Info.plist"].data)
        self.assertEqual(info["CFBundleShortVersionString"], "9.9")
        self.assertEqual(info["CFBundleVersion"], "42")
        self.assertEqual(main.version, "9.9")
        self.assertEqual(main.info["CFBundleVersion"], "42")

    def test_read_ipa_without_custom_version_changes_nothing(self):
        d = scratch("noversionchange")
        src = os.path.join(d, "in.ipa")
        make_ipa(src, [("Payload/A.app/Info.plist",
                        plistlib.dumps({"CFBundleIdentifier": "com.a", "CFBundleExecutable": "A",
                                        "CFBundleShortVersionString": "1.5.1",
                                        "CFBundleVersion": "42"}), 0o644),
                       ("Payload/A.app/A", macho(0x8000), 0o755)])
        ipa, main = install.read_ipa(src, install.Options(), "TEAMID1234",
                                     lambda *a: None, lambda *a: None)
        info = plistlib.loads(ipa.files[main.dir + "/Info.plist"].data)
        self.assertEqual(info["CFBundleShortVersionString"], "1.5.1")
        self.assertEqual(info["CFBundleVersion"], "42")
        self.assertEqual(main.version, "1.5.1")

    def test_page_edit_version(self):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "page")
        src = open(os.path.join(folder, "store.js"), encoding="utf-8").read()
        self.assertIn("function editVersion(p)", src)
        self.assertIn("currentInstallVersion(p)", src)
        self.assertIn('custom_version: ""', src)                      # freshOpts
        self.assertIn("o.custom_version = copy.options.custom_version", src)   # copyDefaults inherits
        self.assertIn('custom_version: o.custom_version || ""', src)  # installOpts sends it
        self.assertIn('t("Custom version")', src)                     # advanced summary
        self.assertIn('id: "version"', src)                           # the pencil menu entry
        self.assertIn("editVersion(p)", src)
        start = src.index("function editVersion(p)")
        fn = src[start:src.index("function editBundleId(p)", start)]
        self.assertIn("Enter a valid version, such as 1.5.1.", fn)    # refused input stays in the sheet
        self.assertIn('label: t("Reset")', fn)                        # Reset restores the app's own
        self.assertIn('p.opts.custom_version = ""', fn)
        self.assertIn("p.changed.custom_version = true", fn)
        mine = open(os.path.join(folder, "mine.js"), encoding="utf-8").read()
        self.assertIn("custom_version: i.options?.custom_version", mine)   # re-sign target carries it


class SigningPage(unittest.TestCase):
    """1.6.32: "Sign and install" opens the LCSign-style signing page; its finished square
    stands down there, the "install it now?" sheet asks once, Close returns to the install
    page (goBack) with its choices, and the foot's Share/Install use the kept package."""

    def _page(self, name):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "page")
        return open(os.path.join(folder, name), encoding="utf-8").read()

    def test_main_button_is_sign_and_install(self):
        src = self._page("store.js")
        self.assertIn('t("Sign and install")', src)
        self.assertNotIn('t("Install on device")', src)
        self.assertIn("installLabel(app, version, p.opts)", src)      # head and bar share it
        self.assertIn('t("Install to LiveContainer")', src)           # unchanged

    def test_install_opens_the_signing_page(self):
        src = self._page("store.js")
        self.assertIn('kind: "signing"', src)
        self.assertIn("signLog = { since: 0, lines: [], asked: 0 }", src)
        self.assertIn('push({ kind: "signing"', src)

    def test_signing_page_view_and_foot(self):
        src = self._page("dialogs.js")
        self.assertIn("VIEWS.signing", src)
        self.assertIn("function signBottom(task)", src)
        self.assertIn("exportSignedIPA(", src)                       # Share exports the kept package
        self.assertIn("installSignedAgainHere(", src)                # Install installs it, in place
        self.assertIn("function maybeAskInstall(p, task)", src)      # the once-only sheet
        self.assertIn('t("Signing finished")', src)
        self.assertIn('t("Install now")', src)
        self.assertIn('label: t("Later")', src)
        self.assertIn('onclick="leaveSigning()"', src)               # Close consumes the task, then returns
        self.assertIn("/api/tasklog?since=", src)                    # this task's log
        self.assertIn('cur().kind === "signing"', src)               # the square stands down here

    def test_tasklog_route_filters_by_since(self):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore")
        src = open(os.path.join(folder, "web.py"), encoding="utf-8").read()
        self.assertIn('route == "/api/tasklog"', src)
        # 1.6.41: the task log comes from the task's own buffer, so a
        # mid-task full-log clear cannot wipe the signing page's lines.
        self.assertIn("from .log import task_lines", src)
        self.assertIn("task_lines(since)", src)
        self.assertNotIn("from .log import recent", src)

    def test_signing_page_layout_holds_the_viewport(self):
        # 1.6.33 (真机反馈): the page layer scrolled with the signing page in it, so the Close
        # head scrolled off the top, the foot (file name + Share + Install) sat below the fold —
        # and .btn's width: 100% pushed Install off the right edge — while the log's max-height
        # left a blank gap under it and cut its last line. The page must now be exactly one
        # viewport tall with the layer locked, the log taking the rest of the height, and the
        # foot's buttons content-width. A changed task must also redraw the page itself, or its
        # status, foot and "install it now?" sheet never appear (poll only refreshed the overlay).
        css = self._page("screens.css")
        self.assertIn(".pg:has(> .sc > .pc > .signpage)", css)       # the layer does not scroll
        # 1.6.38 (真机反馈 "中间没占满剩余空间" / "参照LCSign"): the height chain is definite
        # at every level — .sc and .pc are full height and .signpage fills them, instead of a
        # 100dvh-minus-90px guess over an auto-height parent that left the log at its content
        # height (a blank gap under it, the foot pushed off place while signing).
        self.assertIn(".pg:has(> .sc > .pc > .signpage) > .sc { overflow: hidden; height: 100%; }", css)
        self.assertIn(".pg:has(> .sc > .pc > .signpage) > .sc > .pc { height: 100%; padding-bottom: 0; }", css)
        self.assertIn(".signpage { display: flex; flex-direction: column; height: 100%; min-height: 0;", css)
        self.assertNotIn("height: calc(100dvh", css)                  # no viewport guess any more (the 1.6.38 note above names it, the rule is gone)
        self.assertIn(".signlog { flex: 1; min-height: 0;", css)     # 1.6.36: the log fills the middle, whatever its length
        self.assertNotIn("max-height: 52dvh", css)                   # no content-height cap lifting the foot off the bottom
        # 1.6.41 (真机反馈 "取消按钮换一个位置，这里不协调"): no separate Cancel row any
        # more — while a task runs the foot carries Cancel instead of Share/Install, so
        # the log fills straight down to the foot with no extra row or gap.
        self.assertNotIn("signcancel", css)
        self.assertNotIn("signcancel", self._page("dialogs.js"))
        self.assertIn(".signfoot { flex: none; display: flex;", css)  # the foot is pinned at the very bottom of the column
        self.assertIn(".signfoot .btn { flex: none; width: auto;", css)  # not width: 100%
        boot = self._page("boot.js")
        self.assertIn('cur()?.kind === "signing" && before.task !== s.task', boot)
    def test_cancel_lives_in_the_signing_foot_while_running(self):
        # 1.6.41: running → the foot's right side is Cancel (sec + bad, the same
        # cancelTask() as the old row, Cancelling… while it stops) and Share/Install
        # are not rendered; finished → the foot is file name + Share + Install again.
        src = self._page("dialogs.js")
        self.assertIn('if (!task?.done) return `<div class="signfoot">', src)
        self.assertIn('class="btn sec bad" onclick="cancelTask()"', src)
        self.assertIn('task?.cancelling ? t("Cancelling…") : t("Cancel")', src)
        foot = src[src.index("function signBottom(task)"):src.index("/** Install the kept package again")]
        self.assertLess(foot.index("cancelTask()"), foot.index("exportSignedIPA("))  # Cancel branch first
        # 1.6.45 (真机截图红圈 "-"): no kept package → the left slot is blank in both
        # the running and the finished/failed foot (the span keeps its slot and the
        # foot height stable); a kept package still shows its file name.
        self.assertEqual(foot.count('kept ? esc(task.signed_ipa.name) : ""'), 2)
        self.assertNotIn('kept ? esc(task.signed_ipa.name) : "—"', foot)
        self.assertIn('class="signfile ell"', foot)
    def test_signing_stage_signs_only(self):
        # 1.6.34 (真机反馈 "这个流程不对"): entering the signing page must not install.
        # The install sheet sends sign_only, so the task stops after signing and keeping
        # the package; installing happens only from the page's own Install.
        store = self._page("store.js")
        self.assertEqual(store.count("sign_only: true"), 2)   # install() and installLocal()
        web = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "web.py"), encoding="utf-8").read()
        self.assertIn('sign_only = r.get("sign_only") is True', web)
        self.assertIn('page_title = "Signing %s" % _s(r, "name") if sign_only', web)
        self.assertIn("sign_only=sign_only", web)
        self.assertIn('custom_version=_s(r, "custom_version")', web)   # the typed version reaches signing
        app = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "app.py"), encoding="utf-8").read()
        self.assertIn('return "%s is signed." % e.name', app)
        self.assertIn("self.pending_ready[entry.bundle_id] = (job, ready)", app)
        self.assertIn('"from_signing": asked.get("sign_only") is True', app)
    def test_install_now_sheet_has_two_buttons(self):
        # 1.6.34: the "install it now?" sheet is Later / Install now only (no third Cancel
        # repeating Later), and it asks only for a signing stage that is not installed yet.
        src = self._page("dialogs.js")
        self.assertIn("noCancel: true", src)
        self.assertIn("a.only || a.noCancel", src)
        self.assertIn('label: t("Later")', src)
        self.assertIn('ok: t("Install now")', src)
        self.assertIn("!task.from_signing) return;", src)      # never for an installed task
        self.assertIn('from_signing: true', src)               # Install now is marked as the page's
    def test_leaving_the_signing_page_consumes_its_task(self):
        # 1.6.34: Close (and a swipe back) dismiss the finished task first, so back on the
        # install page the 1.6.30 finished square (export / install again / Done) cannot pop
        # up again; a done from_signing task never draws that square anywhere.
        src = self._page("dialogs.js")
        self.assertIn('onclick="leaveSigning()"', src)
        self.assertIn('act("dismiss", {}, false).then(() => goBack())', src)
        self.assertIn('task?.done && task.from_signing', src)
        nav = self._page("nav.js")
        # 1.6.46 (真机录屏: 签名完成侧滑未完成弹回后变成“正在签名”): the swipe
        # back must not dismiss at pick time — only once it truly completes
        # (done); a short swipe leaves the finished task untouched, so the
        # page still shows signed with its log, foot and spent sheet.
        self.assertNotIn('cur()?.kind === "signing" && S?.task?.done) act("dismiss", {}, false)', nav)
        self.assertIn('const signingDone = cur()?.kind === "signing" && !!S?.task?.done;', nav)
        self.assertIn("if (!done) return;", nav)
        self.assertIn("if (signingDone) act(\"dismiss\", {}, false);", nav)
        self.assertLess(nav.index("if (signingDone) act("), nav.index("function endTouch"))  # dismiss inside the completed-swipe callback, before endTouch
    def test_signing_page_shows_signed_before_installed(self):
        # 1.6.34: only after Install now does the page say installed; before that it says
        # signing finished, and the foot's Install is disabled while installing.
        # 1.6.38 (真机反馈: 标题 "正在安装" 与状态行 "正在签名" 不一致): "installing" is
        # this page's own install task by its action. from_signing is also true for the
        # pure signing stage (sign_only), so keying on it titled a signing task Installing.
        src = self._page("dialogs.js")
        self.assertIn('return task.action === "install_signed_again" ? "installing" : "signing";', src)
        self.assertNotIn('return task.from_signing ? "installing" : "signing";', src)
        self.assertIn('s === "signed" ? t("Signing finished")', src)
        self.assertIn('state === "signed"', src)
        self.assertIn('const installing = task && !task.done && task.action === "install_signed_again";', src)
        self.assertNotIn('const installing = task && !task.done && task.from_signing;', src)
    def test_signing_page_head_sits_in_the_safe_area(self):
        # 1.6.35 (真机反馈): this page has no .pbar, so its head sat under the status bar
        # (only a smudge of the title showed). The page's own top inset must carry the
        # top safe area. 1.6.38 (LCSign 完成页截图): the head is LCSign's three pieces —
        # a pill Close, the centered title, and a pill log button on the right that opens
        # the full log (Options › Log); the height comes from the full-height parent chain
        # (see test_signing_page_layout_holds_the_viewport), so the inset is no longer
        # subtracted twice and the foot stays at the very bottom.
        css = self._page("screens.css")
        self.assertIn("padding: calc(6px + env(safe-area-inset-top)) 16px", css)
        self.assertIn("calc(10px + env(safe-area-inset-bottom))", css)   # the foot sits above the home indicator
        self.assertIn(".signhead .signclose { flex: none;", css)        # pill Close, left
        self.assertIn(".signhead .signlogbtn {", css)                   # pill log button, right
        self.assertIn(".signlog { flex: 1; min-height: 0;", css)     # 1.6.36: middle filled, foot at the bottom
        src = self._page("dialogs.js")
        self.assertIn("signlogbtn", src)
        self.assertIn('onclick="push({kind:\'log\'})"', src)          # the right button opens the full log, never a dead button
    def test_signed_stage_keeps_a_tappable_install(self):
        # 1.6.35 (真机反馈): a finished signing stage showed a greyed "Installed" button.
        # The label must come from the task itself (its install action finished), never
        # from comparing the label with its own translation, and only then is it disabled.
        src = self._page("dialogs.js")
        self.assertIn('task.action === "install_signed_again" ? "installed" : "signed"', src)
        self.assertIn('const installed = !!task?.done && !task.error && !!task.from_signing && task.action === "install_signed_again";', src)
        self.assertIn('kept && !installing && !installed ? "" : "disabled"', src)
        self.assertNotIn('instLabel !== t("Installed")', src)

    def test_the_ask_never_pops_again_after_installing(self):
        # 1.6.37 (真机反馈 "点击立即安装后，安装完成又弹出安装提示"): the sheet belongs
        # to the pure signing task only. Installing spent the ask for that
        # package instead of clearing it, and a new signing page resets both
        # marks so a fresh signing can ask again.
        src = self._page("dialogs.js")
        self.assertIn('if (task?.action === "install_signed_again") return;', src)
        self.assertIn("signAskedFor = id", src)
        self.assertNotIn('signAsked = "";', src.split("function installSignedAgainHere")[1].split("}")[0])
        store = self._page("store.js")
        self.assertEqual(store.count('signAsked = ""; signAskedFor = "";'), 2)

    def test_share_presents_the_system_sheet_not_a_copy(self):
        # 1.6.37 (真机反馈 "点击分享，弹出分享页，而不是直接保存"): every Share entry
        # point (signing foot, finished square, My Apps) goes through the one
        # action that presents the system sheet for the kept package; the
        # copy-to-Files action stays behind its own name.
        src = self._page("dialogs.js")
        self.assertIn('act("share_signed_ipa"', src)
        self.assertNotIn('act("export_signed_ipa"', src)
        mine = self._page("mine.js")
        self.assertIn("exportSignedIPA(", mine)
        bridge = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "bridge.py"), encoding="utf-8").read()
        self.assertIn("UIActivityViewController", bridge)
        self.assertIn("def share_file(self, path):", bridge)
        # 1.6.38 (真机反馈 "点分享直接闪退"): an ObjC exception inside UIKit cannot be
        # caught in Python, so every check is made before anything is presented — the
        # file exists, the presenter is BariStore's own view controller (the one showing
        # the page) with its view in a window and nothing presented over it, the URL is a
        # real file URL — and each step is logged, so a failure on device can be read off
        # `baristore log`. The popover anchors on the presenter's view, not the controller.
        self.assertIn("os.path.isfile(path)", bridge)
        self.assertIn("presenter = self.own.vc if self.own is not None else None", bridge)
        self.assertIn('raise Missing("something is already presented")', bridge)
        self.assertIn("isBeingPresented", bridge)
        self.assertIn('raise Missing("the presenter\'s view is not in a window")', bridge)
        self.assertIn("isFileURL", bridge)
        self.assertIn('rt.send(pop, "setSourceView:", view,', bridge)
        self.assertIn("presenting the sheet", bridge)
        self.assertIn('"presentViewController:animated:completion:", sheet, True, None,', bridge)   # nil completion, never a block
        webpy = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "web.py"), encoding="utf-8").read()
        self.assertIn('name == "share_signed_ipa"', webpy)
        self.assertIn('"share_signed_ipa"', webpy)
        self.assertIn("web.bridge.share_file(path)", webpy)

    def test_the_signing_log_is_local_time_in_columns(self):
        # 1.6.37: LCSign-style log — local HH:MM:SS.mmm, level I, category and
        # message in aligned columns, a rule at each category change, and a
        # head block with only facts the page really has.
        src = self._page("dialogs.js")
        self.assertIn("function signCategory(who, what)", src)
        self.assertIn('return "Injector"', src)
        self.assertIn('return "Signer"', src)
        self.assertIn('return "IPA"', src)
        self.assertIn("signlogsep", src)
        self.assertIn("signloghead", src)
        self.assertIn('class="signloglvl">I</span>', src)
        self.assertIn('t("Started")', src)
        self.assertIn('t("Bundle ID")', src)
        css = self._page("screens.css")
        self.assertIn(".signlogline { display: grid;", css)
        # 1.6.39 (真机反馈: 分类列首字被裁 "Signer"→"igner"): the time column was `auto`,
        # so a row whose time cell rendered wider than the track shifted the following
        # columns and clipped the category's first letter. Fixed tracks now: the 12-char
        # time, one level character, and a category column wide enough for the longest
        # unmapped English name.
        self.assertIn("grid-template-columns: 12ch 1ch 9ch 1fr;", css)
        self.assertNotIn("grid-template-columns: auto 12px 78px 1fr;", css)
        self.assertIn(".signlogtime { color: var(--muted); white-space: nowrap; }", css)
        self.assertIn(".signlogwho { color: var(--acc); font-weight: 700; white-space: nowrap;", css)
        self.assertIn("ui-monospace", css)
        logpy = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "log.py"), encoding="utf-8").read()
        self.assertIn("time.localtime(now)", logpy)
        self.assertNotIn("gmtime", logpy)
        # 1.6.41: the since-filter moved into log.task_lines (the task buffer),
        # still on local time so tasklog stamps and line stamps compare alike.
        self.assertIn('time.strftime("%H:%M:%S", time.localtime(since_ms / 1000))', logpy)

    def test_the_signing_log_shows_chinese_in_a_zh_interface(self):
        # 1.6.39 (真机反馈 "和LCSign中一样用简体中文显示"): display layer only, zh only —
        # the fixed templates of the sign/install/inject/share flow against their real
        # source lines (动态值保留), categories as short Chinese names, unmatched lines
        # and other languages untouched, and the finished status title localized too.
        src = self._page("dialogs.js")
        self.assertIn("function signLogZh(who, what)", src)
        self.assertIn('LANG_CODE !== "zh"', src)                     # non-zh keeps the original text
        self.assertIn("SIGN_ZH_CATS", src)
        for zh in ("系统", "任务", "注入", "应用包", "签名", "设备", "安装", "网络", "页面", "桥接"):
            self.assertIn(zh, src)
        # the lines from the owner's 1.6.38 screenshot, against their source templates
        self.assertIn("/^start (?:Signing|Installing) (.+)$/", src)             # 开始签名 MG Live
        self.assertIn("正在连接设备", src)                                        # Connecting
        self.assertIn("goes over", src)                                          # MG Live goes over MG Live (id)
        self.assertIn("将覆盖已安装的", src)
        self.assertIn("正在读取应用", src)                                        # Reading the app
        self.assertIn("读取完成 (${m[1]}s)", src)                                  # read in 0.8 s → 读取完成 (0.8s)
        self.assertIn("开始签名", src)                                            # Signing
        self.assertIn("开始打包...", src)                                         # Packing the app
        self.assertIn("签名完成，使用企业证书", src)                                # enterprise certificate line
        self.assertIn("打包完成 (${m[1]}s)", src)                                  # Apple ID certificate line
        self.assertIn("全部完成。", src)                                          # done Signing X: Y is signed.
        self.assertIn("已签名。", src)
        self.assertIn("已取消", src)                                              # cancel
        self.assertIn("正在从 BariStore 页面弹出分享页", src)                      # share: presenting from own vc
        self.assertIn("分享文件：", src)                                          # share: <path>
        # main-flow lines beyond the screenshot: install stages keep the raw name too
        self.assertIn("安装请求已发送，正在等待回复", src)
        self.assertIn("SIGN_ZH_STAGES", src)
        self.assertIn("解压安装包", src)                                          # ExtractingPackage
        self.assertIn("注入 插件处理完成", src)                                    # injected plugin dylibs
        self.assertIn("已发送 ${m[1]} MB", src)                                   # sent N MB in T s (S MB/s)
        # unmatched lines fall back to the logged text, never an invented translation
        self.assertIn("return what;", src)
        # 1.6.41: an empty running step must not render blank in a zh
        # interface — task.step first, then this task's last buffered
        # line, then the Working… fallback. A clear marker never becomes
        # the status text, and the Log category has its Chinese name.
        self.assertIn('signLogZh("", task?.step || "") || lastTaskLine || t("Working…")', src)
        self.assertIn('!what.startsWith("log: cleared")', src)
        self.assertIn('Log: "日志"', src)
        # the status row's finished title is localized the same way ("MG Live signed" → MG Live 已签名)
        self.assertIn("const doneTitle =", src)
        self.assertIn("function signDoneTitleZh(title)", src)
        self.assertIn('signDoneTitleZh(task.title)', src)
        self.assertIn("${m[1]} 已签名", src)
        self.assertIn("${m[1]} 已安装", src)
        # the log file and the Options log keep the originals (display layer only)
        logpy = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "baristore", "log.py"), encoding="utf-8").read()
        self.assertNotIn("开始签名", logpy)


if __name__ == "__main__":
    unittest.main()
