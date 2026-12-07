import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import plan_points as pp  # noqa: E402


def test_rule_values():
    assert pp.shots_for(173, 100_000, 2_000_000) == 300_000      # P = 1.73e-3
    assert pp.shots_for(5, 100_000, 2_000_000) == 2_000_000      # P = 5e-5, cap binds
    assert pp.shots_for(20_000, 100_000, 2_000_000) == 100_000   # floor
    assert pp.shots_for(0, 100_000, 10_000_000) == 10_000_000


def test_point_sets():
    assert pp.DS == [3, 5, 7, 9, 11]
    assert len(pp.PS["cc"]) == 8 and len(pp.PS["phen"]) == 7
    assert pp.SEED_MAIN == 101 and pp.SEED_PILOT == 102
    assert pp.CAP == {"cc": 2_000_000, "phen": 10_000_000}
    assert pp.HEADLINE["phen"] == {"below": [0.010], "above": [0.040]}


def test_make_points_small(tmp_path, monkeypatch):
    monkeypatch.setattr(pp, "DS", [3])
    monkeypatch.setattr(pp, "PS", {"cc": [0.05]})
    monkeypatch.setattr(pp, "PILOT_SHOTS", 20_000)
    pts = pp.make_points(["cc"], outdir=str(tmp_path))
    assert len(pts) == 1 and pts[0]["base"] == "d3_r1_p0500_s101"
    assert pts[0]["shots"] == 100_000 and pts[0]["pilot_shots"] == 20_000
    assert pts[0]["mode"] == "cc" and pts[0]["rounds"] == 1 and pts[0]["seed"] == 101
    assert pts[0]["pilot_errors"] > 0
    assert json.loads((tmp_path / "points.json").read_text()) == pts
    assert not list(tmp_path.glob("**/*.dets.b8"))
