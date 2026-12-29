"""用户上传的插件文件（.dylib / .deb）：存在 ~/.baristore/plugins/ 下，
安装签名时由 install.read_ipa 取出来注入。插件 id 就是它存的文件名
（随机生成，不含用户文件名，所以 Options 里存 id 是安全的）。"""

import hashlib
import json
import os

from . import state
from .log import line as log
from .sign import codesign, inject

MOST = 64 << 20          # 一个插件文件最大 64 MiB
MAX_PLUGINS = 20         # 一次安装最多注入的插件数


def folder():
    d = state.path("plugins")
    os.makedirs(d, exist_ok=True)
    return d


def _safe(name):
    return name and "/" not in name and "\\" not in name and name not in (".", "..") \
        and all(c.isprintable() for c in name)


def plugin_path(plugin_id):
    return os.path.join(folder(), plugin_id) if _safe(plugin_id) else None


def save(name, data):
    """存一个上传的插件文件，校验通过后返回页面要的信息：
    {id, name, kind("dylib"/"deb"), size, dylibs:[{name, size}]}。"""
    if not data:
        raise inject.InjectError("The file is empty.")
    if len(data) > MOST:
        raise inject.InjectError("That plugin file is too big (64 MB at most).")
    pairs = inject.plugin_dylibs(name, data)          # raises InjectError with the reason
    kind = "deb" if name.lower().endswith(".deb") else "dylib"
    pid = "plugin-" + hashlib.sha256(data).hexdigest()[:16] + (".deb" if kind == "deb" else ".dylib")
    target = os.path.join(folder(), pid)
    if not os.path.exists(target):
        tmp = target + "." + os.urandom(4).hex() + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, target)
        with open(_meta_path(pid), "w", encoding="utf-8") as f:
            json.dump({"name": os.path.basename(name), "dylibs": [b for b, _ in pairs]}, f)
    log("plugin: %s (%s, %d KB, %d dylib(s))" % (name, kind, len(data) // 1024, len(pairs)))
    return {"id": pid, "name": os.path.basename(name), "kind": kind, "size": len(data),
            "dylibs": [{"name": base, "size": len(b)} for base, b in pairs]}


def remove(plugin_id):
    """删掉一个插件文件，并从已装记录的 options 里去掉它的引用（1.6.31）：
    记录里还留着引用时，安装页每次重开都会把它带回来。"""
    path = plugin_path(plugin_id)
    gone = False
    if path and os.path.isfile(path):
        os.remove(path)
        gone = True
    if path:
        try:
            os.remove(_meta_path(plugin_id))
        except OSError:
            pass
    _drop_from_records(plugin_id)
    if gone:
        log("plugin: removed %s" % plugin_id)
    return gone


def _drop_from_records(plugin_id):
    """从所有已装记录的签名选项里去掉这个插件 id（没有引用要清时不动文件）。"""
    try:
        from . import install
        entries = install.installed()
    except Exception:
        return
    changed = False
    for e in entries:
        ids = list(getattr(e.options, "plugins", []) or [])
        if plugin_id in ids:
            e.options.plugins = [x for x in ids if x != plugin_id]
            changed = True
    if changed:
        try:
            install.save_installed(entries)
        except Exception as e:
            log("plugin: could not drop %s from the installed records: %s" % (plugin_id, e))


def listed():
    """已存插件的元信息（给页面 snapshot）：扫目录重建，能解出的才列。"""
    out = []
    d = folder()
    for name in sorted(os.listdir(d)):
        if not name.startswith("plugin-") or name.endswith((".tmp", ".json")):
            continue
        path = os.path.join(d, name)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "rb") as f:
                data = f.read()
            pairs = inject.plugin_dylibs(name, data)
        except (OSError, inject.InjectError):
            continue
        shown = _meta(name).get("dylibs") or []
        out.append({"id": name, "name": _meta(name).get("name") or name,
                    "kind": "deb" if name.endswith(".deb") else "dylib",
                    "size": len(data),
                    "dylibs": [{"name": shown[i] if i < len(shown) and isinstance(shown[i], str) and shown[i] else b,
                                "size": len(x)} for i, (b, x) in enumerate(pairs)]})
    return out


def clean_ids(ids):
    """Options 里存的插件 id 列表：只留安全字符串、去重、限量。"""
    out = []
    for pid in ids or []:
        if isinstance(pid, str) and _safe(pid) and pid.startswith("plugin-") and pid not in out:
            out.append(pid)
    return out[:MAX_PLUGINS]


def _meta_path(pid):
    return os.path.join(folder(), pid + ".json")


def _meta(pid):
    try:
        with open(_meta_path(pid), encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def dylibs_for(plugin_ids):
    """要注入的插件解出的 [(dylib 文件名, 字节)]，按 id 顺序；文件名用用户
    上传时的原名（.deb 里就是包内 .dylib 的名字），和 LCSign 一样。存的
    文件没了就明确报错（安装页靠它提醒用户重新添加）。"""
    out, seen = [], set()
    for pid in clean_ids(plugin_ids):
        path = plugin_path(pid)
        if not path or not os.path.isfile(path):
            raise inject.InjectError("A plugin you chose is gone: remove it and add it again.")
        with open(path, "rb") as f:
            data = f.read()
        names = _meta(pid).get("dylibs") or []
        for i, (base, blob) in enumerate(inject.plugin_dylibs(pid, data)):
            if i < len(names) and isinstance(names[i], str) and names[i]:
                base = names[i]
            if base not in seen:
                seen.add(base)
                out.append((base, blob))
    return out
