import itertools, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
MK = ROOT / "sim" / "exhaustive" / "make_exhaustive.py"
CF = ROOT / "sim" / "exhaustive" / "check_faults.py"
G3 = ROOT / "sim" / "graphs" / "d3_r1.edges"; G5 = ROOT / "sim" / "graphs" / "d5_r1.edges"
def py(*a): return subprocess.run([sys.executable, *map(str, a)], capture_output=True, text=True)

def test_all_d3_r1(tmp_path):
    out = tmp_path / "a.b8"
    assert py(MK, "--graph", G3, "--mode", "all", "--out", out).returncode == 0
    assert out.read_bytes() == bytes(range(16))

def test_faults_d3_r1_w1(tmp_path):
    out, obs = tmp_path / "f.b8", tmp_path / "f.obs.01"
    assert py(MK, "--graph", G3, "--mode", "faults", "--max-weight", 1, "--out", out, "--obs-out", obs).returncode == 0
    assert out.read_bytes() == bytes([0x02, 0x02, 0x08, 0x03, 0x06, 0x0C, 0x01, 0x04, 0x04])
    assert obs.read_text() == "1\n1\n1\n0\n0\n0\n0\n0\n0\n"

def test_faults_d5_r1_w2_count(tmp_path):
    out, obs = tmp_path / "f.b8", tmp_path / "f.obs.01"
    py(MK, "--graph", G5, "--mode", "faults", "--max-weight", 2, "--out", out, "--obs-out", obs)
    assert len(out.read_bytes()) == 325 * 2 and len(obs.read_text().splitlines()) == 325

def test_all_refuses_big_graph(tmp_path):
    g = ROOT / "sim" / "graphs" / "d5_r5.edges"
    r = py(MK, "--graph", g, "--mode", "all", "--out", tmp_path / "x.b8")
    assert r.returncode == 2 and "NZDET" in r.stderr and "> 16" in r.stderr

def test_check_faults(tmp_path):
    (tmp_path / "p.pred.01").write_text("1\n0\n"); (tmp_path / "o.obs.01").write_text("1\n1\n")
    r = py(CF, "--pred", tmp_path / "p.pred.01", "--obs", tmp_path / "o.obs.01")
    assert r.returncode == 1
    assert r.stdout.splitlines()[0] == "FAULTS shots=2 logical_fail=1"
    assert "LOGICAL_FAIL shot 1 pred 0 actual 1" in r.stdout


MW = ROOT / "sim" / "exhaustive" / "minweight_d3.py"
# d3_r1 edges (H3): Z0 -> e6, Z1 -> e0, Z2 -> e7, Z3 -> e2 are boundary edges, so matching every
# lit detector to the boundary alone is a valid correction of weight popcount(i). By hand it is
# above the minimum for syndromes 3, 6, 7, 11, 12, 13, 14, 15 and equal for the other 8.
NAIVE = {0: 6, 1: 0, 2: 7, 3: 2}


def naive_corr(i):
    c = ["0"] * 9
    for k, e in NAIVE.items():
        if (i >> k) & 1:
            c[e] = "1"
    return "".join(c)


def test_minweight_naive_boundary_matching(tmp_path):
    p = tmp_path / "n.corr.01"
    p.write_text("".join(naive_corr(i) + "\n" for i in range(16)))
    r = py(MW, "--graph", G3, "--corr", p)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[0] == "syndromes=16 weight_equal=8 weight_above=8"
    assert lines[1:] == [f"ABOVE shot {i} weight {bin(i).count('1')} min {m}" for i, m in
                         [(3, 1), (6, 1), (7, 2), (11, 2), (12, 1), (13, 2), (14, 2), (15, 2)]]


def test_minweight_rejects_wrong_syndrome(tmp_path):
    rows = [naive_corr(i) for i in range(16)]
    rows[1] = "0" * 9
    p = tmp_path / "w.corr.01"
    p.write_text("".join(x + "\n" for x in rows))
    r = py(MW, "--graph", G3, "--corr", p)
    assert r.returncode == 1 and "shot 1: correction does not produce syndrome 1" in r.stderr


def test_check_faults_pass_and_empty(tmp_path):
    (tmp_path / "p.pred.01").write_text("1\n0\n"); (tmp_path / "o.obs.01").write_text("1\n0\n")
    r = py(CF, "--pred", tmp_path / "p.pred.01", "--obs", tmp_path / "o.obs.01")
    assert r.returncode == 0 and r.stdout == "FAULTS shots=2 logical_fail=0\n"
    (tmp_path / "e.pred.01").write_text(""); (tmp_path / "e.obs.01").write_text("")
    r = py(CF, "--pred", tmp_path / "e.pred.01", "--obs", tmp_path / "e.obs.01")
    assert r.returncode == 1 and r.stdout == "FAULTS shots=0 logical_fail=0\n"
