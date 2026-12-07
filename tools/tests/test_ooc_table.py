# tools/tests/test_ooc_table.py
import os, sys, shutil
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import ooc_table
F = os.path.join(os.path.dirname(__file__), 'fixtures')

def test_one_row(tmp_path):
    d = tmp_path / 'd3_r1'; d.mkdir()
    shutil.copy(f'{F}/ref_timing_route.rpt', d / 'timing_route.rpt')
    shutil.copy(f'{F}/ref_util_route.rpt', d / 'util_route.rpt')
    (d / 'summary.txt').write_text('D 3\nROUNDS 1\nCLK_NS 6.667\nWNS 0.992\nWHS 0.039\nrc 0\n')
    assert ooc_table.rows(str(tmp_path)) == [[
        '3', '1', '150.0', '0.992', '0.000', '0 of 23954', '0.039', 'yes', '176.2',
        '3164', '4936', '82', '0', '78']]

def test_sort_and_missing(tmp_path):
    for name, d, r in (('d5_r5', 5, 5), ('d3_r3', 3, 3)):
        p = tmp_path / name; p.mkdir()
        (p / 'summary.txt').write_text(f'D {d}\nROUNDS {r}\nCLK_NS 6.667\n')
    out = ooc_table.rows(str(tmp_path))
    assert [x[0] for x in out] == ['3', '5']
    assert out[0][7] == 'run missing'


def _full(tmp_path, rc_line):
    d = tmp_path / 'd3_r1'; d.mkdir()
    shutil.copy(f'{F}/ref_timing_route.rpt', d / 'timing_route.rpt')
    shutil.copy(f'{F}/ref_util_route.rpt', d / 'util_route.rpt')
    (d / 'summary.txt').write_text('D 3\nROUNDS 1\nCLK_NS 6.667\nWNS 0.992\nWHS 0.039\n' + rc_line)
    return d

def test_rc_1_is_run_failed(tmp_path):
    """A rerun that failed after synthesis keeps the old met reports: the rc line wins."""
    _full(tmp_path, 'rc 1\n')
    assert ooc_table.rows(str(tmp_path))[0][7] == 'run failed'

def test_no_rc_line_is_run_failed(tmp_path):
    _full(tmp_path, '')
    assert ooc_table.rows(str(tmp_path))[0][7] == 'run failed'

def test_last_rc_line_counts(tmp_path):
    _full(tmp_path, 'rc 1\nrc 0\n')
    assert ooc_table.rows(str(tmp_path))[0][7] == 'yes'

def test_failed_run_without_reports(tmp_path):
    d = tmp_path / 'd5_r5'; d.mkdir()
    (d / 'summary.txt').write_text('rc 137\n')
    assert ooc_table.rows(str(tmp_path))[0][7] == 'run failed'

def test_prev_dirs_ignored(tmp_path):
    _full(tmp_path, 'rc 0\n')
    (tmp_path / 'd3_r1.prev-20261123-140000').mkdir()
    assert len(ooc_table.rows(str(tmp_path))) == 1

def test_timing_gate_reads_rc(tmp_path):
    import timing_gate
    d = _full(tmp_path, 'rc 1\n')
    ok, line = timing_gate.gate(str(d / 'timing_route.rpt'))
    assert not ok and line.startswith('TIMING_GATE FAIL') and line.endswith('run failed')
    (d / 'summary.txt').write_text('D 3\nrc 0\n')
    ok, line = timing_gate.gate(str(d / 'timing_route.rpt'))
    assert ok and line.startswith('TIMING_GATE PASS')
