# tools/tests/test_compare_gate.py
import os, sys, subprocess, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import compare_gate as cg
T = os.path.join(os.path.dirname(__file__), '..', 'compare_gate.py')

def put(d, name, pred, cyc, corr=None):
    d.mkdir(exist_ok=True)
    n = len(pred.split())
    (d / f'{name}.pred.01').write_text(pred)
    (d / f'{name}.corr.01').write_text(corr if corr is not None else '0000\n' * n)
    (d / f'{name}.json').write_text(json.dumps({'shots': n, 'cycles': [int(x) for x in cyc.split()]}))

def test_equal(tmp_path):
    put(tmp_path / 'g', 's', '0\n1\n0\n', '41\n57\n41\n')
    put(tmp_path / 'r', 's', '0\n1\n0\n', '41\n57\n41\n')
    assert cg.compare(str(tmp_path / 'g'), str(tmp_path / 'r'), 's') == []
    p = subprocess.run([sys.executable, T, str(tmp_path / 'g'), str(tmp_path / 'r'), 's'], capture_output=True, text=True)
    assert p.returncode == 0
    assert p.stdout.splitlines() == ['PASS s: 3 shots, predictions, corrections and cycles equal', 'ALL_MATCH']

def test_corr_differs(tmp_path):
    put(tmp_path / 'g', 's', '0\n0\n', '41\n41\n', corr='0000\n0110\n')
    put(tmp_path / 'r', 's', '0\n0\n', '41\n41\n', corr='0000\n0100\n')
    assert cg.compare(str(tmp_path / 'g'), str(tmp_path / 'r'), 's') == ['shot 1 corr differs']

def test_cycle_and_pred_differ(tmp_path):
    put(tmp_path / 'g', 's', '0\n1\n0\n', '41\n57\n41\n')
    put(tmp_path / 'r', 's', '0\n0\n0\n', '41\n58\n41\n')
    assert cg.compare(str(tmp_path / 'g'), str(tmp_path / 'r'), 's') == ['shot 1 pred 1 vs 0', 'shot 1 cycles 57 vs 58']
    p = subprocess.run([sys.executable, T, str(tmp_path / 'g'), str(tmp_path / 'r'), 's'], capture_output=True, text=True)
    assert p.returncode == 1 and p.stdout.splitlines()[-1] == 'MISMATCH'

def test_missing_gate(tmp_path):
    put(tmp_path / 'r', 's', '0\n', '41\n')
    (tmp_path / 'g').mkdir()
    assert cg.compare(str(tmp_path / 'g'), str(tmp_path / 'r'), 's') == ['no gate-level output']

def test_count_differs(tmp_path):
    put(tmp_path / 'g', 's', '0\n', '41\n')
    put(tmp_path / 'r', 's', '0\n1\n', '41\n57\n')
    assert cg.compare(str(tmp_path / 'g'), str(tmp_path / 'r'), 's') == ['shot count 1 vs 2']

def test_missing_rtl(tmp_path):
    put(tmp_path / 'g', 's', '0\n', '41\n')
    (tmp_path / 'r').mkdir()
    assert cg.compare(str(tmp_path / 'g'), str(tmp_path / 'r'), 's') == ['no RTL output']

def test_truncates_after_ten(tmp_path):
    n = 12
    put(tmp_path / 'g', 's', '1\n' * n, '5\n' * n)
    put(tmp_path / 'r', 's', '0\n' * n, '5\n' * n)
    msgs = cg.compare(str(tmp_path / 'g'), str(tmp_path / 'r'), 's')
    assert len(msgs) == 11
    assert msgs[0] == 'shot 0 pred 1 vs 0' and msgs[9] == 'shot 9 pred 1 vs 0'
    assert msgs[10] == '... 2 more'
