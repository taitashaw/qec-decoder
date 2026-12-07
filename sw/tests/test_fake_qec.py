import pathlib, sys
import numpy as np
import pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sw")); sys.path.insert(0, str(ROOT / "sw" / "tests"))
import qec_regs as r, qec_stream as s
from fake_qec import FakeQec

def test_three_shots_batch_two():
    f = FakeQec(3, 1, 9, [(1, [3, 4], 37), (0, [], 40), (1, [0], 300)])
    f.write(r.BATCH_LEN, 2); f.write(r.HIST_SHIFT, 4); f.write(r.CTRL, r.CTRL_ENABLE)
    out = f.run_batch(s.pack_shots(bytes([0x06, 0x00]), 4), 4, 1.0)
    assert [int(x) for x in out] == [0x0000002500000201, 0x18, 0x0000002801000000, 0]
    assert f.tlast_index == [3]
    f.write(r.CTRL, 0); f.write(r.BATCH_LEN, 1); f.write(r.CTRL, r.CTRL_ENABLE)
    out = f.run_batch(s.pack_shots(bytes([0x01]), 4), 2, 1.0)
    assert int(out[0]) == s.make_header(1, 0, 0, 1, 2, 300) and int(out[1]) == 1
    f.write(r.CTRL, 0)
    assert f.read(r.ID) == 0x51454344 and f.read(r.D) == 3 and f.read(r.ROUNDS) == 1
    assert f.read(r.BEATS) == 1 and f.read(r.CLK_MHZ) == 150
    assert (f.read(r.SHOTS_IN), f.read(r.SHOTS_DONE), f.read(r.PRED_ONES)) == (3, 3, 2)
    assert (f.read(r.EVENTS_TOTAL), f.read(r.CYCLES_MAX), f.read(r.CYCLES_LAST)) == (3, 300, 300)
    assert f.read(r.CYCLES_SUM_LO) == 377 and f.read(r.CYCLES_SUM_HI) == 0
    assert f.read(r.HIST0 + 4 * 2) == 2 and f.read(r.HIST0 + 4 * 15) == 1
    assert f.batch_len_writes == [2, 1]

def test_clear_and_disabled():
    f = FakeQec(3, 1, 9, [(0, [], 5)])
    assert f.run_batch(s.pack_shots(b"\x00", 4), 2, 1.0) is None     # ENABLE is 0
    f.write(r.CTRL, r.CTRL_ENABLE); f.run_batch(s.pack_shots(b"\x00", 4), 2, 1.0)
    f.write(r.CTRL, 0); f.write(r.CTRL, r.CTRL_CLEAR)
    assert f.read(r.SHOTS_DONE) == 0 and f.read(r.CTRL) & r.CTRL_ENABLE == 0

def test_clear_contract_raises():
    """SPEC 1.2: CLEAR only while ENABLE = 0 and with bit 0 = 0 in the same write."""
    f = FakeQec(3, 1, 9, [(0, [], 5)])
    with pytest.raises(ValueError, match="CLEAR only with ENABLE = 0"):
        f.write(r.CTRL, r.CTRL_CLEAR | r.CTRL_ENABLE)
    f.write(r.CTRL, r.CTRL_ENABLE)
    with pytest.raises(ValueError, match="CLEAR only with ENABLE = 0"):
        f.write(r.CTRL, r.CTRL_CLEAR)
    f.write(r.CTRL, 0); f.write(r.CTRL, r.CTRL_CLEAR)      # allowed

def test_framer_splits_one_transfer():
    """One MM2S transfer with TLAST only on its last word: the framer model gives one packet
    per BEATS words; without it the transfer is one LEN_ERR packet and S2MM never sees TLAST."""
    ans = [(0, [], 5)] * 3
    words = s.pack_shots(bytes([0x01, 0x03, 0x07]), 4)
    f = FakeQec(3, 1, 9, ans)
    f.write(r.BATCH_LEN, 3); f.write(r.CTRL, r.CTRL_ENABLE)
    res = s.parse_results(f.run_batch(words, 6, 1.0), 9, 3)
    assert [x.num_events for x in res] == [1, 2, 3] and not any(x.len_err for x in res)
    g = FakeQec(3, 1, 9, ans, framer=False)
    g.write(r.BATCH_LEN, 3); g.write(r.CTRL, r.CTRL_ENABLE)
    assert g.run_batch(words, 6, 1.0) is None
    assert g.read(r.SHOTS_IN) == 1

def test_faults():
    f = FakeQec(3, 1, 9, [(1, [2], 9)] * 3, overflow_at=1, len_err_at=2, corrupt_counter="PRED_ONES")
    f.write(r.BATCH_LEN, 3); f.write(r.CTRL, r.CTRL_ENABLE)
    res = s.parse_results(f.run_batch(s.pack_shots(b"\x03\x03\x03", 4), 6, 1.0), 9, 3)
    assert (res[1].overflow, res[1].pred, int(res[1].corr.sum())) == (1, 0, 0)
    assert (res[2].len_err, res[2].num_events) == (1, 0)
    f.write(r.CTRL, 0)
    assert f.read(r.PRED_ONES) == 2          # 1 true plus 1 corruption
