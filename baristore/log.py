"""One log for everything: timestamped lines in ~/.baristore/baristore.log
(its newest part only, see `trim`), and the last lines in memory for the
page and `baristore log`.

1.6.41: the signing page's per-task log gets its own in-memory buffer
(`_task_recent` + `task_lines`), keyed by the task's `started_ms` stamp.
Clearing the full log (Options › Log › Clear log) empties the file and
`_recent` only — never the running task's buffer — so the signing page
keeps showing this task's lines and the "log: cleared" marker never
appears there. The buffer is display-only: polling it never writes a
line back into the cleared file.

1.6.42 (真机反馈 "日志清不掉，清完了又显示了"): clearing replaces the
whole file instead of truncating the held handle in place. An in-place
truncate only works while this process is the only writer: a second
writer still holding the old file (another a-Shell window/process, or
the previous build's module after an in-place update reloads it while
its task thread still runs) appends its next line into the same file,
and the pre-clear lines are back on the Log page. Replacing the file
via `state.write_private` (temp file + os.replace) puts the marker in a
new inode: writers to the old inode keep writing to the unlinked file
nobody reads, and every reader (Log page, `baristore log`, doctor
report) sees only the marker and lines written after the clear. The
held handle is closed and reopened on the new file, so this process's
own later lines land in the new file with no hole."""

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
    starts from a clean record. The in-memory recent lines go, so the
    signing page, `baristore log` and the doctor report all show the
    same emptied log. One marker line is written so the emptiness
    itself is on the record. A running task is untouched: its later
    lines simply append after the marker.

    1.6.41: the signing page's per-task buffer (`_task_recent`) is NOT
    touched here, and the marker is never added to it — the page keeps
    this task's lines, and the marker stays a full-log-only record. The
    task's later lines are new events and do enter the file as usual.

    1.6.42 (真机反馈 "日志清不掉，清完了又显示了"): the file is REPLACED
    whole (temp file + os.replace via state.write_private) instead of
    truncated in place. Truncating the shared inode (1.6.40) left every
    other holder of that inode — a second a-Shell window/process, or
    the pre-update module a task thread still writes through after the
    launcher reloads baristore in place — able to append pre-clear-era
    lines straight back into the file the Log page reads. After the
    replace those writers keep appending to the unlinked old inode,
    which no reader opens again. Our own held handle is closed first
    (its buffered tail, if any, dies with the old inode and never lands
    in the new file) and reopened on the new file for the marker, so
    later lines append with no hole."""
    global _file
    with _lock:
        path = state.path("baristore.log")
        entry = "%s %s" % (stamp(), "log: cleared")
        if os.environ.get("BARISTORE_ECHO"):
            print(entry, file=sys.stderr, flush=True)
        # Close our handle first: anything still buffered in it belongs
        # to the old inode and must not be flushed into the new file.
        if _file is not None:
            try:
                _file.close()
            except OSError:
                pass
            _file = None
        try:
            state.write_private(path, entry + "\n")
        except OSError:
            try:
                os.makedirs(state.home(), exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(entry + "\n")
            except OSError:
                pass
        _recent.clear()
        try:
            if _file is None:
                os.makedirs(state.home(), exist_ok=True)
                _file = open(path, "a", encoding="utf-8")
            # The new file already holds exactly the marker line
            # (write_private above, or the "w" fallback). Just reopen
            # our held handle on it, positioned at the end, so later
            # lines append after the marker with no duplicate and no hole.
            _file.seek(0, os.SEEK_END)
        except OSError:
            _file = None
            # Fall back to the file write_private already made.
            try:
                with open(path, "a", encoding="utf-8") as f:
                    pass
            except OSError:
                pass
        _recent.append(entry)
