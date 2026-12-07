import hashlib, json, pathlib, subprocess
ROOT = pathlib.Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"
BIN = SIM / "obj_dir_stub_d3_r1" / "Vqec_top"
G3 = SIM / "graphs" / "d3_r1.edges"

def setup_module(_):
    subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=8G",
                    "-p", "MemorySwapMax=0", "make", "-s", "-C", str(SIM), "D=3", "ROUNDS=1", "STUB=1"],
                   stdin=subprocess.DEVNULL, check=True)

def run(tmp, data, *extra):
    f = tmp / "s.b8"; f.write_bytes(data)
    return subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=4G",
                           "-p", "MemorySwapMax=0", str(BIN), "--dets", str(f), "--graph", str(G3),
                           "--out", str(tmp / "o"), *extra],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)

CAP = ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=4G", "-p", "MemorySwapMax=0"]

def test_usage():
    r = subprocess.run(CAP + [str(BIN)], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert r.returncode == 1 and r.stderr.startswith("usage: Vqec_top --dets")

def test_zero_shots_on_stub(tmp_path):
    r = run(tmp_path, b"\x00\x00\x00")
    assert r.returncode == 0, r.stderr
    assert "ID 0x51535442" in r.stdout
    assert (tmp_path / "o.pred.01").read_text() == "0\n0\n0\n"
    assert (tmp_path / "o.corr.01").read_text() == "000000000\n" * 3
    res = (tmp_path / "o.res.bin").read_bytes()
    assert res == b"\x00" * (3 * 2 * 8)          # stub: RES_BEATS = 2 all-zero beats per shot
    j = json.loads((tmp_path / "o.json").read_text())
    assert j["shots"] == 3 and j["num_det"] == 4 and j["num_edges"] == 9
    assert j["d"] == 3 and j["rounds"] == 1 and j["invariant_fail"] == 0
    assert j["id"] == "0x51535442" and j["source"] == "verilator"
    assert j["cycles"] == [0, 0, 0] and j["cycles_max"] == 0     # header CYCLES, stub sends 0
    assert len(j["tb_cycles"]) == 3 and min(j["tb_cycles"]) > 0
    assert j["len_err"] == 0 and j["overflow"] == 0
    assert j["res_sha256"] == hashlib.sha256(res).hexdigest()
    assert j["dets_sha256"] == hashlib.sha256(b"\x00\x00\x00").hexdigest()
    assert j["time_pst"].endswith(" PST")
    assert "NZDET, BEATS, SHOTS_IN, SHOTS_DONE and HIST not compared" in r.stdout
    assert "COUNTER" not in r.stderr and "LEN_ERR shot" not in r.stderr

def test_invariant_fires_on_stub(tmp_path):
    r = run(tmp_path, b"\x01")          # Z0 fired, stub returns an empty correction
    assert r.returncode == 3
    assert "tb_qec: INVARIANT shot 0: syndrome mismatch: dets 1000 corr 0000" in r.stderr
    assert json.loads((tmp_path / "o.json").read_text())["invariant_fail"] == 1

def test_axi_stagger_same_outputs(tmp_path):
    r = run(tmp_path, b"\x00" * 5, "--axi-stagger")
    assert r.returncode == 0 and (tmp_path / "o.pred.01").read_text() == "0\n" * 5

def test_max_shots(tmp_path):
    r = run(tmp_path, b"\x00" * 3, "--max-shots", "2")
    assert r.returncode == 0 and json.loads((tmp_path / "o.json").read_text())["shots"] == 2

def test_bad_b8_size(tmp_path):
    f = tmp_path / "bad.b8"; f.write_bytes(b"\x00" * 3)
    g5 = SIM / "graphs" / "d5_r1.edges"   # NZDET 12, 2 bytes per shot
    r = subprocess.run(CAP + [str(BIN), "--dets", str(f), "--graph", str(g5), "--out", str(tmp_path / "o")],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert r.returncode == 2 and "bad .dets.b8 size 3 for NBYTES 2" in r.stderr

def test_graph_build_mismatch(tmp_path):
    f = tmp_path / "s.b8"; f.write_bytes(b"\x00" * 4)
    g5 = SIM / "graphs" / "d5_r1.edges"   # valid size for d5, but the build is d3
    r = subprocess.run(CAP + [str(BIN), "--dets", str(f), "--graph", str(g5), "--out", str(tmp_path / "o")],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert r.returncode == 2 and "graph d5_r1 does not match build d3_r1" in r.stderr

# +tb_hdr_xor= flips header bits after receipt, so these tests prove the checks fire on the stub.
def test_len_err_on_zero_shot_fails(tmp_path):
    r = run(tmp_path, b"\x00", "+tb_hdr_xor=2")
    assert r.returncode == 3, r.stderr
    assert "tb_qec: LEN_ERR shot 0: header 0x0000000000000002" in r.stderr
    assert "tb_qec: COUNTER LEN_ERRS 0 expected 1" in r.stderr
    assert "INVARIANT" not in r.stderr
    j = json.loads((tmp_path / "o.json").read_text())
    assert j["len_err"] == 1 and j["invariant_fail"] == 0

def test_overflow_on_zero_shot_fails(tmp_path):
    r = run(tmp_path, b"\x00\x00", "+tb_hdr_xor=4")
    assert r.returncode == 3, r.stderr
    assert "tb_qec: OVERFLOW shot 1: header 0x0000000000000004" in r.stderr
    assert "tb_qec: COUNTER OVERFLOWS 0 expected 2" in r.stderr
    assert json.loads((tmp_path / "o.json").read_text())["overflow"] == 2

def test_counter_mismatch_fails(tmp_path):
    # NUM_EVENTS = 1 and CYCLES = 5 in every header; the stub counters stay 0.
    r = run(tmp_path, b"\x00" * 3, "+tb_hdr_xor=0x0000000500000100")
    assert r.returncode == 3, r.stderr
    for line in ["EVENTS_TOTAL 0 expected 3", "CYCLES_LAST 0 expected 5",
                 "CYCLES_MAX 0 expected 5", "CYCLES_SUM 0 expected 15"]:
        assert "tb_qec: COUNTER " + line in r.stderr
    assert "INVARIANT" not in r.stderr and "LEN_ERR" not in r.stderr

def test_observable_mismatch_and_pred_ones(tmp_path):
    r = run(tmp_path, b"\x00", "+tb_hdr_xor=1")
    assert r.returncode == 3
    assert "tb_qec: INVARIANT shot 0: observable mismatch: pred 1 corr 0" in r.stderr
    assert "tb_qec: COUNTER PRED_ONES 0 expected 1" in r.stderr

def test_bad_hdr_xor_is_usage(tmp_path):
    r = run(tmp_path, b"\x00", "+tb_hdr_xor=zz")
    assert r.returncode == 1 and r.stderr.startswith("usage: Vqec_top --dets")
