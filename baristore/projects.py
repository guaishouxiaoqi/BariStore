"""Persistent IPA projects kept under ~/.baristore/projects/ (isolated from
ipas/ cache pruning and signed/ export storage).

Each imported or downloaded IPA gets a unique id ("project-<hex12>") with its
own .ipa file and .json metadata sidecar, so filename collisions and multiple
versions of the same Bundle ID never overwrite one another. Custom order, sort
mode ("default" or "name"), and group-same-app preference live in prefs.json."""

import json
import os
import re
import threading
import time
import urllib.parse

from . import state
from .log import line as log
from .sign import bundle

ID_RE = re.compile(r"^project-[a-f0-9]{12}$")
PREFS_FILE = "prefs.json"
SORTS = ("default", "name")


def folder():
    d = state.path("projects")
    os.makedirs(d, exist_ok=True)
    return d


def _safe_id(pid):
    return isinstance(pid, str) and bool(ID_RE.fullmatch(pid))


def _ipa_name(pid):
    return pid + ".ipa"


def _meta_path(pid):
    return os.path.join(folder(), pid + ".json")


def _prefs_path():
    return os.path.join(folder(), PREFS_FILE)


def ipa_path(pid):
    return os.path.join(folder(), _ipa_name(pid)) if _safe_id(pid) else None


def new_temp_path(suffix=".partial"):
    return os.path.join(folder(), "upload-%s%s" % (os.urandom(6).hex(), suffix))


def new_id():
    d = folder()
    while True:
        pid = "project-%s" % os.urandom(6).hex()
        if not os.path.exists(os.path.join(d, _ipa_name(pid))):
            return pid


def clean_filename(name, fallback="app.ipa"):
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    if not base or base in (".", ".."):
        return fallback
    base = "".join(c for c in base if c.isprintable() and c not in '/\\:*?"<>|')[:180].strip()
    return base or fallback


def _write_json(path, data):
    tmp = path + "." + os.urandom(4).hex() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def prefs():
    raw = _read_json(_prefs_path())
    order = [x for x in (raw.get("order") or []) if _safe_id(x)]
    seen = set()
    clean_order = []
    for x in order:
        if x not in seen:
            seen.add(x)
            clean_order.append(x)
    sort = raw.get("sort") if raw.get("sort") in SORTS else "default"
    group_same = raw.get("group_same") is True
    return {"order": clean_order, "sort": sort, "group_same": group_same}


def save_prefs(sort=None, group_same=None, order=None):
    cur = prefs()
    if sort is not None:
        if sort not in SORTS:
            raise ValueError("unknown sort mode")
        cur["sort"] = sort
    if group_same is not None:
        cur["group_same"] = bool(group_same)
    if order is not None:
        seen = set()
        clean = []
        for pid in order:
            if _safe_id(pid) and pid not in seen:
                seen.add(pid)
                clean.append(pid)
        cur["order"] = clean
    _write_json(_prefs_path(), cur)
    return cur


def save_order(order):
    existing = [p["id"] for p in listed()]
    existing_set = set(existing)
    clean = []
    seen = set()
    for pid in order:
        if _safe_id(pid) and pid in existing_set and pid not in seen:
            seen.add(pid)
            clean.append(pid)
    for pid in existing:
        if pid not in seen:
            clean.append(pid)
    return save_prefs(sort="default", order=clean)


def entry_from_meta(pid, meta, size=None):
    from . import icons
    path = ipa_path(pid)
    if not path or not os.path.isfile(path):
        return None
    if size is None:
        try:
            size = os.path.getsize(path)
        except OSError:
            return None
    info = meta.get("info") if isinstance(meta.get("info"), dict) else {}
    return {
        "id": pid,
        "path": path,
        "filename": meta.get("filename") or _ipa_name(pid),
        "name": meta.get("name") or pid,
        "bundle_id": meta.get("bundle_id") or "",
        "version": meta.get("version") or "",
        "size": int(size),
        "url": meta.get("url") or "",
        "source": meta.get("source") if meta.get("source") in ("file", "link") else "file",
        "added_at": float(meta.get("added_at") or 0),
        "icon_url": icons.ipa_icon_url(path),
        "info": {
            "extensions": int(info.get("extensions") or 0),
            "removable": bool(info.get("removable")),
        },
    }


def adopt(temp_path, size=None, filename="", url="", source="file"):
    """Validate an IPA at `temp_path` and persist it into projects/ under a
    unique id. Removes `temp_path` on validation error."""
    pid = new_id()
    target = ipa_path(pid)
    try:
        info = bundle.peek(temp_path)
    except BaseException:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise
    os.replace(temp_path, target)
    if size is None:
        size = os.path.getsize(target)
    shown_name = clean_filename(filename, fallback="%s-%s.ipa" % (info.name or info.id, info.version or "0"))
    meta = {
        "id": pid,
        "filename": shown_name,
        "name": info.name,
        "bundle_id": info.id,
        "version": info.version,
        "size": int(size),
        "url": url or "",
        "source": "link" if source == "link" else "file",
        "added_at": time.time(),
        "info": {"extensions": info.extensions, "removable": info.removable},
    }
    _write_json(_meta_path(pid), meta)
    # Place newly added project at the front of any saved manual order.
    cur = prefs()
    if cur["order"]:
        save_prefs(order=[pid] + [x for x in cur["order"] if x != pid])
    log("project: saved %s %s (%s, %d MB)" % (info.id, info.version, meta["source"], size // 1000000))
    return entry_from_meta(pid, meta, size=size)


def listed():
    """Return all retained projects sorted according to saved prefs
    (default order puts saved manual order first, then newest added_at)."""
    d = folder()
    items = []
    for name in sorted(os.listdir(d)):
        if not name.startswith("project-") or not name.endswith(".ipa"):
            continue
        pid = name[:-4]
        if not _safe_id(pid):
            continue
        path = os.path.join(d, name)
        if not os.path.isfile(path):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        meta = _read_json(_meta_path(pid))
        if not meta.get("name"):
            try:
                info = bundle.peek(path)
                meta = {
                    "id": pid,
                    "filename": meta.get("filename") or name,
                    "name": info.name,
                    "bundle_id": info.id,
                    "version": info.version,
                    "size": st.st_size,
                    "url": meta.get("url") or "",
                    "source": meta.get("source") or "file",
                    "added_at": meta.get("added_at") or st.st_mtime,
                    "info": {"extensions": info.extensions, "removable": info.removable},
                }
                _write_json(_meta_path(pid), meta)
            except (OSError, bundle.BundleError):
                continue
        entry = entry_from_meta(pid, meta, size=st.st_size)
        if entry:
            items.append(entry)
    p = prefs()
    order_index = {pid: i for i, pid in enumerate(p["order"])}
    # Always order by default/manual first so UI has a deterministic base.
    items.sort(key=lambda x: (
        0 if x["id"] in order_index else 1,
        order_index.get(x["id"], 0),
        -x["added_at"],
        x["id"],
    ))
    return items


def remove(ids):
    """Delete one or more retained project IPAs and their metadata. Does NOT
    touch signed/ packages or installed app records."""
    if isinstance(ids, str):
        ids = [ids]
    removed = []
    removed_set = set()
    for pid in ids:
        if not _safe_id(pid) or pid in removed_set:
            continue
        removed_set.add(pid)
        path = ipa_path(pid)
        mpath = _meta_path(pid)
        existed = False
        if path and os.path.isfile(path):
            try:
                os.remove(path)
                existed = True
            except OSError:
                continue
        if os.path.isfile(mpath):
            try:
                os.remove(mpath)
            except OSError:
                pass
        if existed:
            removed.append(pid)
    if removed:
        cur = prefs()
        new_order = [x for x in cur["order"] if x not in removed_set]
        if new_order != cur["order"]:
            save_prefs(order=new_order)
        log("project: removed %d item(s)" % len(removed))
    return removed


def clear_all():
    """Delete every retained project IPA and metadata sidecar, preserving sort
    and group_same preferences. Does NOT touch signed/ or installed records."""
    d = folder()
    ids = []
    for name in os.listdir(d):
        if name.startswith("project-") and name.endswith(".ipa"):
            pid = name[:-4]
            if _safe_id(pid):
                ids.append(pid)
    removed = remove(ids)
    # Clean any orphaned project-*.json sidecars.
    for name in os.listdir(d):
        if name.startswith("project-") and name.endswith(".json") and _safe_id(name[:-5]):
            try:
                os.remove(os.path.join(d, name))
            except OSError:
                pass
    save_prefs(order=[])
    log("project: cleared all (%d item(s))" % len(removed))
    return removed


def filename_from_url(url, fallback="app.ipa"):
    try:
        path = urllib.parse.urlsplit(url or "").path or ""
        base = urllib.parse.unquote(os.path.basename(path))
    except ValueError:
        base = ""
    return clean_filename(base, fallback=fallback)


def filename_from_headers(headers, fallback="app.ipa"):
    cd = ""
    try:
        cd = headers.get("Content-Disposition") or headers.get("content-disposition") or ""
    except AttributeError:
        cd = ""
    if not cd:
        return fallback
    m = re.search(r"filename\*\s*=\s*(?:UTF-8''|utf-8'')?([^;]+)", cd)
    if m:
        try:
            return clean_filename(urllib.parse.unquote(m.group(1).strip().strip('"')), fallback=fallback)
        except ValueError:
            pass
    m = re.search(r'filename\s*=\s*"([^"]+)"|filename\s*=\s*([^;]+)', cd)
    if m:
        return clean_filename((m.group(1) or m.group(2) or "").strip(), fallback=fallback)
    return fallback


def _parse_content_range_total(value):
    if not value:
        return 0
    m = re.match(r"^\s*bytes\s+(\d+)-(\d+)/(\d+|\*)\s*$", value, re.I)
    if not m:
        return 0
    return int(m.group(3)) if m.group(3) != "*" else 0


def _parse_content_range_start(value):
    if not value:
        return None
    m = re.match(r"^\s*bytes\s+(\d+)-(\d+)/(\d+|\*)\s*$", value, re.I)
    return int(m.group(1)) if m else None


class ProjectDownloads:
    """Concurrent/background downloader for project IPAs with pause, resume
    (HTTP Range), cancel, retry, and remove. Temporary files live in
    projects/.dl-<id>.partial so listed() never treats them as finished apps."""

    def __init__(self, client_factory=None, on_done=None):
        self._lock = threading.Lock()
        self._items = []          # ordered list of dicts (newest first)
        self._controls = {}       # id -> {"event": Event, "action": "pause"|"cancel", "gen": int}
        self._client_factory = client_factory
        self._on_done = on_done

    def _temp_path(self, did):
        return os.path.join(folder(), ".dl-%s.partial" % did)

    def _find(self, did):
        for it in self._items:
            if it["id"] == did:
                return it
        return None

    def snapshot(self):
        with self._lock:
            return [dict(it, downloaded=it.get("done", 0)) for it in self._items]

    def start(self, url):
        did = os.urandom(6).hex()
        name = filename_from_url(url, fallback="app.ipa")
        item = {
            "id": did,
            "url": url,
            "filename": name,
            "done": 0,
            "total": 0,
            "status": "downloading",   # downloading | paused | error
            "error": "",
            "note": "",                # "" | "restarted"
            "created_at": time.time(),
        }
        ctrl = {"event": threading.Event(), "action": "", "gen": 1}
        with self._lock:
            self._items.insert(0, item)
            self._controls[did] = ctrl
        t = threading.Thread(target=self._run, args=(did, ctrl["gen"]), daemon=True, name="proj-dl-" + did)
        t.start()
        return dict(item)

    def pause(self, did):
        with self._lock:
            item = self._find(did)
            ctrl = self._controls.get(did)
            if not item or item["status"] != "downloading":
                return False
            if ctrl:
                ctrl["action"] = "pause"
                ctrl["event"].set()
            item["status"] = "paused"
            item["error"] = ""
            return True

    def resume(self, did):
        with self._lock:
            item = self._find(did)
            if not item or item["status"] not in ("paused", "error"):
                return False
            gen = (self._controls.get(did) or {}).get("gen", 0) + 1
            ctrl = {"event": threading.Event(), "action": "", "gen": gen}
            self._controls[did] = ctrl
            item["status"] = "downloading"
            item["error"] = ""
            item["note"] = ""
        t = threading.Thread(target=self._run, args=(did, gen), daemon=True, name="proj-dl-" + did)
        t.start()
        return True

    def cancel(self, did):
        with self._lock:
            item = self._find(did)
            if not item:
                return False
            ctrl = self._controls.get(did)
            if ctrl:
                ctrl["action"] = "cancel"
                ctrl["event"].set()
            self._items = [x for x in self._items if x["id"] != did]
            self._controls.pop(did, None)
        try:
            os.remove(self._temp_path(did))
        except OSError:
            pass
        log("project dl: cancelled %s" % did)
        return True

    def _is_current(self, did, gen):
        with self._lock:
            ctrl = self._controls.get(did)
            return bool(ctrl and ctrl["gen"] == gen and not ctrl["event"].is_set())

    def _run(self, did, gen):
        from . import http, store
        temp = self._temp_path(did)
        with self._lock:
            item = self._find(did)
            if not item:
                return
            url = item["url"]
        offset = 0
        if os.path.isfile(temp):
            try:
                offset = os.path.getsize(temp)
            except OSError:
                offset = 0
        headers = {"Accept": "*/*", "Accept-Encoding": "identity"}
        if offset > 0:
            headers["Range"] = "bytes=%d-" % offset
        r = None
        try:
            client = self._client_factory() if self._client_factory else store.client()
            r = client.get(url, headers=headers)
            # Server ignored or rejected Range (416): restart cleanly from byte 0.
            if offset > 0 and r.status == 416:
                r.close()
                offset = 0
                try:
                    os.remove(temp)
                except OSError:
                    pass
                with self._lock:
                    it = self._find(did)
                    if it and self._controls.get(did, {}).get("gen") == gen:
                        it["done"] = 0
                        it["total"] = 0
                        it["note"] = "restarted"
                r = client.get(url, headers={"Accept": "*/*", "Accept-Encoding": "identity"})
            if not r.ok:
                status = r.status
                r.close()
                r = None
                raise RuntimeError("It answered HTTP %d." % status)
            if not self._is_current(did, gen):
                return
            rheaders = getattr(r, "headers", None)
            cd_name = filename_from_headers(rheaders, fallback="")
            mode = "wb"
            restarted = False
            cl = r.content_length() or 0
            if offset > 0 and r.status == 206:
                cr = rheaders.get("Content-Range") if rheaders else None
                start = _parse_content_range_start(cr)
                if start is None or start == offset:
                    mode = "ab"
                    total = _parse_content_range_total(cr) or (offset + cl if cl else 0)
                    done = offset
                else:
                    # Unexpected range start: restart from 0.
                    restarted = True
                    done = 0
                    total = cl
            else:
                if offset > 0:
                    restarted = True
                done = 0
                total = cl
            with self._lock:
                it = self._find(did)
                if not it or self._controls.get(did, {}).get("gen") != gen:
                    return
                if cd_name:
                    it["filename"] = cd_name
                it["done"] = done
                it["total"] = total
                if restarted:
                    it["note"] = "restarted"
            os.makedirs(folder(), exist_ok=True)
            with open(temp, mode, buffering=1 << 20) as f:
                while True:
                    if not self._is_current(did, gen):
                        return
                    piece = r.chunk()
                    if not piece:
                        break
                    try:
                        f.write(piece)
                    except OSError:
                        raise RuntimeError("Cannot save the file (is the device full?).")
                    done += len(piece)
                    with self._lock:
                        it = self._find(did)
                        if it and self._controls.get(did, {}).get("gen") == gen:
                            it["done"] = done
            if not self._is_current(did, gen):
                return
            if total and done != total:
                raise RuntimeError("The download broke off (%d of %d MB)." % (done // 1000000, total // 1000000))
            with self._lock:
                it = self._find(did)
                fname = it["filename"] if it else filename_from_url(url)
            entry = adopt(temp, size=done, filename=fname, url=url, source="link")
            with self._lock:
                ctrl = self._controls.get(did)
                if ctrl and ctrl["gen"] == gen:
                    self._items = [x for x in self._items if x["id"] != did]
                    self._controls.pop(did, None)
            if self._on_done:
                self._on_done(entry)
        except Exception as e:
            if not self._is_current(did, gen):
                return
            try:
                from . import store
                msg = store.why(e) if isinstance(e, http.HttpError) else str(e)
            except Exception:
                msg = str(e)
            if isinstance(e, bundle.BundleError):
                try:
                    os.remove(temp)
                except OSError:
                    pass
            log("project dl: %s failed: %s" % (url, msg))
            with self._lock:
                it = self._find(did)
                ctrl = self._controls.get(did)
                if it and ctrl and ctrl["gen"] == gen and not ctrl["event"].is_set():
                    it["status"] = "error"
                    it["error"] = msg
        finally:
            if r is not None:
                try:
                    r.close()
                except Exception:
                    pass
            with self._lock:
                ctrl = self._controls.get(did)
                # If cancelled while thread was running, ensure temp file is gone.
                if ctrl is None and os.path.isfile(temp):
                    try:
                        os.remove(temp)
                    except OSError:
                        pass
                elif ctrl and ctrl["gen"] == gen and ctrl["action"] == "cancel":
                    try:
                        os.remove(temp)
                    except OSError:
                        pass
                    self._controls.pop(did, None)
