# tools/tests/test_build_sh.py
# boards/zcu104/build.sh with a fake Vivado: top check, Vivado argv, exit codes 0, 2 and other.
import os, stat, subprocess
R = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
SH = os.path.join(R, 'boards/zcu104/build.sh')
STUB = os.path.join(R, 'boards/zcu104/stub')

# Same behaviour as tools/tests/fake_vivado.sh: log argv as one line, exit FAKE_VIVADO_RC.
FAKE_SRC = '#!/usr/bin/env bash\necho "$*" >> "$FAKE_VIVADO_LOG"\nexit "${FAKE_VIVADO_RC:-0}"\n'


def fake_vivado(tmp_path):
    fake = tmp_path / 'fake_vivado.sh'
    fake.write_text(FAKE_SRC)
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    return str(fake)


def run(tmp_path, rtl, rc):
    env = dict(os.environ, VIVADO=fake_vivado(tmp_path), FAKE_VIVADO_LOG=str(tmp_path / 'argv.log'),
               FAKE_VIVADO_RC=str(rc))
    return subprocess.run([SH, rtl, str(tmp_path / 'out')], env=env, capture_output=True, text=True)


def test_missing_top(tmp_path):
    p = run(tmp_path, str(tmp_path), 0)
    assert p.returncode == 1
    assert f'build.sh: {tmp_path}/qec_axi.v not found (the block-design top is rtl/qec_axi.v)' in p.stderr
    assert not (tmp_path / 'argv.log').exists()


def test_pass_and_args(tmp_path):
    p = run(tmp_path, STUB, 0)
    assert p.returncode == 0 and 'build.sh: PASS.' in p.stdout
    assert f'build.sh: PASS. Bitstream {tmp_path}/out/qec_zcu104.bit, summary {tmp_path}/out/SUMMARY.txt' in p.stdout
    assert (tmp_path / 'argv.log').read_text().strip() == \
        f'-mode batch -nojournal -nolog -source {R}/boards/zcu104/build_bd.tcl -tclargs {STUB} {tmp_path}/out 4'
    log = (tmp_path / 'out/build.log').read_text()
    assert 'build.sh start ' in log and 'build.sh end ' in log and 'build.sh: PASS.' in log
    for line in ('QEC_D     3', 'QEC_ROUNDS 1', 'QEC_PL0_MHZ 150'):
        assert line in log


def test_timing_not_met_exit_2(tmp_path):
    p = run(tmp_path, STUB, 2)
    assert p.returncode == 2 and 'TIMING NOT MET' in (tmp_path / 'out/build.log').read_text()
    assert f'See {tmp_path}/out/reports/timing_summary.rpt' in p.stdout


def test_flow_failure(tmp_path):
    p = run(tmp_path, STUB, 1)
    assert p.returncode == 1 and 'build.sh: FAILED (rc 1)' in p.stdout
