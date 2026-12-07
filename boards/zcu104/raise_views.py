#!/usr/bin/env python3
"""Gives the open qec windows clear titles and brings them to the front, block design last (on top).
XSim and Vivado windows are all titled "Vivado 2025.2" or by project, so they are hard to tell apart.
Only window titles and stacking order change; nothing in Vivado or XSim is touched.
Windows are found by the command line of their process (see VIEWS).
Needs python-xlib. It is not in requirements.txt because only this GUI helper uses it.
usage: raise_views.py [display]   (default :0)"""
import os, sys, time

# view: (pattern in the process command line, window title)
VIEWS = {
    'rtl':  ('rtl_d3_cc.wdb',
             'qec 3/3  XSim waves, RTL qec_top d=3 code capacity: tabs overview, ingest, result'),
    'gate': ('gate_d3_cc.wdb',
             'qec 2/3  XSim waves, routed netlist of qec_top d=3: tabs overview, ingest, result'),
    'bd':   ('open_bd.log',
             'qec 1/3  Block design qec_bd: PS, AXI DMA, qec; Address Editor shows 0xA000_0000 and 0xA001_0000'),
}
ORDER = ['rtl', 'gate', 'bd']  # last one ends on top


def procs():
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                with open(f'/proc/{p}/cmdline', 'rb') as f:
                    cmd = f.read().replace(b'\0', b' ').decode(errors='replace')
                with open(f'/proc/{p}/stat') as f:
                    ppid = int(f.read().rsplit(')', 1)[1].split()[1])
            except OSError:
                continue
            yield int(p), ppid, cmd


def match_views(table, views):
    """table: (pid, ppid, cmdline) rows. Returns {view: pids}: each matching process and all its descendants."""
    def tree(pid):
        out = {pid}
        for p, pp, _ in table:
            if pp == pid and p not in out:
                out |= tree(p)
        return out

    pids = {}
    for v, (pat, _) in views.items():
        for p, _, cmd in table:
            if pat in cmd and '/unwrapped/' in cmd:
                pids.setdefault(v, set()).update(tree(p))
    return pids


def main(argv):
    from Xlib import display, X, Xatom
    from Xlib.protocol import event
    pids = match_views(list(procs()), VIEWS)

    dp = display.Display(argv[1] if len(argv) > 1 else ':0')
    root = dp.screen().root
    A = lambda n: dp.intern_atom(n)
    NET_PID, NET_NAME, UTF8, ACTIVE = A('_NET_WM_PID'), A('_NET_WM_NAME'), A('UTF8_STRING'), A('_NET_ACTIVE_WINDOW')

    def walk(w):
        yield w
        for c in w.query_tree().children:
            yield from walk(c)

    found = {}
    for w in walk(root):
        try:
            prop = w.get_full_property(NET_PID, X.AnyPropertyType)
            name = w.get_wm_name()
        except Exception:
            continue
        if not prop or not name or 'Content window' in name or 'FocusProxy' in name:
            continue
        for v, ps in pids.items():
            if prop.value[0] in ps:
                # prefer the main frame: the largest window of that process
                g = w.get_geometry()
                if v not in found or g.width * g.height > found[v][1]:
                    found[v] = (w, g.width * g.height)

    for v in ORDER:
        if v not in found:
            print(f'NOT_FOUND {v}')
            continue
        w, _ = found[v]
        t = VIEWS[v][1]
        w.change_property(NET_NAME, UTF8, 8, t.encode())
        w.change_property(Xatom.WM_NAME, Xatom.STRING, 8, t.encode('latin-1'))
        ev = event.ClientMessage(window=w, client_type=ACTIVE, data=(32, [2, X.CurrentTime, 0, 0, 0]))
        root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        dp.sync()
        print(f'RAISED {v} 0x{w.id:x} "{t}"')
        time.sleep(0.4)


if __name__ == '__main__':
    main(sys.argv)
