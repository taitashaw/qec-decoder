import os, pathlib, subprocess
ROOT = pathlib.Path(__file__).resolve().parents[2]
RS = ROOT / "sim" / "run_shot.sh"

def test_needs_env(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("QEC_")}
    r = subprocess.run([str(RS), "x.b8", str(tmp_path / "o")], env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "run_shot.sh: set QEC_D and QEC_ROUNDS" in r.stderr

def test_stub_run_writes_outputs(tmp_path):
    f = tmp_path / "z.b8"; f.write_bytes(b"\x00\x00")
    env = dict(os.environ, QEC_D="3", QEC_ROUNDS="1", QEC_STUB="1")
    r = subprocess.run([str(RS), str(f), str(tmp_path / "out" / "z")], env=env,
                       stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "out" / "z.pred.01").read_text() == "0\n0\n"
