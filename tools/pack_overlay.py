#!/usr/bin/env python3
"""Pack qec_zcu104.bit and the matching .hwh from one build directory into a PYNQ overlay.

Refuses a build whose SUMMARY.txt says timing is not met, has setup failing endpoints or a
negative WHS, lacks the RTL provenance lines (rtl sha256, git HEAD) or has no MM2S framer
(SPEC.md 1.5) with BEATS = ceil_div(NZDET, 64). overlay.json carries the RTL hashes and HEAD.
"""
import hashlib, json, pathlib, re, shutil, sys, zipfile

HWH = "qec_bd.hwh"


def _summary(text, pattern, what):
    m = re.search(pattern, text, re.M)
    if not m:
        raise ValueError(f"{what} not found in SUMMARY.txt")
    return m.group(1)


def pack_overlay(build_dir, out_dir):
    b, o = pathlib.Path(build_dir), pathlib.Path(out_dir)
    bit = b / "qec_zcu104.bit"
    xsa = b / "qec_zcu104.xsa"
    s = (b / "SUMMARY.txt").read_text()
    want = _summary(s, r"^bitstream sha256\s+([0-9a-fA-F]+)", "bitstream sha256").lower()
    bit_bytes = bit.read_bytes()
    got = hashlib.sha256(bit_bytes).hexdigest()
    if got != want:
        raise ValueError(f"bit sha256 {got} != SUMMARY.txt {want}")
    with zipfile.ZipFile(xsa) as z:
        names = z.namelist()
        hits = [n for n in names if n.rsplit("/", 1)[-1] == HWH]
        if not hits:
            found = ", ".join(n for n in names if n.endswith(".hwh"))
            raise ValueError(f"{HWH} not found in {xsa} (found: {found})")
        hwh_bytes = z.read(hits[0])
    d = int(_summary(s, r"^code distance D\s+(\d+)", "code distance D"))
    rounds = int(_summary(s, r"^rounds\s+(\d+)", "rounds"))
    clk = float(_summary(s, r"^pl_clk0\s+requested\s+([0-9.]+)\s*MHz", "pl_clk0"))
    timing = _summary(s, r"^timing\s+(.+?)\s*$", "timing")
    if timing != "all user specified timing constraints are met":
        raise ValueError(f"timing not met: '{timing}'")
    fail = int(_summary(s, r"^setup failing\s+(\d+)\s+of", "setup failing"))
    if fail != 0:
        raise ValueError(f"setup failing {fail} endpoints")
    whs = float(_summary(s, r"^WHS\s+(-?[0-9.]+)\s*ns", "WHS"))
    if whs < 0:
        raise ValueError(f"WHS {whs} ns is negative")
    nzt = 1 if rounds == 1 else rounds + 1
    beats_want = -(-(nzt * (d * d - 1) // 2) // 64)
    beats = int(_summary(s, r"^mm2s framer BEATS\s+(\d+)", "mm2s framer BEATS"))
    if beats != beats_want:
        raise ValueError(f"mm2s framer BEATS {beats}, expected {beats_want} for d{d}_r{rounds}")
    rtl_sha = dict((n, h.lower()) for h, n in
                   re.findall(r"^rtl sha256\s+([0-9a-fA-F]{64})\s+(\S+)\s*$", s, re.M))
    if not rtl_sha:
        raise ValueError("rtl sha256 not found in SUMMARY.txt")
    git_head = _summary(s, r"^git HEAD\s+(.+?)\s*$", "git HEAD")
    o.mkdir(parents=True, exist_ok=True)
    (o / "qec_zcu104.bit").write_bytes(bit_bytes)
    (o / "qec_zcu104.hwh").write_bytes(hwh_bytes)
    info = {"d": d, "rounds": rounds, "pl_clk0_mhz": int(clk) if clk == int(clk) else clk,
            "bit_sha256": got, "hwh_sha256": hashlib.sha256(hwh_bytes).hexdigest(),
            "framer_beats": beats, "timing_met": True, "whs_ns": whs, "git_head": git_head,
            "rtl_sha256": rtl_sha, "source": str(build_dir)}
    (o / "overlay.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def main(argv):
    if len(argv) != 3:
        print("usage: pack_overlay.py BUILD_DIR OUT_DIR", file=sys.stderr)
        return 1
    try:
        pack_overlay(argv[1], argv[2])
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        print(f"pack_overlay: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
