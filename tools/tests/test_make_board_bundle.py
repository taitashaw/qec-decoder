import json, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
T = ROOT / "tools" / "make_board_bundle.py"

def setup(tmp):
    ov = tmp / "ov"; ov.mkdir()
    for n in ("qec_zcu104.bit", "qec_zcu104.hwh"): (ov / n).write_bytes(b"x")
    (ov / "overlay.json").write_text(json.dumps({"d": 3, "rounds": 1}))
    g = tmp / "d3_r1.edges"; g.write_text("QECGRAPH v1 3 1 4 9\n")
    s = tmp / "d3_r1_p0100_s1.dets.b8"; s.write_bytes(b"\x00")
    return ov, g, s

def run(*a): return subprocess.run([sys.executable, str(T), *map(str, a)], capture_output=True, text=True)

def test_bundle(tmp_path):
    ov, g, s = setup(tmp_path)
    r = run("--overlay", ov, "--graph", g, "--shots", s, "--iso", s, "--out", tmp_path / "b")
    assert r.returncode == 0, r.stderr
    lines = (tmp_path / "b" / "run_board.sh").read_text().splitlines()
    assert lines[5] == ("$PY sw/qec_host.py --bit overlay/qec_zcu104.bit --dets shots/d3_r1_p0100_s1.dets.b8 "
                        "--graph graphs/d3_r1.edges --out out/d3_r1_p0100_s1")
    assert lines[6].endswith("--out out/iso/d3_r1_p0100_s1 --batch 1 --max-shots 1000")
    man = (tmp_path / "b" / "MANIFEST.sha256").read_text()
    for p in ("overlay/qec_zcu104.bit", "graphs/d3_r1.edges", "shots/d3_r1_p0100_s1.dets.b8",
              "sw/qec_host.py", "sw/qec_stream.py", "sw/qec_regs.py", "run_board.sh"):
        assert f"  {p}\n" in man
    assert subprocess.run(["sha256sum", "-c", "--quiet", "MANIFEST.sha256"], cwd=tmp_path / "b").returncode == 0

def test_wrong_shot_tag(tmp_path):
    ov, g, _ = setup(tmp_path)
    bad = tmp_path / "d5_r1_p0100_s1.dets.b8"; bad.write_bytes(b"\x00")
    r = run("--overlay", ov, "--graph", g, "--shots", bad, "--out", tmp_path / "b")
    assert r.returncode == 1 and f"make_board_bundle: {bad} is not d3_r1" in r.stderr

def test_no_corr_for(tmp_path):
    ov, g, s = setup(tmp_path)
    r = run("--overlay", ov, "--graph", g, "--shots", s, "--no-corr-for", s, "--out", tmp_path / "b")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "b" / "run_board.sh").read_text().splitlines()[5].endswith("--out out/d3_r1_p0100_s1 --no-corr")


def test_no_corr_for_unmatched_and_respelled(tmp_path):
    ov, g, s = setup(tmp_path)
    other = tmp_path / "d3_r1_p0200_s1.dets.b8"; other.write_bytes(b"\x00")
    r = run("--overlay", ov, "--graph", g, "--shots", s, "--no-corr-for", other, "--out", tmp_path / "b")
    assert r.returncode == 1 and "is not in --shots or --iso" in r.stderr
    assert not (tmp_path / "b").exists()
    alt = tmp_path / "x" / ".." / s.name
    (tmp_path / "x").mkdir()
    r = run("--overlay", ov, "--graph", g, "--shots", s, "--no-corr-for", alt, "--out", tmp_path / "b")
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "b" / "run_board.sh").read_text().splitlines()[5].endswith("--no-corr")


def test_out_guard(tmp_path):
    ov, g, s = setup(tmp_path)
    for out in (tmp_path, ov, tmp_path / "ov" / "sub"):
        r = run("--overlay", ov, "--graph", g, "--shots", s, "--out", out)
        assert r.returncode == 1 and "overlaps input" in r.stderr
    assert (ov / "overlay.json").is_file() and s.is_file()
    keep = tmp_path / "keep"; keep.mkdir(); (keep / "f").write_text("x")
    r = run("--overlay", ov, "--graph", g, "--shots", s, "--out", keep)
    assert r.returncode == 1 and "MANIFEST.sha256" in r.stderr and (keep / "f").is_file()
