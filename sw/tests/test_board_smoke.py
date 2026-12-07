import pathlib, sys
import pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sw")); sys.path.insert(0, str(ROOT / "sw" / "tests"))
import board_smoke as b
from fake_qec import FakeQec

ADDR = {"qec": 0xA0000000, "dma": 0xA0010000}

def test_pass():
    lines = b.smoke(FakeQec(3, 1, 9, []), 3, 1, 4, "4.0.0", ADDR, True)
    assert lines == ["PYNQ 4.0.0", "ID 0x51454344", "VERSION 0x00010000",
                     "D 3 ROUNDS 1 BEATS 1 CLK_MHZ 150 FCLK0 150.0",
                     "ADDR qec 0xa0000000 dma 0xa0010000", "DMA_IDLE_ATTR yes", "SMOKE PASS"]

def test_fail_on_address_and_idle():
    lines = b.smoke(FakeQec(3, 1, 9, []), 3, 1, 4, "4.0.0", {"qec": 0xA0000000, "dma": 0xA0100000}, False)
    assert lines[-1] == "SMOKE FAIL dma at 0xa0100000 expected 0xa0010000"
    assert "DMA_IDLE_ATTR no" in lines

def test_framer_beats_from_overlay_json(tmp_path):
    assert b.overlay_framer_beats(str(tmp_path / "qec_zcu104.bit")) is None
    (tmp_path / "overlay.json").write_text('{"framer_beats": 2}')
    fb = b.overlay_framer_beats(str(tmp_path / "qec_zcu104.bit"))
    assert fb == 2
    assert b.smoke(FakeQec(3, 1, 9, []), 3, 1, 4, "4.0.0", ADDR, True, 1)[-1] == "SMOKE PASS"
    lines = b.smoke(FakeQec(3, 1, 9, []), 3, 1, 4, "4.0.0", ADDR, True, fb)
    assert lines[-1] == "SMOKE FAIL BEATS 1 expected overlay.json framer_beats 2"

GRAPH = str(ROOT / "sim" / "graphs" / "d3_r1.edges")
# overlay.json text: the message overlay_framer_beats must raise. main() must print it as
# SMOKE FAIL and exit 2, not end in a traceback.
BAD_OVERLAY = {
    "malformed_json": ("{", "is not valid JSON: "),
    "list_top_level": ("[1]", "top level is [1], expected a JSON object"),
    "list_value": ('{"framer_beats": [2]}', "framer_beats is [2], expected an integer"),
    "object_value": ('{"framer_beats": {"n": 2}}', 'framer_beats is {"n": 2}, expected an integer'),
    "null_value": ('{"framer_beats": null}', "framer_beats is null, expected an integer"),
    "string_value": ('{"framer_beats": "2"}', 'framer_beats is "2", expected an integer'),
    "bool_value": ('{"framer_beats": true}', "framer_beats is true, expected an integer"),
    "float_value": ('{"framer_beats": 2.0}', "framer_beats is 2.0, expected an integer"),
}

@pytest.mark.parametrize("name", list(BAD_OVERLAY))
def test_bad_overlay_json_raises_value_error(tmp_path, name):
    text, msg = BAD_OVERLAY[name]
    (tmp_path / "overlay.json").write_text(text)
    with pytest.raises(ValueError) as e:
        b.overlay_framer_beats(str(tmp_path / "qec_zcu104.bit"))
    assert str(e.value).startswith(str(tmp_path / "overlay.json") + " ") and msg in str(e.value)

@pytest.mark.parametrize("name", list(BAD_OVERLAY))
def test_bad_overlay_json_is_smoke_fail(tmp_path, capsys, name):
    text, msg = BAD_OVERLAY[name]
    (tmp_path / "overlay.json").write_text(text)
    assert b.main(["--bit", str(tmp_path / "qec_zcu104.bit"), "--graph", GRAPH]) == 2
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 1 and out[0].startswith(f"SMOKE FAIL {tmp_path / 'overlay.json'} ") and msg in out[0]

def test_good_overlay_json(tmp_path):
    (tmp_path / "overlay.json").write_text('{"d": 3, "rounds": 1, "framer_beats": 1, "timing_met": true}\n')
    assert b.overlay_framer_beats(str(tmp_path / "qec_zcu104.bit")) == 1
    (tmp_path / "overlay.json").write_text('{"d": 3, "rounds": 1}\n')
    assert b.overlay_framer_beats(str(tmp_path / "qec_zcu104.bit")) is None
