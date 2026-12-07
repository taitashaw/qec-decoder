"""Small X11 helper for the XSim GUI screen grabs of run_integ.sh png (no window manager runs
under Xvfb, so nothing else sizes the window). Uses libX11 and libXtst through ctypes.

  python3 xwin.py list              top-level windows: id, x, y, width, height, map state, name
  python3 xwin.py fit <W> <H>       move the largest mapped top-level window to 0,0 and size W x H
  python3 xwin.py click <X> <Y> [N] N left clicks at screen X,Y (N = 2 is a double click)

DISPLAY comes from the environment (xvfb-run sets it).
"""
import ctypes
import sys
import time

X = ctypes.cdll.LoadLibrary("libX11.so.6")
XT = ctypes.cdll.LoadLibrary("libXtst.so.6")
VP, UL, UI, I = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_int


class Attr(ctypes.Structure):
    _fields_ = [("x", I), ("y", I), ("width", I), ("height", I), ("border_width", I),
                ("depth", I), ("visual", VP), ("root", UL), ("cls", I), ("bit_gravity", I),
                ("win_gravity", I), ("backing_store", I), ("backing_planes", UL),
                ("backing_pixel", UL), ("save_under", I), ("colormap", UL),
                ("map_installed", I), ("map_state", I), ("all_event_masks", ctypes.c_long),
                ("your_event_mask", ctypes.c_long), ("do_not_propagate_mask", ctypes.c_long),
                ("override_redirect", I), ("screen", VP)]


X.XOpenDisplay.restype = VP
X.XOpenDisplay.argtypes = [ctypes.c_char_p]
X.XDefaultRootWindow.restype = UL
X.XDefaultRootWindow.argtypes = [VP]
X.XQueryTree.argtypes = [VP, UL, ctypes.POINTER(UL), ctypes.POINTER(UL),
                         ctypes.POINTER(ctypes.POINTER(UL)), ctypes.POINTER(UI)]
X.XGetWindowAttributes.argtypes = [VP, UL, ctypes.POINTER(Attr)]
X.XFetchName.argtypes = [VP, UL, ctypes.POINTER(ctypes.c_char_p)]
X.XMoveResizeWindow.argtypes = [VP, UL, I, I, UI, UI]
X.XRaiseWindow.argtypes = [VP, UL]
X.XSync.argtypes = [VP, I]
X.XFlush.argtypes = [VP]
XT.XTestFakeMotionEvent.argtypes = [VP, I, I, I, UL]
XT.XTestFakeButtonEvent.argtypes = [VP, UI, I, UL]


def windows(dpy):
    root = X.XDefaultRootWindow(dpy)
    r, p, ch, n = UL(), UL(), ctypes.POINTER(UL)(), UI()
    X.XQueryTree(dpy, root, ctypes.byref(r), ctypes.byref(p), ctypes.byref(ch), ctypes.byref(n))
    out = []
    for i in range(n.value):
        w = ch[i]
        a = Attr()
        X.XGetWindowAttributes(dpy, w, ctypes.byref(a))
        name = ctypes.c_char_p()
        X.XFetchName(dpy, w, ctypes.byref(name))
        out.append((w, a, (name.value or b"").decode("utf-8", "replace")))
    return out


def main(argv):
    dpy = X.XOpenDisplay(None)
    if not dpy:
        print("xwin: cannot open display", file=sys.stderr)
        return 2
    cmd = argv[0] if argv else "list"
    if cmd == "list":
        for w, a, name in windows(dpy):
            print(f"0x{w:x} {a.x} {a.y} {a.width} {a.height} map={a.map_state} "
                  f"override={a.override_redirect} {name}")
        return 0
    if cmd == "fit":
        wd, ht = int(argv[1]), int(argv[2])
        cand = [(a.width * a.height, w, a, name) for w, a, name in windows(dpy)
                if a.map_state == 2 and not a.override_redirect]
        if not cand:
            print("xwin: no mapped top-level window", file=sys.stderr)
            return 1
        _, w, a, name = max(cand)
        X.XMoveResizeWindow(dpy, w, 0, 0, wd, ht)
        X.XRaiseWindow(dpy, w)
        X.XSync(dpy, 0)
        print(f"xwin: fit 0x{w:x} '{name}' from {a.x},{a.y} {a.width}x{a.height} to 0,0 {wd}x{ht}")
        return 0
    if cmd == "click":
        x, y = int(argv[1]), int(argv[2])
        n = int(argv[3]) if len(argv) > 3 else 1
        XT.XTestFakeMotionEvent(dpy, -1, x, y, 0)
        X.XSync(dpy, 0)
        time.sleep(0.2)
        for _ in range(n):
            XT.XTestFakeButtonEvent(dpy, 1, 1, 0)
            XT.XTestFakeButtonEvent(dpy, 1, 0, 0)
            X.XSync(dpy, 0)
            time.sleep(0.08)
        print(f"xwin: {n} click(s) at {x},{y}")
        return 0
    print(__doc__, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
