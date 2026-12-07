import os, sys, subprocess
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import timing_gate
F = os.path.join(os.path.dirname(__file__), 'fixtures')
T = os.path.join(os.path.dirname(__file__), '..', 'timing_gate.py')

def test_pass():
    ok, line = timing_gate.gate(f'{F}/ref_timing_route.rpt')
    assert ok
    assert line == 'TIMING_GATE PASS WNS 0.992 ns TNS 0.000 ns setup failing 0 of 23954 WHS 0.039 ns hold failing 0 of 23954'

def test_fail():
    ok, line = timing_gate.gate(f'{F}/fail_timing_route.rpt')
    assert not ok
    assert line.startswith('TIMING_GATE FAIL WNS -0.250 ns TNS -3.125 ns setup failing 17 of 23954')
    assert line.endswith('constraints not met, WNS < 0, TNS != 0, setup endpoints failing')

def test_cli_exit_codes():
    assert subprocess.run([sys.executable, T, f'{F}/ref_timing_route.rpt']).returncode == 0
    assert subprocess.run([sys.executable, T, f'{F}/fail_timing_route.rpt']).returncode == 1
