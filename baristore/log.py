"""One log for everything: timestamped lines in ~/.baristore/baristore.log
(its newest part only, see `trim`), and the last lines in memory for the
page and `baristore log`."""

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
    is untouched: its later lines simply append after the marker."""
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
