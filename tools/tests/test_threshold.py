import csv, json, pathlib, sys
import pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import threshold as th

def row(d, p, dec, k, n):
    return {"mode": "cc", "d": str(d), "rounds": "1", "p": str(p), "seed": "101", "decoder": dec,
            "shots": str(n), "errors": str(k), "len_errs": "0", "overflows": "0",
            "ler": str(k / n), "stim": "1.16.0", "pymatching": "2.4.0", "sinter": "1.16.0",
            "source": "x"}

def rows():
    out = []
    for dec, scale in (("model", 1.2), ("pymatching", 1.0)):
        for d, ks in ((3, (1000, 3000)), (5, (400, 3300)), (7, (160, 3600))):
            for p, k in zip((0.02, 0.12), ks):
                out.append(row(d, p, dec, int(k * scale), 100_000))
    return out

def test_series_sorted_and_counts():
    s = th.series(rows(), "cc", "model")
    assert sorted(s) == [3, 5, 7]
    assert [t[0] for t in s[3]] == [0.02, 0.12] and s[3][0][1:3] == (1200, 100_000)

def test_plot_writes_png_and_sidecar(tmp_path):
    out = tmp_path / "a.png"
    j = th.plot(rows(), "cc", "model", str(out), lambda_p=0.02)
    assert out.stat().st_size > 10_000
    side = json.loads((tmp_path / "a.png.json").read_text())
    assert side["hw"] == "model" and sorted(side["series_hw"]) == ["3", "5", "7"]
    assert side["lambda"]["pair_d3_d5"][0] == pytest.approx(1200 / 480, rel=1e-9)

def test_docs_guard(tmp_path):
    with pytest.raises(ValueError, match="docs/ plots need hw=board"):
        th.plot(rows(), "cc", "model", str(ROOT / "docs" / "threshold.png"), lambda_p=0.02)

def test_report_verdict(monkeypatch):
    monkeypatch.setattr(th, "HEADLINE", {"cc": {"below": [0.02], "above": [0.12]}})
    lines = th.report(rows(), "cc", "model")
    assert lines[0].startswith("BELOW p=0.02 model") and "strictly_falling=yes" in lines[0]
    assert "separated_3_5_7=yes" in lines[0]
    assert any(l == "ABOVE p=0.12 model rising=yes" for l in lines)
    assert lines[-1] == "VERDICT below-threshold SHOWN"

def test_crossing_none_when_order_never_flips():
    r = [x for x in rows() if x["p"] == "0.02"]
    assert th.crossing(r, "cc", "model")[0] == "CROSS d3-d5 none"

def test_footer_names_source_directories_not_every_row():
    r = rows()
    for x in r:
        x["source"] = f"build/results/{x['decoder']}/d{x['d']}_r1_p{round(float(x['p']) * 1e4):04d}_s101"
    assert th.source_label(r, "cc", "model") == "build/results/model/"
