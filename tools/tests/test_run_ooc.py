import os, subprocess
R = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
FAKE = os.path.join(R, 'tools/tests/fake_vivado.sh')
SH = os.path.join(R, 'boards/zcu104/run_ooc.sh')

def run(tmp_path, *args):
    log = tmp_path / 'argv.log'
    env = dict(os.environ, VIVADO=FAKE, OOC_ROOT=str(tmp_path / 'ooc'), FAKE_VIVADO_LOG=str(log))
    p = subprocess.run([SH, *args], env=env, capture_output=True, text=True)
    lines = log.read_text().splitlines() if log.exists() else []
    return p, lines

def test_cc_two_distances(tmp_path):
    p, lines = run(tmp_path, 'cc', '3 5')
    o = tmp_path / 'ooc'
    assert p.returncode == 0
    assert lines == [
        f'-mode batch -nojournal -log {o}/d3_r1/vivado.log -source {R}/boards/zcu104/run_ooc.tcl -tclargs 3 1 6.667 {o}/d3_r1',
        f'-mode batch -nojournal -log {o}/d5_r1/vivado.log -source {R}/boards/zcu104/run_ooc.tcl -tclargs 5 1 6.667 {o}/d5_r1']
    assert 'OOC d3_r1 rc=0' in p.stdout and 'OOC d5_r1 rc=0' in p.stdout

def test_phen_rounds_equal_d(tmp_path):
    p, lines = run(tmp_path, 'phen', '5')
    assert lines[0].endswith(f'-tclargs 5 5 6.667 {tmp_path}/ooc/d5_r5')

def test_even_distance_rejected(tmp_path):
    p, lines = run(tmp_path, 'cc', '3 4')
    assert p.returncode == 1 and lines == []
    assert 'run_ooc.sh: D=4 is not an odd number >= 3' in p.stderr

def test_failed_run_gives_exit_1(tmp_path):
    os.environ['FAKE_VIVADO_RC'] = '1'
    try:
        p, _ = run(tmp_path, 'cc', '3')
    finally:
        del os.environ['FAKE_VIVADO_RC']
    assert p.returncode == 1 and 'OOC d3_r1 rc=1' in p.stdout


def test_rerun_moves_old_dir_and_records_rc(tmp_path):
    old = tmp_path / 'ooc' / 'd3_r1'; old.mkdir(parents=True)
    (old / 'timing_route.rpt').write_text('old met report')
    os.environ['FAKE_VIVADO_RC'] = '1'
    try:
        p, _ = run(tmp_path, 'cc', '3')
    finally:
        del os.environ['FAKE_VIVADO_RC']
    o = tmp_path / 'ooc'
    prev = [x for x in os.listdir(o) if x.startswith('d3_r1.prev-')]
    assert len(prev) == 1 and (o / prev[0] / 'timing_route.rpt').read_text() == 'old met report'
    assert not (o / 'd3_r1' / 'timing_route.rpt').exists()
    assert (o / 'd3_r1' / 'summary.txt').read_text() == 'rc 1\n'
    assert 'earlier run moved to' in p.stdout

def test_vivado_runs_in_out_dir(tmp_path):
    fake = tmp_path / 'pwd_vivado.sh'
    fake.write_text('#!/bin/bash\npwd >> "$FAKE_VIVADO_LOG"\n')
    fake.chmod(0o755)
    env = dict(os.environ, VIVADO=str(fake), OOC_ROOT=str(tmp_path / 'ooc'),
               FAKE_VIVADO_LOG=str(tmp_path / 'pwd.log'))
    p = subprocess.run([SH, 'cc', '3'], env=env, capture_output=True, text=True, cwd=str(tmp_path))
    assert p.returncode == 0
    assert (tmp_path / 'pwd.log').read_text().strip() == str(tmp_path / 'ooc' / 'd3_r1')
    assert (tmp_path / 'ooc' / 'd3_r1' / 'summary.txt').read_text() == 'rc 0\n'
