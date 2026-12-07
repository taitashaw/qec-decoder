"""Board bring-up smoke test: load the overlay, read the identity registers, check the address map.

CLI (from the bundle root on the board):
    $PYNQ_PYTHON sw/board_smoke.py --bit overlay/qec_zcu104.bit --graph graphs/d3_r1.edges
Prints, in order: PYNQ <version>, ID, VERSION, the D/ROUNDS/BEATS/CLK_MHZ/FCLK0 line, the ADDR
line, DMA_IDLE_ATTR yes|no, then SMOKE PASS or SMOKE FAIL <first message>.
When overlay.json beside the .bit has framer_beats, the BEATS register (0x01C, SPEC.md 1.1) must
equal it. An overlay.json that is not JSON, is not an object, or has a framer_beats that is not an
integer gives SMOKE FAIL.
Exit 0 on PASS, 2 on FAIL. It streams no data: registers only (SPEC.md 1.1), no DMA transfer.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qec_regs as r  # noqa: E402
import qec_stream as s  # noqa: E402
from qec_host import DMA_CELL, Backend, check_identity  # noqa: E402

WANT_ADDR = (("qec", r.QEC_BASE), ("dma", r.DMA_BASE))


def smoke(be: Backend, d: int, rounds: int, nzdet: int, pynq_version: str,
          addr: dict[str, int], has_idle: bool, framer_beats: int | None = None) -> list[str]:
    """Return the printed lines; the last is SMOKE PASS or SMOKE FAIL <first message>."""
    lines = [f"PYNQ {pynq_version}",
             f"ID 0x{be.read(r.ID):08X}",
             f"VERSION 0x{be.read(r.VERSION):08X}",
             f"D {be.read(r.D)} ROUNDS {be.read(r.ROUNDS)} BEATS {be.read(r.BEATS)} "
             f"CLK_MHZ {be.read(r.CLK_MHZ)} FCLK0 {be.fclk_mhz():.1f}"]
    msgs = check_identity(be, d, rounds, nzdet)
    if framer_beats is not None and be.read(r.BEATS) != framer_beats:
        msgs.append(f"BEATS {be.read(r.BEATS)} expected overlay.json framer_beats {framer_beats}")
    parts = []
    for name, want in WANT_ADDR:
        got = addr.get(name)
        if got is None:
            parts.append(f"{name} missing")
            msgs.append(f"{name} missing from the overlay ip_dict")
            continue
        parts.append(f"{name} 0x{got:08x}")
        if got != want:
            msgs.append(f"{name} at 0x{got:08x} expected 0x{want:08x}")
    lines.append("ADDR " + " ".join(parts))
    lines.append(f"DMA_IDLE_ATTR {'yes' if has_idle else 'no'}")
    if not has_idle:
        msgs.append(f"{DMA_CELL} channels have no idle attribute")
    lines.append(f"SMOKE FAIL {msgs[0]}" if msgs else "SMOKE PASS")
    return lines


class _RegBackend:
    """Registers through pynq.MMIO at the fixed qec base; no DMA use."""

    def __init__(self, pynq):
        self._pynq = pynq
        self.mmio = pynq.MMIO(r.QEC_BASE, r.QEC_RANGE)

    def read(self, off: int) -> int:
        return int(self.mmio.read(off))

    def write(self, off: int, val: int) -> None:
        self.mmio.write(off, val)

    def run_batch(self, words, out_words, timeout_s):
        raise RuntimeError("board_smoke streams no data")

    def fclk_mhz(self) -> float:
        return float(self._pynq.ps.Clocks.fclk0_mhz)


def _has_idle(ol) -> bool:
    dma = getattr(ol, DMA_CELL, None)
    if dma is None:
        return False
    try:
        return all(isinstance(getattr(getattr(dma, ch), "idle"), bool)
                   for ch in ("sendchannel", "recvchannel"))
    except AttributeError:
        return False


def _json_text(v) -> str:
    t = json.dumps(v)
    return t if len(t) <= 40 else t[:37] + "..."


def overlay_framer_beats(bit: str) -> int | None:
    """framer_beats from overlay.json beside the .bit, or None when the file or the key is absent.

    Raises ValueError when the file is not JSON, its top level is not an object, or framer_beats
    is not an integer (null, a string, a float, true or false, a list or an object).
    """
    path = os.path.join(os.path.dirname(os.path.abspath(bit)), "overlay.json")
    try:
        with open(path) as f:
            j = json.load(f)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as e:
        raise ValueError(f"{path} is not valid JSON: {e}") from None
    if not isinstance(j, dict):
        raise ValueError(f"{path} top level is {_json_text(j)}, expected a JSON object")
    if "framer_beats" not in j:
        return None
    v = j["framer_beats"]
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{path} framer_beats is {_json_text(v)}, expected an integer")
    return v


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="board_smoke.py", description="board bring-up smoke test")
    ap.add_argument("--bit", required=True)
    ap.add_argument("--graph", required=True)
    a = ap.parse_args(argv)
    try:
        d, rounds, nzdet, _ = s.read_graph_header(a.graph)
        fb = overlay_framer_beats(a.bit)
    except (OSError, ValueError) as e:
        print(f"SMOKE FAIL {e}")
        return 2
    try:
        import pynq
        ol = pynq.Overlay(a.bit)
    except Exception as e:  # any load failure is a smoke failure, with its message
        print(f"SMOKE FAIL overlay load: {type(e).__name__}: {e}")
        return 2
    ips = ol.ip_dict
    addr = {name: int(ips[cell]["phys_addr"])
            for name, cell in (("qec", "qec"), ("dma", DMA_CELL)) if cell in ips}
    if addr.get("qec") != r.QEC_BASE:
        # Never read registers at an address the overlay does not map to qec_top.
        print(f"PYNQ {pynq.__version__}")
        q = addr.get("qec")
        print("SMOKE FAIL qec " + ("missing from the overlay ip_dict" if q is None
                                   else f"at 0x{q:08x} expected 0x{r.QEC_BASE:08x}"))
        return 2
    lines = smoke(_RegBackend(pynq), d, rounds, nzdet, str(pynq.__version__), addr,
                  _has_idle(ol), fb)
    for ln in lines:
        print(ln)
    return 0 if lines[-1] == "SMOKE PASS" else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
