import csv, json, pathlib, shutil, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import collect as c

PT = {"mode": "cc", "d": 3, "rounds": 1, "p": 0.05, "seed": 101, "shots": 2000,
      "pilot_shots": 0, "pilot_errors": 0, "base": "d3_r1_p0500_s101"}
PT3 = {"mode": "phen", "d": 3, "rounds": 3, "p": 0.02, "seed": 101, "shots": 1500,
       "pilot_shots": 0, "pilot_errors": 0, "base": "d3_r3_p0200_s101"}

def test_header_exact():
    assert c.CSV_HEADER.split(",")[:8] == ["mode", "d", "rounds", "p", "seed", "decoder", "shots", "errors"]
    assert c.CSV_HEADER.endswith("git_rev,source")

def test_collect_pymatching_and_model(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(c, "SHOTS_DIR", str(tmp_path / "shots"))
    rows = c.collect([PT], ["pymatching", "model", "board"], results_dir=str(tmp_path / "res"))
    assert [r["decoder"] for r in rows] == ["pymatching", "model"]
    for r in rows:
        assert int(r["shots"]) == 2000
        assert abs(float(r["ler"]) - int(r["errors"]) / 2000) < 1e-12
        assert float(r["wilson_lo"]) <= float(r["ler"]) <= float(r["wilson_hi"])
        assert r["stim"] == "1.16.0" and r["pymatching"] == "2.4.0"
    assert f"SKIP board d3_r1_p0500_s101: no {tmp_path}/res/board/d3_r1_p0500_s101.hdr.u64" in capsys.readouterr().out

def test_board_mismatch_fails(tmp_path, monkeypatch):
    import numpy as np
    monkeypatch.setattr(c, "SHOTS_DIR", str(tmp_path / "shots"))
    c.collect([PT], ["model"], results_dir=str(tmp_path / "res"))
    h = np.fromfile(tmp_path / "res" / "model" / "d3_r1_p0500_s101.hdr.u64", dtype="<u8")
    h[7] ^= 1                                           # flip one predicted bit
    (tmp_path / "res" / "board").mkdir()
    h.tofile(tmp_path / "res" / "board" / "d3_r1_p0500_s101.hdr.u64")
    rows = c.collect([PT], ["model", "board"], results_dir=str(tmp_path / "res"))
    assert [r for r in rows if r["decoder"] == "board"][0]["paired_mismatch_vs_model"] == "1"

def test_model_chunks_equal_one_run(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "SHOTS_DIR", str(tmp_path / "shots"))
    c.collect([PT], ["model"], results_dir=str(tmp_path / "one"))
    monkeypatch.setattr(c, "CHUNK_ABOVE", 1000)
    monkeypatch.setattr(c, "CHUNK", 512)
    c.collect([PT], ["model"], results_dir=str(tmp_path / "chunked"))
    for ext in (".res.bin", ".hdr.u64", ".pred.01", ".counters.json"):
        a = (tmp_path / "one" / "model" / f"{PT['base']}{ext}").read_bytes()
        b = (tmp_path / "chunked" / "model" / f"{PT['base']}{ext}").read_bytes()
        assert a == b, ext
    assert not list((tmp_path / "chunked" / "model").glob("*.c0*"))

def test_reuse_skips_finished_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "SHOTS_DIR", str(tmp_path / "shots"))
    c.collect([PT], ["model"], results_dir=str(tmp_path / "res"))
    hdr = tmp_path / "res" / "model" / f"{PT['base']}.hdr.u64"
    before = hdr.stat().st_mtime_ns
    c.collect([PT], ["model"], results_dir=str(tmp_path / "res"))
    assert hdr.stat().st_mtime_ns == before

def test_jobs_byte_identical(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "SHOTS_DIR", str(tmp_path / "shots"))
    monkeypatch.setattr(c, "CHUNK_ABOVE", 1000)
    monkeypatch.setattr(c, "CHUNK", 512)
    res = tmp_path / "res"
    out = []
    for jobs in (1, 8):
        if res.exists():
            shutil.rmtree(res)
        rows = c.collect([PT, PT3], ["pymatching", "model", "verilator"], results_dir=str(res), jobs=jobs)
        c.write_csv(rows, str(res / "ler.csv"))
        out.append((res / "ler.csv").read_bytes())
    assert out[0] == out[1]
    rows = list(csv.DictReader(out[0].decode().splitlines()))
    assert [(r["d"] + r["rounds"], r["decoder"]) for r in rows] == \
        [("31", "pymatching"), ("31", "model"), ("31", "verilator"),
         ("33", "pymatching"), ("33", "model"), ("33", "verilator")]
    assert [r["paired_mismatch_vs_model"] for r in rows if r["decoder"] == "verilator"] == ["0", "0"]

def test_cli_paired_lines(tmp_path):
    pts = tmp_path / "points.json"
    pts.write_text(json.dumps([PT, PT3]))
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "collect.py"), "--points", str(pts),
                        "--decoders", "pymatching,model,verilator", "--modes", "cc",
                        "--shots-dir", str(tmp_path / "shots"), "--results-dir", str(tmp_path / "res")],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[-2:] == ["PAIRED model-vs-verilator mismatches=0", "PAIRED model-vs-board mismatches=0"]
    assert lines[0].startswith("ROW cc d=3 p=0.05 pymatching shots=2000 errors=")
    assert (tmp_path / "res" / "ler.csv").read_text().splitlines()[0] == c.CSV_HEADER

def _cli(tmp_path, *args):
    return subprocess.run([sys.executable, str(ROOT / "tools" / "collect.py"), *args,
                           "--shots-dir", str(tmp_path / "shots"), "--results-dir", str(tmp_path / "res")],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL)

def test_cli_rejects_bad_mode_and_empty_selection(tmp_path):
    pts = tmp_path / "points.json"
    pts.write_text(json.dumps([PT, PT3]))
    keep = tmp_path / "res" / "ler.csv"
    keep.parent.mkdir(parents=True)
    keep.write_text("real table\n")
    r = _cli(tmp_path, "--points", str(pts), "--decoders", "pymatching,model,verilator", "--modes", "A,B")
    assert r.returncode != 0 and "--modes: unknown A,B" in r.stderr
    assert "PAIRED" not in r.stdout
    r = _cli(tmp_path, "--points", str(pts), "--decoders", "rtl", "--modes", "cc")
    assert r.returncode != 0 and "--decoders: unknown rtl" in r.stderr
    pts.write_text(json.dumps([PT3]))
    r = _cli(tmp_path, "--points", str(pts), "--decoders", "pymatching,model,verilator", "--modes", "cc")
    assert r.returncode == 2 and "no points" in r.stderr and "PAIRED" not in r.stdout
    assert keep.read_text() == "real table\n"

def test_cli_gate_decoder_without_rows_fails(tmp_path):
    pts = tmp_path / "points.json"
    pts.write_text(json.dumps([PT]))
    keep = tmp_path / "res" / "ler.csv"
    keep.parent.mkdir(parents=True)
    keep.write_text("real table\n")
    r = _cli(tmp_path, "--points", str(pts), "--decoders", "model,board", "--modes", "cc")
    assert r.returncode == 2, r.stdout + r.stderr
    assert "gate decoder board has no result files" in r.stderr and "PAIRED" not in r.stdout
    assert keep.read_text() == "real table\n"
    # The check runs before collect: no shots generated, no model decode started.
    assert not (tmp_path / "shots").exists()
    assert not (tmp_path / "res" / "model").exists()

def test_cli_board_partial_files_skip_and_pass(tmp_path, monkeypatch):
    import numpy as np
    pts = tmp_path / "points.json"
    pts.write_text(json.dumps([PT, PT3]))
    monkeypatch.setattr(c, "SHOTS_DIR", str(tmp_path / "shots"))
    c.collect([PT], ["model"], results_dir=str(tmp_path / "res"))
    (tmp_path / "res" / "board").mkdir()
    shutil.copy(tmp_path / "res" / "model" / f"{PT['base']}.hdr.u64",
                tmp_path / "res" / "board" / f"{PT['base']}.hdr.u64")
    r = _cli(tmp_path, "--points", str(pts), "--decoders", "model,board", "--modes", "cc,phen")
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"SKIP board {PT3['base']}" in r.stdout
    assert r.stdout.splitlines()[-1] == "PAIRED model-vs-board mismatches=0"
    rows = list(csv.DictReader((tmp_path / "res" / "ler.csv").read_text().splitlines()))
    assert [(r["d"] + r["rounds"], r["decoder"]) for r in rows] == \
        [("31", "model"), ("31", "board"), ("33", "model")]
