import pathlib, re, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sw"))
import qec_regs as r

NAMES = ["CTRL", "STATUS", "ID", "VERSION", "D", "ROUNDS", "NZDET", "BEATS", "BATCH_LEN",
         "HIST_SHIFT", "CLK_MHZ", "RES_BEATS", "NEDGE", "SHOTS_IN", "SHOTS_DONE", "LEN_ERRS",
         "OVERFLOWS", "PRED_ONES", "EVENTS_TOTAL", "CYCLES_LAST", "CYCLES_MAX", "CYCLES_SUM_LO",
         "CYCLES_SUM_HI"]

def spec_offsets():
    text = (ROOT / "SPEC.md").read_text()
    return {m.group(2): int(m.group(1), 16)
            for m in re.finditer(r"^\| 0x([0-9A-F]{3}) \| ([A-Z_0-9]+) \|", text, re.M)}

def test_every_offset_matches_spec():
    spec = spec_offsets()
    for n in NAMES:
        assert getattr(r, n) == spec[n], n

def test_n_det_is_absent_and_nzdet_is_0x018():
    assert not hasattr(r, "N_DET")
    assert r.NZDET == 0x018

def test_hist_row_in_spec():
    assert "| 0x080 + 4k | HIST[k], k = 0..15 |" in (ROOT / "SPEC.md").read_text()
    assert r.HIST0 == 0x080

def test_fixed_values():
    assert r.QEC_BASE == 0xA0000000 and r.QEC_RANGE == 4096
    assert r.DMA_BASE == 0xA0010000 and r.DMA_RANGE == 65536
    assert r.ID_VALUE == 0x51454344 and r.VERSION_VALUE == 0x00010000
    assert r.DMA_MAX_BYTES == 67108863
    assert (r.CTRL_ENABLE, r.CTRL_CLEAR, r.CTRL_IRQ_EN) == (1, 2, 4)
    assert (r.STATUS_BUSY, r.STATUS_BATCH_DONE, r.STATUS_ERR_SEEN) == (1, 2, 4)
    assert r.COUNTER_NAMES == ("SHOTS_IN", "SHOTS_DONE", "LEN_ERRS", "OVERFLOWS", "PRED_ONES",
                               "EVENTS_TOTAL", "CYCLES_LAST", "CYCLES_MAX", "CYCLES_SUM_LO",
                               "CYCLES_SUM_HI")
