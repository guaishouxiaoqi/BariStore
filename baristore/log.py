"""One log for everything: timestamped lines in ~/.baristore/baristore.log
(its newest part only, see `trim`), and the last lines in memory for the
page and `baristore log`.

1.6.41: the signing page's per-task log gets its own in-memory buffer
(`_task_recent` + `task_lines`), keyed by the task's `started_ms` stamp.
Clearing the full log (Options › Log › Clear log) empties the file and
`_recent` only — never the running task's buffer — so the signing page
keeps showing this task's lines and the "log: cleared" marker never
appears there. The buffer is display-only: polling it never writes a
line back into the cleared file."""

import collections
import os
import sys
import threading
import time

from . import state

KEEP = 400
MAX_FILE = 2 << 20          # a log file longer than this ...
TRIMMED = 512 << 10         # ... is cut to its last this many bytes

_lock = threading.Lock()
_recent = collections.deque(maxlen=KEEP)
_task_recent = collections.deque(maxlen=KEEP)
_task_since = ""            # HH:MM:SS of the current task's start ("" = none)
_file = None
_written = 0


def trim(path):
    """Cuts a log that grew past MAX_FILE to its last lines: it is only
    ever appended to."""
    try:
        size = os.path.getsize(path)
        if size <= MAX_FILE:
            return
        with open(path, "rb") as f:
            f.seek(size - TRIMMED)
            tail = f.read()
    except OSError:
        return
    start = tail.find(b"\n") + 1
    try:
        state.write_private(path, tail[start:])
    except OSError:
        pass


def stamp():
    # 1.6.37: local time with milliseconds (HH:MM:SS.mmm), as the signing
    # page shows it LCSign-style; the device's own clock, no UTC "Z".
    now = time.time()
    return time.strftime("%H:%M:%S", time.localtime(now)) + ".%03d" % int(now % 1 * 1000)


def line(text):
    """One line, written whole (two threads' lines never run into each
    other)."""
    global _file, _written
    entry = "%s %s" % (stamp(), text)
    if os.environ.get("BARISTORE_ECHO"):
        print(entry, file=sys.stderr, flush=True)
    with _lock:
        path = state.path("baristore.log")
        if _written % 1000 == 0:
            if _file is not None:
                _file.close()
                _file = None
            trim(path)
        _written += 1
        try:
            if _file is None:
                os.makedirs(state.home(), exist_ok=True)
                _file = open(path, "a", encoding="utf-8")
            _file.write(entry + "\n")
            _file.flush()
        except OSError:
            _file = None
        _recent.append(entry)
        # 1.6.41: the running task's own buffer takes the line too (same
        # lock, same order) — unless it is the clear marker, which belongs
        # to the full log only and never to the signing page.
        if _task_since and entry[:8] >= _task_since and not entry[13:].startswith("log: cleared"):
            _task_recent.append(entry)


def begin_task(started_ms):
    """1.6.41: a task starts (App.spawn passes its `started_ms`): its
    signing-page buffer begins empty at that second. Called before the
    task's first line is logged, so nothing of this task is missed and
    nothing of the previous one is kept."""
    global _task_since
    with _lock:
        try:
            _task_since = time.strftime("%H:%M:%S", time.localtime(started_ms / 1000))
        except (ValueError, OSError, OverflowError):
            _task_since = ""
        _task_recent.clear()


def task_lines(since_ms=0):
    """1.6.41: the current task's own lines for the signing page
    (`/api/tasklog`): from the task buffer only, never the cleared
    `_recent`. `since_ms` still filters by the page's task start as a
    safety net. Read-only — nothing is written back anywhere."""
    with _lock:
        lines = list(_task_recent)
    if since_ms:
        try:
            stamp = time.strftime("%H:%M:%S", time.localtime(since_ms / 1000))
        except (ValueError, OSError, OverflowError):
            stamp = ""
        if stamp:
            lines = [ln for ln in lines if ln[:8] >= stamp]
    return lines


def recent():
    with _lock:
        return list(_recent)


def clear():
    """1.6.40: empties the log (Options › Log › Clear log) so a fresh problem
    starts from a clean record. Truncates the held file in place under the
    write lock — never unlinks it — so the handle other code holds stays
    valid and later lines append at the (now zero) end with no hole; the
    in-memory recent lines go too, so the signing page, `baristore log`
    and the doctor report all show the same emptied log. One marker line
    is written so the emptiness itself is on the record. A running task
    is untouched: its later lines simply append after the marker.

    1.6.41: the signing page's per-task buffer (`_task_recent`) is NOT
    touched here, and the marker is never added to it — the page keeps
    this task's lines, and the marker stays a full-log-only record. The
    task's later lines are new events and do enter the file as usual."""
    global _file
    with _lock:
        path = state.path("baristore.log")
        try:
            os.makedirs(state.home(), exist_ok=True)
            if _file is None:
                _file = open(path, "a", encoding="utf-8")
            _file.flush()
            _file.seek(0)
            _file.truncate(0)
            _file.flush()
        except OSError:
            try:
                if _file is not None:
                    _file.close()
            except OSError:
                pass
            _file = None
            try:
                with open(path, "w", encoding="utf-8"):
                    pass
            except OSError:
                pass
        _recent.clear()
        entry = "%s %s" % (stamp(), "log: cleared")
        if os.environ.get("BARISTORE_ECHO"):
            print(entry, file=sys.stderr, flush=True)
        try:
            if _file is None:
                _file = open(path, "a", encoding="utf-8")
            _file.write(entry + "\n")
            _file.flush()
        except OSError:
            _file = None
        _recent.append(entry)
