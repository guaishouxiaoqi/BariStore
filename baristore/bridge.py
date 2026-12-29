"""The a-Shell bridge (1.5.0, the owner's S1): BariStore runs inside a-Shell's
own process, so Python reaches the web view that shows the page, while
BariStore runs, and puts back what it changed as it quits. The screen's
edge is the page's own swipe (nav.js): WebKit's are off in every web view
it holds (alpha.3's native one at a tab's home showed the exit screen up to
a second late). Read in holzschu/a-shell (master, 2026-12-15) and WebKit:

* a-Shell's history entries before the page's are cleared as the page comes
  (WKBackForwardList's _clear, WebKit's own, which keeps the current entry):
  the exit screen's is then the first, and a-Shell's swipe at its edge goes
  to the terminal (ContentView.swift:1204-1211). WebKit's swipes are turned
  off as each web view is taken, and back on as the bridge puts back.

* The browser is one WKWebView per window, SceneDelegate's `webView` ("The
  WkWebView used for browsing", SceneDelegate.swift:5352).
* The "a-Shell navigator" bar (a SwiftUI NavigationView, its four buttons)
  is hidden in the fallback, the owner's S6; SwiftUI may show it again, so the page asks for
  it again when its size changes, a few times at most.
* "hideWebView", a-Shell's own notification (ContentView.swift:1523-1528),
  takes every window back to its terminal (M19, S20); "showWebView" with a
  web view shows that window's.
* On an iPhone a-Shell runs an ashell:// link's command after the command
  running in that window (SceneDelegate.swift:5671-5697, scene:
  openURLContexts:): BariStore's own, so the link waits for BariStore to
  quit. While BariStore runs, that method's implementation is replaced by
  one of ours that takes BariStore's links to the store at once and hands
  every other URL to a-Shell's own (S28; `catch_links`, `links.py`).
* iPad windows are scenes: one is brought in front and another closed by
  UIApplication's own requests (S29).

* On an iPhone a-Shell lays its browser's web view out itself: at each
  keyboard note it sets a height of the screen less the keyboard and moves
  the view while SwiftUI animates the keyboard (ContentView.swift:1322-1545),
  and at a turn of the device it computes nothing. The page jumps up as the
  keyboard comes and stays at the old size after a turn; nothing the page does
  can mend it, the web view itself moves. So (1.5.1, `present`) the page is
  shown in a web view of BariStore's own, in a plain view controller presented
  full screen over a-Shell's root one, its web view pinned to the top and
  sides and to the top of the view's `keyboardLayoutGuide`: UIKit sizes it
  above the keyboard and turns it with the device, as in any app, and
  a-Shell's layout never touches it. a-Shell's browser is not opened (its
  keyboard code returns at once), and a-Shell gives its terminal no keyboard
  while something is presented over its root (SceneDelegate.swift:6029-6110).
  Public UIKit and WebKit API only. It is the page's one view, on an iPhone and
  an iPad (untested on an iPad): closed at every end of BariStore with the
  terminal back, and handed over to the next build at an update (`hand_over`).
  a-Shell's browser, its navigator bar hidden, is the fallback only where the
  own view cannot be presented (no runtime, a step that fails).
* The own view's web process, when iOS ends it while a-Shell is away, leaves that view
  black: a Home Screen icon (`baristore`, `links.from_url`'s "show") reloads it then
  (`show`), its navigation delegate (`BariStoreWebViewDelegate`, made with the runtime's
  class calls, kept for good) reloads it on `webViewWebContentProcessDidTerminate:`, and
  `shown()` asks its window for the own web view instead of assuming it is there.

Public calls but one (_clear, looked for first): the Objective-C runtime (objc_getClass, sel_registerName,
objc_msgSend, class_getInstanceVariable, object_getIvar, class_getInstanceMethod, method_getImplementation,
method_setImplementation), NSInvocation and
performSelectorOnMainThread:withObject:waitUntilDone: (UIKit and WebKit are
changed on the main thread only, and WebKit read there too, through an
NSPredicate that answers yes or no) and NSNotificationCenter. Only that one
implementation calls back into Python, on an iPhone while BariStore runs
(it never waits for the main thread, and falls back to a-Shell's own at
anything it does not know); `stop` puts a-Shell's own back as its first
step: nothing of BariStore's is left in a-Shell once it quits. Each step is
checked; one that fails undoes what was done.
Off a device (Linux, the tests) there is no runtime and the bridge does
nothing. iOS keeps its system libraries in the shared cache, not as files:
the runtime is opened, never looked for on disk (alpha.1 looked, so it never
started). Untested on a device until the owner says so."""

import ctypes
import itertools
import os
import queue
import threading

from . import ashell, links
from .log import line as log

MAIN_WAIT = 3.0         # seconds a call on the main thread may take; later, the bridge is let go
NAV_AGAIN = 6           # how many times the navigator bar is hidden again (SwiftUI showing it each time)

_id, _sel, _bool, _long, _ulong = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool, ctypes.c_long,
                                    ctypes.c_ulong)
_imp = ctypes.CFUNCTYPE(None, _id, _id, _id, _id)      # scene:openURLContexts: (self, _cmd, scene, contexts)
_webimp = ctypes.CFUNCTYPE(None, _id, _id, _id)  # webViewWebContentProcessDidTerminate: (self, _cmd, webView)


class _Rect(ctypes.Structure):
    """A CGRect by value (the popover's source rect on iPad): four doubles."""

    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double),
                ("w", ctypes.c_double), ("h", ctypes.c_double)]

# The callbacks made, for good: a call may be running on the main thread as one is put back. Kept on ctypes, which
# outlives an update's restart (launcher.py lets BariStore's own modules go).
_kept = vars(ctypes).setdefault("_baristore_imps", [])
_turn = ctypes.CFUNCTYPE(None, ctypes.c_void_p)         # dispatch_sync_f's work function (its context)
STYLES = {"system": 0, "light": 1, "dark": 2}           # UIUserInterfaceStyle of each theme


class Missing(Exception):
    """What the bridge needs is not there (a class, a method, the web view)."""


class Runtime:
    """The Objective-C runtime, through ctypes. Each message is sent with its
    own prototype (arm64 needs the exact one)."""

    FRAMEWORKS = ("/System/Library/Frameworks/Foundation.framework/Foundation",
                  "/System/Library/Frameworks/UIKit.framework/UIKit",
                  "/System/Library/Frameworks/WebKit.framework/WebKit")

    def __init__(self):
        self.objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        for path in self.FRAMEWORKS:
            ctypes.CDLL(path)
        o = self.objc
        o.objc_getClass.restype, o.objc_getClass.argtypes = _id, [ctypes.c_char_p]
        o.sel_registerName.restype, o.sel_registerName.argtypes = _sel, [ctypes.c_char_p]
        o.object_getClass.restype, o.object_getClass.argtypes = _id, [_id]
        o.class_getInstanceVariable.restype, o.class_getInstanceVariable.argtypes = _id, [_id, ctypes.c_char_p]
        o.object_getIvar.restype, o.object_getIvar.argtypes = _id, [_id, _id]
        o.class_getInstanceMethod.restype, o.class_getInstanceMethod.argtypes = _id, [_id, _sel]
        o.method_getImplementation.restype, o.method_getImplementation.argtypes = ctypes.c_void_p, [_id]
        o.method_setImplementation.restype, o.method_setImplementation.argtypes = ctypes.c_void_p, [_id, ctypes.c_void_p]
        self.send_at = ctypes.cast(o.objc_msgSend, ctypes.c_void_p).value
        self.protos = {}
        self.stuck = False
        self.jobs = {}                  # the turns waiting for the main thread, by the context they are sent with
        self.keys = itertools.count(1)
        self.dispatch = self.main_queue = self.callback = None

    def cls(self, name):
        c = self.objc.objc_getClass(name.encode())
        if not c:
            raise Missing("no class %s" % name)
        return c

    def sel(self, name):
        return self.objc.sel_registerName(name.encode())

    def send(self, obj, name, *args, restype=_id, argtypes=()):
        """[obj name args…] on this thread."""
        key = (restype, tuple(argtypes))
        fn = self.protos.get(key)
        if fn is None:
            fn = self.protos[key] = ctypes.CFUNCTYPE(restype, _id, _sel, *argtypes)(self.send_at)
        return fn(obj, self.sel(name), *args)

    def responds(self, obj, name):
        return bool(obj) and self.send(obj, "respondsToSelector:", self.sel(name), restype=_bool, argtypes=[_sel])

    def kind_of(self, obj, class_name):
        try:
            return bool(obj) and self.send(obj, "isKindOfClass:", self.cls(class_name), restype=_bool, argtypes=[_id])
        except Missing:
            return False

    def string(self, text):
        return self.send(self.cls("NSString"), "stringWithUTF8String:", text.encode(), argtypes=[ctypes.c_char_p])

    def text(self, obj):
        if not obj:
            return ""
        raw = self.send(obj, "UTF8String", restype=ctypes.c_char_p)
        return raw.decode("utf-8", "replace") if raw else ""

    def ivar(self, obj, name):
        """A stored property of a Swift class made for Objective-C (its ivar)."""
        v = self.objc.class_getInstanceVariable(self.objc.object_getClass(obj), name.encode())
        return self.objc.object_getIvar(obj, v) if v else None

    def items(self, collection):
        """The objects of an NSArray or NSSet."""
        if not collection:
            return []
        if self.responds(collection, "allObjects"):
            collection = self.send(collection, "allObjects")
        n = self.send(collection, "count", restype=_ulong)
        return [self.send(collection, "objectAtIndex:", i, argtypes=[_ulong]) for i in range(n)]

    def pool(self):
        return Pool(self)

    def class_of(self, obj):
        return self.objc.object_getClass(obj)

    def method(self, cls, name):
        """The Method of `cls`'s instance method `name` (its own or inherited), or None."""
        return self.objc.class_getInstanceMethod(cls, self.sel(name)) or None

    def imp(self, method):
        """The address of a Method's implementation."""
        return self.objc.method_getImplementation(method)

    def set_imp(self, method, address):
        self.objc.method_setImplementation(method, address)

    def make_imp(self, function):
        """(the callback, its address) of a Python function as an implementation
        of scene:openURLContexts:. Keep the callback while the address is used."""
        callback = _imp(function)
        return callback, ctypes.cast(callback, ctypes.c_void_p).value

    def imp_caller(self, address):
        """The implementation at `address`, to call as (self, _cmd, scene, contexts)."""
        return _imp(address)

    def allocate_class(self, name, superclass):
        """A runtime-made class (objc_allocateClassPair), or None where the runtime has no such call."""
        fn = getattr(self.objc, "objc_allocateClassPair", None)
        if fn is None:
            return None
        fn.restype, fn.argtypes = _id, [_id, ctypes.c_char_p, ctypes.c_size_t]
        return fn(superclass, name.encode(), 0)

    def add_method(self, cls, name, callback):
        """`callback` as `cls`'s implementation of `name` (class_addMethod, void(self, _cmd, arg))."""
        fn = getattr(self.objc, "class_addMethod", None)
        if fn is None:
            return False
        fn.restype, fn.argtypes = _bool, [_id, _sel, ctypes.c_void_p, ctypes.c_char_p]
        # "v@:@" void(self, _cmd, one object argument), as the delegate selector is typed.
        return bool(fn(cls, self.sel(name), ctypes.cast(callback, ctypes.c_void_p).value, b"v@@:"))

    def register_class(self, cls):
        fn = getattr(self.objc, "objc_registerClassPair", None)
        if fn is not None:
            fn.restype, fn.argtypes = None, [_id]
            fn(cls)

    def set_class(self, obj, cls):
        """`obj` reclassed as `cls` (object_setClass); whether it took."""
        fn = getattr(self.objc, "object_setClass", None)
        if fn is None:
            return False
        fn.restype, fn.argtypes = _id, [_id, _id]
        return fn(obj, cls) == cls

    def on_main(self, obj, name, args=(), ret=None):
        """[obj name args…] on the main thread, its answer when `ret` (a
        ctypes scalar type) is given. `args`: (ctypes type, value) each. A
        call that does not come back in MAIN_WAIT leaves the bridge stuck."""
        if self.stuck:
            raise Missing("the main thread did not answer before")
        sel = self.sel(name)
        sig = self.send(obj, "methodSignatureForSelector:", sel, argtypes=[_sel])
        if not sig:
            raise Missing("no method %s" % name)
        inv = self.send(self.cls("NSInvocation"), "invocationWithMethodSignature:", sig, argtypes=[_id])
        self.send(inv, "setTarget:", obj, restype=None, argtypes=[_id])
        self.send(inv, "setSelector:", sel, restype=None, argtypes=[_sel])
        kept = []
        for i, (kind, value) in enumerate(args):
            buf = kind(value)
            kept.append(buf)
            self.send(inv, "setArgument:atIndex:", ctypes.addressof(buf), i + 2, restype=None, argtypes=[_id, _long])
        self.send(inv, "retainArguments", restype=None)
        self.send(inv, "retain")
        done = threading.Event()

        def perform():
            self.send(inv, "performSelectorOnMainThread:withObject:waitUntilDone:", self.sel("invoke"), None, True,
                      restype=None, argtypes=[_sel, _id, _bool])
            done.set()

        threading.Thread(target=perform, daemon=True, name="bridge-main").start()
        if not done.wait(MAIN_WAIT):
            self.stuck = True       # the invocation stays kept: the main thread may still run it
            raise Missing("the main thread did not answer %s" % name)
        try:
            if ret is None:
                return None
            buf = ret()
            self.send(inv, "getReturnValue:", ctypes.addressof(buf), restype=None, argtypes=[_id])
            return buf.value
        finally:
            self.send(inv, "release", restype=None)

    def main(self, fn, late=None, always=False):
        """`fn()` on the main thread, in one turn of it and inside an autorelease pool, so a sequence of calls
        sent with `send` runs together and what it makes lives until it returns; its answer, or what it raised.
        The main thread is asked through dispatch_sync_f from a thread of its own, as `on_main` is, and a turn
        that does not come in MAIN_WAIT leaves the bridge stuck and is not run if the main thread gets to it
        later; one that was running then answers to `late(answer)` there instead (what it made is undone).
        `always`: asked even when the bridge is stuck (BariStore's own view is never left over a-Shell). `fn`
        never takes the bridge's lock: the thread that waits may hold it."""
        if self.stuck and not always:
            raise Missing("the main thread did not answer before")
        self._prepare()
        key = next(self.keys)
        job = self.jobs[key] = Turn(fn)
        job.late = late
        done = threading.Event()

        def ask():
            try:
                self._sync(key)
            finally:
                done.set()

        threading.Thread(target=ask, daemon=True, name="bridge-main").start()
        if not done.wait(MAIN_WAIT):
            self.stuck = True
            job.skip = True
            raise Missing("the main thread did not answer")
        if job.error is not None:
            raise job.error
        return job.answer

    def _prepare(self):
        if self.dispatch is not None:
            return
        try:
            libc = ctypes.CDLL(None)
            queue_at = ctypes.addressof(ctypes.c_char.in_dll(libc, "_dispatch_main_q"))
            dispatch = libc.dispatch_sync_f
        except (OSError, AttributeError, ValueError) as e:
            raise Missing("no dispatch_sync_f (%s)" % e)
        dispatch.restype, dispatch.argtypes = None, [ctypes.c_void_p, ctypes.c_void_p, _turn]
        self.callback = _turn(self._run)
        _kept.append(self.callback)
        self.main_queue, self.dispatch = queue_at, dispatch

    def _sync(self, key):
        self.dispatch(self.main_queue, key, self.callback)

    def _run(self, key):
        """The turn `key`, on the main thread; nothing raised into native code."""
        job = self.jobs.pop(key, None)
        if job is None or job.skip:
            return
        try:
            with self.pool():
                job.answer = job.fn()
                if job.skip and job.late is not None:
                    job.late(job.answer)        # the caller gave up while it ran
        except BaseException as e:
            job.error = e


class Turn:
    """What `Runtime.main` waits for."""

    def __init__(self, fn):
        self.fn, self.answer, self.error, self.skip, self.late = fn, None, None, False, None


class Pool:
    """An autorelease pool around what one call of the bridge makes."""

    def __init__(self, rt):
        self.rt = rt

    def __enter__(self):
        self.pool = self.rt.send(self.rt.send(self.rt.cls("NSAutoreleasePool"), "alloc"), "init")
        return self

    def __exit__(self, *exc):
        self.rt.send(self.pool, "drain", restype=None)


def context():
    """This thread's a-Shell window (its scene session's identifier), from
    ios_system's context, which a-Shell sets for a command's own thread
    (SceneDelegate.swift:5247-5253); "" elsewhere (one of Python's threads,
    off a device)."""
    if not ashell.is_ashell():
        return ""
    try:
        get = ctypes.CDLL(None).ios_getContext
    except (OSError, AttributeError):
        return ""
    get.restype, get.argtypes = ctypes.c_void_p, []
    at = get()
    return ctypes.string_at(at).decode("utf-8", "replace") if at else ""


class View:
    """A web view that shows the page, as the bridge changed it."""

    def __init__(self, web_view):
        self.web_view = web_view        # retained while kept
        self.nav = None                 # the navigation controller whose bar is hidden (retained)
        self.nav_again = 0
        self.edge_off = False           # WebKit's swipes at the edges turned off


class Own:
    """BariStore's own view (1.5.1): the view controller that is presented, its web view (both retained
    while kept) and the window it is in (its scene session's identifier). `delegate` is the navigation
    delegate set on the web view (kept, so it outlives a handover), or None."""

    def __init__(self, vc, wv, window, delegate=None):
        self.vc, self.wv, self.window, self.delegate = vc, wv, window, delegate


class Bridge:
    """What the bridge changed in a-Shell, to put it back. `on`: it holds
    the web views that show the page, or BariStore's own."""

    def __init__(self, runtime=None):
        self.rt = runtime
        self.lock = threading.RLock()
        self.on = False
        self.views = []
        self.page_url = ""
        self.given_up = False           # a step failed: a-Shell is left as it is
        self.own = None                 # BariStore's own view (Own)
        self.catch = None               # what catch_links changed in a-Shell (Catch), until put back
        self.catch_lock = threading.Lock()

    @classmethod
    def make(cls, own=None):
        """The bridge where it can be (a-Shell on iOS), else one that does nothing. `own`: the view an update's
        last build handed over (`hand_over`), which this one keeps now."""
        if not ashell.is_ashell():
            return cls(None)
        try:
            bridge = cls(Runtime())
        except (OSError, AttributeError, Missing) as e:
            log("bridge: no Objective-C runtime (%s): the page goes on alone" % e)
            if own:
                own["close"]()
            return cls(None)
        if own:
            bridge.own, bridge.on = Own(own["vc"], own["wv"], own["window"], own.get("delegate")), True
            bridge.page_url = own.get("page_url") or ""
            vars(ctypes)["_baristore_current_bridge"] = bridge
        return bridge

    def state(self):
        """For the page (its `bridge`): whether it holds the page's web views
        (`own`: BariStore's own), and whether the edges are its own swipe."""
        mine = self.own is not None
        return {"on": self.on, "own": mine, "edges": self.on and (mine or all(v.edge_off for v in self.views))}

    def share_file(self, path):
        """Present the system share sheet for one file (1.6.37: the signing
        page's Share, LCSign's way). Returns True only when the sheet was
        presented; the user choosing a destination or cancelling is the
        system's own business and changes nothing here. No completion block
        is handed to UIKit (the 1.6.22-1.6.24 crash): nil, as in `_present`.
        1.6.38: every check that can be made before UIKit is asked to present
        is made first (the file exists, the presenter is BariStore's own
        view controller and is in its window with nothing presented over it,
        the URL is a real file URL), and each step is logged: an ObjC
        exception inside UIKit cannot be caught in Python, so nothing is
        presented unless it is known to be presentable."""
        if self.rt is None:
            log("bridge: share refused: no runtime (%s)" % (path or ""))
            return False
        if not path or not os.path.isfile(path):
            log("bridge: share refused: no such file (%s)" % (path or ""))
            return False
        with self.lock:
            try:
                return bool(self.rt.main(lambda: self._share(path)))
            except Exception as e:
                log("bridge: share sheet failed: %r" % e)
                return False

    def _share(self, path):
        """On the main thread: a UIActivityViewController for `path`, presented
        by BariStore's own view controller (the one showing the page) when
        there is one. Raises Missing when there is nowhere safe to present
        from; the caller then reports failure instead of presenting."""
        rt = self.rt

        def presented(vc):
            return rt.send(vc, "presentedViewController") if rt.responds(vc, "presentedViewController") else None

        presenter = self.own.vc if self.own is not None else None
        if presenter:
            log("bridge: share: presenting from BariStore's own view controller")
        else:
            def identifier(scene):
                return rt.text(rt.send(rt.send(scene, "session"), "persistentIdentifier"))

            app = rt.send(rt.cls("UIApplication"), "sharedApplication")
            scenes = rt.items(rt.send(app, "connectedScenes"))
            want = context()
            scene = next((c for c in scenes if want and identifier(c) == want), None)
            if scene is None:
                scene = scenes[0] if len(scenes) == 1 else next(
                    (c for c in scenes if rt.send(c, "activationState", restype=_long) == 0), None)
            if scene is None:
                raise Missing("no window")
            host = rt.send(scene, "delegate")
            top = rt.send(host, "window") if rt.responds(host, "window") else None
            root = rt.send(top, "rootViewController") if top else None
            if not root:
                raise Missing("no root view controller")
            presenter = root
            while presented(presenter):
                presenter = presented(presenter)
            log("bridge: share: presenting from the window's topmost controller")
        if presented(presenter):
            raise Missing("something is already presented")
        if rt.responds(presenter, "isBeingPresented") and rt.send(presenter, "isBeingPresented", restype=_bool):
            raise Missing("the presenter is still being presented")
        view = rt.send(presenter, "view") if rt.responds(presenter, "view") else None
        if not view:
            raise Missing("the presenter has no view")
        if rt.responds(view, "window") and not rt.send(view, "window"):
            raise Missing("the presenter's view is not in a window")
        url = rt.send(rt.cls("NSURL"), "fileURLWithPath:", rt.string(path), argtypes=[_id])
        if not url:
            raise Missing("no file URL made")
        if rt.responds(url, "isFileURL") and not rt.send(url, "isFileURL", restype=_bool):
            raise Missing("the URL is not a file URL")
        log("bridge: share: %s -> %s" % (path, rt.text(rt.send(url, "absoluteString")) if rt.responds(url, "absoluteString") else "?"))
        items = rt.send(rt.cls("NSArray"), "arrayWithObject:", url, argtypes=[_id])
        if not items:
            raise Missing("no activity items made")
        sheet = rt.send(rt.send(rt.cls("UIActivityViewController"), "alloc"),
                        "initWithActivityItems:applicationActivities:", items, None,
                        argtypes=[_id, _id])
        if not sheet:
            raise Missing("no share sheet made")
        old = getattr(self, "_sheet", None)
        self._sheet = sheet      # kept until the next share or stop: the presenter holds it too
        if rt.responds(sheet, "popoverPresentationController"):
            pop = rt.send(sheet, "popoverPresentationController")
            if pop and rt.responds(pop, "setSourceView:"):
                rt.send(pop, "setSourceView:", view, restype=None, argtypes=[_id])
                if rt.responds(pop, "setSourceRect:"):
                    rt.send(pop, "setSourceRect:", _Rect(0, 0, 1, 1), restype=None, argtypes=[_Rect])
        log("bridge: share: presenting the sheet")
        rt.send(presenter, "presentViewController:animated:completion:", sheet, True, None,
                restype=None, argtypes=[_id, _bool, _id])
        if old and old is not sheet and rt.responds(old, "release"):
            rt.send(old, "release", restype=None)
        return True

    def _bar(self):
        """Whether a-Shell's navigator bar is hidden on every web view held (BariStore's own has none)."""
        return self.on and (self.own is not None or all(v.nav is not None for v in self.views))

    # ------------------------------------------------------------ the web views
    def start(self, page_url):
        """Turns WebKit's swipes off and hides the navigator bar
        on each web view that shows `page_url`, those it did not yet, and
        answers whether it holds them (BariStore's own view is always held). Asked again as the page
        loads and comes in front (another window may show it now). A step
        that fails puts everything back, for good."""
        if self.rt is None:
            return False
        if self.own is not None:        # a-Shell's browsers were blanked as it came (`present`)
            with self.lock:
                self.page_url = page_url
            return True
        if self.given_up:
            return False
        with self.lock:
            self.page_url = page_url
            try:
                with self.rt.pool():
                    found = self._find_web_views()
                    if not found and not self.views and self.own is None:
                        return False        # not shown yet: asked again
                    for wv in found:
                        view = next((v for v in self.views if v.web_view == wv), None)
                        if view is None:
                            view = self._take(wv)
                        self._hide_nav(view)
                if not self.on:
                    log("bridge: on%s" % (" (navigator bar hidden)" if self._bar() else ""))
                self.on = True
                return True
            except Exception as e:      # a runtime that is not as read: never a crash of BariStore
                log("bridge: could not start (%s): a-Shell is left as it is" % e)
                self.given_up = True
                self._undo()
                return False

    def _find_web_views(self):
        """Each window's browser (SceneDelegate's `webView`) that shows the
        page: asked on the main thread whether its address is the page's."""
        rt = self.rt
        app = rt.send(rt.cls("UIApplication"), "sharedApplication")
        shows = self._shows(self.page_url)
        out = []
        for scene in rt.items(rt.send(app, "connectedScenes")):
            wv = self._browser(scene)
            if wv and rt.on_main(shows, "evaluateWithObject:", [(_id, wv)], ret=_bool):
                out.append(wv)
        return out

    def _predicate(self, text):
        return self.rt.send(self.rt.cls("NSPredicate"), "predicateWithFormat:", self.rt.string(text), argtypes=[_id])

    def _shows(self, url):
        """A predicate that answers whether a web view's address is the page's."""
        return self._predicate("URL.absoluteString BEGINSWITH '%s'" % url)

    def _browser(self, scene):
        delegate = self.rt.send(scene, "delegate")
        wv = self.rt.ivar(delegate, "webView") if delegate else None
        return wv if wv and self.rt.kind_of(wv, "WKWebView") else None

    def _take(self, wv):
        if not self.rt.responds(wv, "reload"):
            raise Missing("the web view is not one")
        self.rt.send(wv, "retain")
        view = View(wv)
        self.views.append(view)
        self._edge(view, False)
        return view

    def hide_nav(self):
        """The navigator bar hidden again where SwiftUI showed it (the page
        asks as its size changes); whether it is hidden everywhere."""
        if self.rt is None or not self.on:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    for view in self.views:
                        self._hide_nav(view)
            except Exception as e:
                log("bridge: the navigator bar stays (%s)" % e)
            return self._bar()

    def _hide_nav(self, view):
        """Hides the "a-Shell navigator" bar over `view` (S6); left as it is
        when it cannot be, or keeps coming back."""
        rt = self.rt
        if view.nav_again > NAV_AGAIN:
            return
        nav = view.nav or self._navigation(view.web_view)
        if nav is None:
            return
        if not rt.on_main(nav, "isNavigationBarHidden", ret=_bool):
            if view.nav is not None:
                view.nav_again += 1
                if view.nav_again > NAV_AGAIN:
                    log("bridge: the navigator bar keeps coming back: left as it is")
                    self._show_bar(view)
                    return
            rt.on_main(nav, "setNavigationBarHidden:animated:", [(_bool, True), (_bool, False)])
            if not rt.on_main(nav, "isNavigationBarHidden", ret=_bool):
                log("bridge: the navigator bar could not be hidden")
                return
        if view.nav is None:
            rt.send(nav, "retain")
            view.nav = nav

    def _navigation(self, web_view):
        """The navigation controller over the web view (its responders up)."""
        rt = self.rt
        r = web_view
        for _ in range(64):
            r = rt.send(r, "nextResponder")
            if not r:
                return None
            if rt.kind_of(r, "UIViewController"):
                nav = r if rt.kind_of(r, "UINavigationController") else rt.send(r, "navigationController")
                if nav:
                    return nav
        return None

    def _show_bar(self, view):
        nav, view.nav = view.nav, None
        if nav is not None:
            try:
                self.rt.on_main(nav, "setNavigationBarHidden:animated:", [(_bool, False), (_bool, False)])
            finally:
                self.rt.send(nav, "release", restype=None)

    def clear_history(self):
        """a-Shell's history entries before the page's go, the page's own
        kept (WKBackForwardList's _clear keeps the current entry): the
        exit screen's is then the first, whose swipe at the edge a-Shell
        takes to its terminal (ContentView.swift:1204-1211, only where the
        web view cannot go back). Only where one web view shows the page
        (another window's history is its own); whether it was done."""
        if self.own is not None:
            return True             # nothing of a-Shell's before the page's
        if not self.on or len(self.views) != 1:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    entries = self.rt.on_main(self.views[0].web_view, "backForwardList", ret=_id)
                    if not self.rt.responds(entries, "_clear"):
                        raise Missing("no _clear")
                    self.rt.on_main(entries, "_clear")
                log("bridge: a-Shell's history before the page cleared")
                return True
            except Exception as e:
                log("bridge: a-Shell's history stays (%s)" % e)
                return False

    def _edge(self, view, on):
        if view.edge_off == (not on):
            return
        self.rt.on_main(view.web_view, "setAllowsBackForwardNavigationGestures:", [(_bool, on)])
        view.edge_off = not on

    def shown(self):
        """Whether a web view that shows the page is in a window now (not
        a-Shell's terminal in front of it); None when that cannot be told."""
        if not self.on:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    there = self._predicate("window != nil")
                    views = ([self.own.wv] if self.own else []) + [v.web_view for v in self.views]
                    return any(self.rt.on_main(there, "evaluateWithObject:", [(_id, wv)], ret=_bool)
                               for wv in views)
            except Exception as e:
                log("bridge: could not tell whether the page is shown (%s)" % e)
                return None

    def window_shows(self, window, page_url=""):
        """Whether the a-Shell window `window` (its session's identifier)
        shows the page in its browser (M8: brought in front, not loaded again)."""
        page_url = page_url or self.page_url
        if self.rt is None or not window or not page_url:
            return False
        if self.own_shows(window):
            return True
        rt = self.rt
        with self.lock:
            try:
                with rt.pool():
                    app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                    shows = self._shows(page_url)
                    for scene in rt.items(rt.send(app, "connectedScenes")):
                        if rt.text(rt.send(rt.send(scene, "session"), "persistentIdentifier")) != window:
                            continue
                        wv = self._browser(scene)
                        return bool(wv) and rt.on_main(shows, "evaluateWithObject:", [(_id, wv)], ret=_bool)
            except Exception as e:
                log("bridge: could not tell what the window shows (%s)" % e)
            return False

    def reload(self):
        """The page loaded again in the web views that show it (no new history entry):
        iOS ended its web process while a-Shell was away (M16). The own view is
        loaded by its address, never by `reload` alone: a web process iOS ended
        leaves nothing to reload, so a `reload` there leaves the view blank
        (white) even though it was asked — as `show` does. The load runs on the
        main thread (`Runtime.main`, as `show`/`load`/`_web_ended` do): asked
        from the watch thread straight on the web view, a loadRequest: there
        takes a-Shell down (the white page flashed and the app quit)."""
        if not self.on:
            return False
        with self.lock:
            try:
                with self.rt.pool():
                    for wv in [v.web_view for v in self.views] + ([self.own.wv] if self.own else []):
                        if self.own is not None and wv == self.own.wv and self.page_url:
                            self.rt.main(lambda wv=wv, url=self.page_url: self._load(wv, url))
                        else:
                            self.rt.on_main(wv, "reload", ret=_id)
                log("bridge: the page was loaded again")
                return True
            except Exception as e:
                log("bridge: could not load the page again (%s)" % e)
                return False

    def stop(self, to_terminal=False, keep=False):
        """Puts back all that was changed; with `to_terminal`, a-Shell's
        terminal comes back in front (every window's, M19). BariStore's own
        view is closed with the terminal, whatever the reason (never left
        over a-Shell with no store behind it), unless `keep`: an update
        hands it to the next build (`hand_over`)."""
        if self.rt is None:
            return
        self.put_back_links()
        with self.lock:
            try:
                with self.rt.pool():
                    closed = not keep and self._close_own()
                    self._undo()
                    if to_terminal and not closed:
                        center = self.rt.send(self.rt.cls("NSNotificationCenter"), "defaultCenter")
                        self.rt.on_main(center, "postNotificationName:object:",
                                        [(_id, self.rt.string("hideWebView")), (_id, None)])
                        log("bridge: back to the terminal")
            except Exception as e:
                log("bridge: could not put everything back (%s)" % e)

    def _undo(self):
        errors = []
        views, self.views = self.views, []
        for view in views:
            for step in (self._show_bar, lambda v: self._edge(v, True), self._release):
                try:
                    step(view)
                except Exception as e:
                    errors.append(str(e))
        if self.on and not errors and views:
            log("bridge: a-Shell's bar and swipes put back")
        self.on = self.own is not None
        if errors:
            log("bridge: putting back: %s" % "; ".join(errors))

    def _release(self, view):
        wv, view.web_view = view.web_view, None
        if wv:
            self.rt.send(wv, "release", restype=None)

    # ------------------------------------------------------------ BariStore's own view
    def own_shows(self, window):
        """Whether BariStore's own view is in the a-Shell window `window`."""
        return self.own is not None and bool(window) and window == self.own.window

    def present(self, url, window, theme):
        """The page in a web view of BariStore's own, presented over a-Shell's window `window` (the command's;
        else the only one, else the one in front); whether it is shown. a-Shell's browsers that still show the
        page (an update from a build that used one, a page left by an earlier run) are blanked, so the hidden
        page stops asking. A step that fails undoes what was done: nothing is presented, and a-Shell's browser is
        used (the caller's)."""
        if self.rt is None or self.own is not None:
            return False
        with self.lock:
            try:
                delegate = self._own_delegate()
                vc, wv, where = self.rt.main(lambda: self._present(url, window, theme, delegate),
                                             late=lambda made: self._dismiss(*made[:2], False))
            except Exception as e:
                log("bridge: no own view (%s): a-Shell's browser" % e)
                return False
            self.own, self.on, self.page_url = Own(vc, wv, where, delegate), True, url
            self._blank()
        log("bridge: the page in BariStore's own view")
        return True

    def _present(self, url, window, theme, delegate=None):
        """On the main thread (`Runtime.main`, so no lock here): a web view in a view controller, presented over
        the root one of the window. (the view controller, the web view, the window's identifier), each retained."""
        rt = self.rt

        def identifier(scene):
            return rt.text(rt.send(rt.send(scene, "session"), "persistentIdentifier"))

        app = rt.send(rt.cls("UIApplication"), "sharedApplication")
        scenes = rt.items(rt.send(app, "connectedScenes"))
        scene = next((c for c in scenes if window and identifier(c) == window), None)
        if scene is None:
            scene = scenes[0] if len(scenes) == 1 else next(
                (c for c in scenes if rt.send(c, "activationState", restype=_long) == 0), None)
        if scene is None:
            raise Missing("no window")
        host = rt.send(scene, "delegate")
        top = rt.send(host, "window") if rt.responds(host, "window") else None
        root = rt.send(top, "rootViewController") if top else None
        if not root:
            raise Missing("no root view controller")
        if rt.send(root, "presentedViewController"):
            raise Missing("a-Shell shows something over its window")
        wv = vc = None
        try:
            wv = rt.send(rt.send(rt.cls("WKWebView"), "alloc"), "init")
            vc = rt.send(rt.send(rt.cls("UIViewController"), "alloc"), "init")
            if not wv or not vc:
                raise Missing("no web view made")     # UIKit throws at a nil it is given: never sent one
            colours = rt.cls("UIColor")
            rt.send(top, "endEditing:", True, restype=_bool, argtypes=[_bool])     # a-Shell's terminal's keyboard
            rt.send(wv, "setTranslatesAutoresizingMaskIntoConstraints:", False, restype=None, argtypes=[_bool])
            rt.send(wv, "setOpaque:", False, restype=None, argtypes=[_bool])
            rt.send(wv, "setBackgroundColor:", rt.send(colours, "clearColor"), restype=None, argtypes=[_id])
            if rt.responds(wv, "setInspectable:"):
                rt.send(wv, "setInspectable:", True, restype=None, argtypes=[_bool])
            if delegate is not None:
                rt.send(wv, "setNavigationDelegate:", delegate, restype=None, argtypes=[_id])
            view = rt.send(vc, "view")
            if not view:
                raise Missing("no view")
            # The page's own grey (black in dark): nothing white shows before the page paints.
            rt.send(view, "setBackgroundColor:", rt.send(colours, "systemGroupedBackgroundColor"),
                    restype=None, argtypes=[_id])
            rt.send(view, "addSubview:", wv, restype=None, argtypes=[_id])
            if not rt.responds(view, "keyboardLayoutGuide"):
                raise Missing("no keyboard layout guide")
            guide = rt.send(view, "keyboardLayoutGuide")
            if not guide:
                raise Missing("no keyboard layout guide")
            if rt.responds(guide, "setUsesBottomSafeArea:"):
                rt.send(guide, "setUsesBottomSafeArea:", False, restype=None, argtypes=[_bool])
            for edge, to in (("topAnchor", rt.send(view, "topAnchor")),
                             ("leadingAnchor", rt.send(view, "leadingAnchor")),
                             ("trailingAnchor", rt.send(view, "trailingAnchor")),
                             ("bottomAnchor", rt.send(guide, "topAnchor"))):
                fix = rt.send(rt.send(wv, edge), "constraintEqualToAnchor:", to, argtypes=[_id])
                rt.send(fix, "setActive:", True, restype=None, argtypes=[_bool])
            rt.send(vc, "setModalPresentationStyle:", 0, restype=None, argtypes=[_long])      # full screen
            rt.send(vc, "setModalTransitionStyle:", 2, restype=None, argtypes=[_long])        # cross dissolve
            rt.send(vc, "setOverrideUserInterfaceStyle:", STYLES.get(theme, 0), restype=None, argtypes=[_long])
            self._load(wv, url)
            where = identifier(scene)
            # No completion block. A completion handed to UIKit has to be a real block object
            # (isa / invoke / descriptor); ctypes cannot make one, and a trampoline address
            # passed as one is read as a block header and takes a-Shell down on the first
            # presentation -- 1.6.22 (typed as a method) and 1.6.24 (typed as a block, copied
            # with _Block_copy) both quit on entry on the device, and on 1.6.24 the main
            # thread stopped answering within the 3 s dispatch wait. Loading first and passing
            # no completion is the order 1.6.20 shipped and entered on. The cost, accepted:
            # a load asked before the view is in its window can lay the page out with no
            # bottom safe area (the tab bar a safe area too high until a tab switch) -- the
            # 1.6.22 symptom. Entering the store matters more than that first layout.
            rt.send(root, "presentViewController:animated:completion:", vc, True, None, restype=None,
                    argtypes=[_id, _bool, _id])
            return vc, wv, where
        except BaseException:
            for made in (wv, vc):
                if made:
                    rt.send(made, "release", restype=None)
            raise

    def _close_own(self):
        """BariStore's own view closed, a-Shell's terminal coming back first (its own handler of hideWebView gives
        it the keyboard and resets its browser's state). Whether there was one."""
        own, self.own = self.own, None
        if own is None:
            return False
        self._close(own)
        return True

    def _close(self, own):
        try:
            self.rt.main(lambda: self._dismiss(own.vc, own.wv, True), always=True)
            log("bridge: BariStore's own view closed, back to the terminal")
        except Exception as e:
            log("bridge: could not close BariStore's own view (%s): a-Shell may need to be closed from the app "
                "switcher" % e)

    def _dismiss(self, vc, wv, terminal):
        """On the main thread: the own view's controller dismissed and both let go; with `terminal`, a-Shell's
        terminal comes back first."""
        rt = self.rt
        if terminal:
            rt.send(rt.send(rt.cls("NSNotificationCenter"), "defaultCenter"), "postNotificationName:object:",
                    rt.string("hideWebView"), None, restype=None, argtypes=[_id, _id])
        rt.send(vc, "dismissViewControllerAnimated:completion:", True, None, restype=None, argtypes=[_bool, _id])
        if rt.responds(wv, "setNavigationDelegate:"):
            rt.send(wv, "setNavigationDelegate:", None, restype=None, argtypes=[_id])
        for made in (wv, vc):       # on the main thread: the views go with them
            rt.send(made, "release", restype=None)

    def hand_over(self):
        """BariStore's own view for the next build of an update, and forgotten here: the view controller, the web
        view, the window, and `close` (with the terminal) for a build that does not start."""
        own, self.own = self.own, None
        if own is None:
            return None
        self.on = False
        return {"vc": own.vc, "wv": own.wv, "window": own.window, "delegate": own.delegate,
                "page_url": self.page_url,
                "close": lambda: self._close(own)}

    def load(self, url):
        """The page's address in BariStore's own view (an update's build that serves it on another port)."""
        if self.own is not None:
            self.page_url = url
            try:
                self.rt.main(lambda: self._load(self.own.wv, url))
            except Exception as e:
                log("bridge: the own view could not load the page (%s)" % e)

    def show(self):
        """BariStore's own Home Screen icon tapped while the store runs (`baristore` alone): bring the page
        back. The own view is loaded by its address (`_load`), never by `reload` alone: a web process iOS
        ended while a-Shell was away leaves it black with nothing to reload, and a fresh load of the page's
        address brings it back; loading the address again while it is healthy only reloads the page, as
        a-Shell's own browser does on coming in front. Without an own view the held browsers are reloaded.
        Whether it was brought back; a step that fails is logged and leaves the page as it is."""
        if self.rt is None:
            return False
        with self.lock:
            try:
                if self.own is not None:
                    if self.page_url:
                        self.rt.main(lambda: self._load(self.own.wv, self.page_url))
                    else:
                        self.rt.on_main(self.own.wv, "reload", ret=_id)
                    log("bridge: BariStore's icon was tapped while it runs: the own view loaded again")
                    return True
                if not self.on:
                    return False
                with self.rt.pool():
                    for view in self.views:
                        self.rt.on_main(view.web_view, "reload", ret=_id)
                log("bridge: BariStore's icon was tapped while it runs: the page loaded again")
                return True
            except Exception as e:
                log("bridge: the own view could not be brought back (%s)" % e)
                return False

    def _own_delegate(self):
        """The one navigation delegate for the own web view, made once and kept for good: its class is made
        with the runtime's class calls (a subclass of NSObject, registered, with
        `webViewWebContentProcessDidTerminate:`), and an instance of it is reclassed to it. The callback runs
        on the main thread where WebKit reports the end: it only queues the reload, so it never waits for
        the main thread it runs on. None where the runtime cannot make it: the own view then has no delegate,
        as before."""
        rt = self.rt
        kept = vars(ctypes).setdefault("_baristore_own_delegate", [])
        vars(ctypes)["_baristore_current_bridge"] = self
        if kept:
            return kept[0]
        try:
            with rt.pool():
                cls = rt.cls("BariStoreWebViewDelegate")
        except Exception:
            cls = None
        if cls is None:
            def terminated(this, _cmd, web_view):
                bridge = vars(ctypes).get("_baristore_current_bridge") or self
                try:
                    threading.Thread(target=bridge._web_ended, args=(web_view,), daemon=True,
                                     name="own-web-ended").start()
                except Exception:
                    pass
            callback = _webimp(terminated)
            _kept.append(callback)
            try:
                with rt.pool():
                    cls = rt.allocate_class("BariStoreWebViewDelegate", rt.cls("NSObject"))
                    if not cls or not rt.add_method(cls, "webViewWebContentProcessDidTerminate:", callback):
                        raise Missing("no delegate class")
                    rt.register_class(cls)
                    delegate = rt.send(rt.send(cls, "alloc"), "init")
                    if not delegate or not rt.set_class(delegate, cls):
                        raise Missing("no delegate instance")
                kept.append(delegate)
                return delegate
            except Exception as e:
                log("bridge: the own view's web delegate could not be made (%s)" % e)
                return None
        try:
            with rt.pool():
                delegate = rt.send(rt.send(cls, "alloc"), "init")
            if delegate:
                kept.append(delegate)
                return delegate
        except Exception:
            pass
        return None

    def _web_ended(self, web_view):
        """The own web view's web process ended (its delegate's callback, off the main thread): load the
        page's address again, as `show` does. Another web view, or none held any more, is left alone."""
        try:
            with self.lock:
                own = self.own
                if own is None or web_view != own.wv:
                    return
                if self.page_url:
                    self.rt.main(lambda: self._load(own.wv, self.page_url))
                else:
                    self.rt.on_main(own.wv, "reload", ret=_id)
            log("bridge: the own view's web process ended: the page loaded again")
        except Exception as e:
            log("bridge: the own view could not load the page again (%s)" % e)

    def _load(self, wv, url):
        rt = self.rt
        address = rt.send(rt.cls("NSURL"), "URLWithString:", rt.string(url), argtypes=[_id])
        if not address:
            raise Missing("not an address")
        rt.send(wv, "loadRequest:", rt.send(rt.cls("NSURLRequest"), "requestWithURL:", address, argtypes=[_id]),
                argtypes=[_id])

    def look(self, theme):
        """BariStore's own view in the theme (Appearance): its colours, and the status bar's, follow."""
        if self.own is None:
            return
        try:
            self.rt.main(lambda: self.rt.send(self.own.vc, "setOverrideUserInterfaceStyle:", STYLES.get(theme, 0),
                                              restype=None, argtypes=[_long]))
        except Exception as e:
            log("bridge: the own view keeps its theme (%s)" % e)

    def _blank(self):
        """a-Shell's browsers that show the page (those the bridge took too), blank, and put back."""
        try:
            with self.rt.pool():
                shown = [v.web_view for v in self.views]
                shown += [wv for wv in self._find_web_views() if wv not in shown]
                for wv in shown:
                    self.rt.on_main(wv, "loadHTMLString:baseURL:", [(_id, self.rt.string("")), (_id, None)])
        except Exception as e:
            log("bridge: a-Shell's browser keeps the page (%s)" % e)
        self._undo()

    def keep_running(self, seconds):
        """iOS suspends a-Shell within seconds behind another app, which has no background task of its own: a
        UIApplication background task (public API, no handler) keeps it running while Safari asks for a profile.
        Ended after `seconds` at the latest, never left (iOS ends an app whose task outlives its time). Returns
        its `end()`, which may be called more than once; one that does nothing where there is no task."""
        rt, ended, once = self.rt, threading.Event(), threading.Lock()
        if rt is None:
            return lambda: None
        try:
            app = rt.send(rt.cls("UIApplication"), "sharedApplication")

            def finish(task):       # on the main thread
                if task:
                    rt.send(app, "endBackgroundTask:", task, restype=None, argtypes=[_ulong])
            # A begin that comes after its wait gave up is ended at once (`late`): never a task no one ends.
            task = rt.main(lambda: rt.send(app, "beginBackgroundTaskWithName:expirationHandler:", rt.string("BariStore"),
                                           None, restype=_ulong, argtypes=[_id, _id]), late=finish)
        except Exception as e:
            log("bridge: no background task (%s)" % e)
            return lambda: None
        if not task:
            log("bridge: iOS gave no background task")
            return lambda: None

        def end():
            with once:
                if ended.is_set():
                    return
                ended.set()
            timer.cancel()      # no timer left behind an early end
            try:
                rt.main(lambda: finish(task), always=True)
            except Exception as e:
                log("bridge: the background task did not end (%s)" % e)
        timer = threading.Timer(seconds, end)
        timer.daemon = True
        timer.start()
        return end

    # ------------------------------------------------------------ iPad windows
    def ipad(self):
        """Whether a-Shell opens each link in a window of its own (its
        SceneDelegate asks UIDevice's model for "iPad"), not in the queue of
        the window BariStore runs in."""
        if self.rt is None:
            return False
        try:
            with self.rt.pool():
                device = self.rt.send(self.rt.cls("UIDevice"), "currentDevice")
                return self.rt.text(self.rt.send(device, "model")).startswith("iPad")
        except Exception as e:
            log("bridge: could not tell the device's model (%s)" % e)
            return False

    def windows(self):
        """The windows (their sessions' identifiers) that show the page: BariStore's own view's first, then
        those whose browser shows it."""
        if self.rt is None:
            return []
        rt = self.rt
        out = [self.own.window] if self.own is not None else []
        if not self.page_url:
            return out
        with self.lock:
            try:
                with rt.pool():
                    app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                    shows = self._shows(self.page_url)
                    for scene in rt.items(rt.send(app, "connectedScenes")):
                        wv = self._browser(scene)
                        if wv and rt.on_main(shows, "evaluateWithObject:", [(_id, wv)], ret=_bool):
                            out.append(rt.text(rt.send(rt.send(scene, "session"), "persistentIdentifier")))
                    return [w for i, w in enumerate(out) if w not in out[:i]]
            except Exception as e:
                log("bridge: could not list the windows (%s)" % e)
                return out

    def to_window(self, show, close):
        """Brings the window whose session is `show` in front and closes the
        one whose session is `close` (an iPad's link, S29); whether both were
        found and asked for."""
        if self.rt is None or not show or not close or show == close:
            return False
        rt = self.rt
        try:
            with rt.pool():
                app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                sessions = {}
                for scene in rt.items(rt.send(app, "connectedScenes")):
                    s = rt.send(scene, "session")
                    sessions[rt.text(rt.send(s, "persistentIdentifier"))] = s
                if show not in sessions or close not in sessions:
                    raise Missing("the windows are not both there")
                rt.on_main(app, "requestSceneSessionActivation:userActivity:options:errorHandler:",
                           [(_id, sessions[show]), (_id, None), (_id, None), (_id, None)])
                rt.on_main(app, "requestSceneSessionDestruction:options:errorHandler:",
                           [(_id, sessions[close]), (_id, None), (_id, None)])
            log("bridge: the link's window closed, BariStore's in front")
            return True
        except Exception as e:
            log("bridge: the link's window stays (%s)" % e)
            return False

    # ------------------------------------------------------------ links on an iPhone
    def catch_links(self, take, wants):
        """On an iPhone, BariStore's links tapped while it runs go to
        `take(link)` (links.read's) at once, from a thread of their own, and
        BariStore's own Home Screen icon (`baristore`: links.from_url) is
        answered by the store being in front already:
        a-Shell's `scene:openURLContexts:` is replaced by one that takes a
        set of them and hands any other (another URL, a mixed
        set, one it cannot read, `wants()` false) to a-Shell's own, with the
        same arguments (S28). It never raises into Objective-C and never
        waits for the main thread it runs on. `stop` puts a-Shell's own
        back first. Whether it is installed; a step that fails leaves
        a-Shell as it is (the link then opens once BariStore quits)."""
        if self.rt is None or self.ipad():
            return False
        rt = self.rt
        with self.catch_lock:       # `put_back_links` (a quit) may come while the handler is being put in
            if self.catch is not None:
                return False
            try:
                with rt.pool():
                    app = rt.send(rt.cls("UIApplication"), "sharedApplication")
                    delegates = [rt.send(scene, "delegate") for scene in rt.items(rt.send(app, "connectedScenes"))]
                    delegate = next((d for d in delegates if d), None)
                    if delegate is None:
                        raise Missing("no scene delegate")
                    method = rt.method(rt.class_of(delegate), "scene:openURLContexts:")
                    if method is None:
                        raise Missing("no scene:openURLContexts:")
                    original = rt.imp(method)
                    found = queue.Queue()
                    callback, ours = rt.make_imp(self._handler(rt.imp_caller(original), found, wants))
                    _kept.append(callback)
                    rt.set_imp(method, ours)
                self.catch = Catch(method, original, found)
            except Exception as e:
                log("bridge: links are not taken from a-Shell's handler (%s): a link waits until BariStore quits" % e)
                return False
        threading.Thread(target=self._deliver, args=(found, take), daemon=True, name="links").start()
        log("bridge: links reach the running BariStore")
        return True

    def _handler(self, original, found, wants):
        """a-Shell's `scene:openURLContexts:`, as BariStore replaces it: on
        a-Shell's main thread, so only plain Python and messages sent from
        here, no lock of the bridge and nothing that waits for the main thread."""
        rt = self.rt

        def handler(this, cmd, scene, contexts):
            taken = False
            try:
                if wants():
                    with rt.pool():
                        urls = [rt.text(rt.send(rt.send(c, "URL"), "absoluteString")) for c in rt.items(contexts)]
                    args = [links.from_url(u) for u in urls]
                    if args and all(a is not None for a in args):
                        taken = True
                        for a in args:
                            found.put(a)
            except BaseException:
                pass
            if not taken:
                try:
                    original(this, cmd, scene, contexts)
                except BaseException:
                    pass
        return handler

    def _deliver(self, found, take):
        while True:
            args = found.get()
            if args is None:
                return
            try:
                if isinstance(args, dict):
                    if not self.show():
                        log("bridge: BariStore's icon was tapped while it runs: the store is in front")
                    continue
                link = links.read(args)
                log("bridge: a link came while BariStore runs (%s)" % (link["kind"] or "an error"))
                take(link)
            except Exception as e:
                log("bridge: a link could not be opened (%s)" % type(e).__name__)

    def put_back_links(self):
        """a-Shell's own `scene:openURLContexts:` back, whatever is there now
        (ours must not outlive BariStore; nothing else replaces it); twice is
        harmless. Direct, without the bridge's lock."""
        with self.catch_lock:
            caught, self.catch = self.catch, None
        if caught is None:
            return
        try:
            self.rt.set_imp(caught.method, caught.original)
            log("bridge: links go to a-Shell again")
        except Exception as e:
            log("bridge: could not put a-Shell's link handler back (%s)" % e)
        caught.found.put(None)


class Catch:
    """What `catch_links` changed: the Method, a-Shell's own implementation
    (its address), and the links waiting for `Bridge._deliver`."""

    def __init__(self, method, original, found):
        self.method, self.original, self.found = method, original, found
