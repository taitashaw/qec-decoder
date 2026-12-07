import os

import pytest

from tools import check_env as ce
from tools.check_env import check_env

GOOD = {"stim": "1.16.0", "sinter": "1.16.0", "pymatching": "2.4.0",
        "python": "3.12.3", "verilator": "5.020", "vivado": "2025.2"}


def test_pins_match():
    v = check_env()
    assert v["stim"] == "1.16.0"
    assert v["sinter"] == "1.16.0"
    assert v["pymatching"] == "2.4.0"
    assert v["python"].startswith("3.12")
    assert v["verilator"].startswith("5.020")


def test_vivado_present():
    v = check_env()["vivado"]
    if v == "missing":
        pytest.skip("Vivado not installed (optional: bitstreams and XSim only)")
    assert v == "2025.2"


def test_vivado_missing_is_optional(monkeypatch, capsys):
    monkeypatch.setattr(ce, "check_env", lambda: dict(GOOD, vivado="missing"))
    assert ce.main() == 0
    out = capsys.readouterr().out
    assert "vivado      missing    optional (bitstreams and XSim only)" in out
    assert "MISMATCH" not in out


def test_vivado_wrong_version_is_mismatch(monkeypatch, capsys):
    monkeypatch.setattr(ce, "check_env", lambda: dict(GOOD, vivado="2024.1"))
    assert ce.main() == 1
    assert "vivado      2024.1     MISMATCH, pin 2025.2" in capsys.readouterr().out


def test_all_match_exit_0(monkeypatch):
    monkeypatch.setattr(ce, "check_env", lambda: dict(GOOD))
    assert ce.main() == 0


def test_vivado_env_var_path(monkeypatch, tmp_path):
    exe = tmp_path / "Xilinx" / "2024.1" / "Vivado" / "bin" / "vivado"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setenv("VIVADO", str(exe))
    assert ce._vivado_version() == "2024.1"
    monkeypatch.setenv("VIVADO", str(tmp_path / "none" / "vivado"))
    assert ce._vivado_version() == "missing"


def test_vivado_default_root(monkeypatch, tmp_path):
    monkeypatch.delenv("VIVADO", raising=False)
    monkeypatch.setattr(ce, "VIVADO_ROOT", str(tmp_path))
    assert ce._vivado_version() == "missing"
    exe = tmp_path / "2025.2" / "Vivado" / "bin" / "vivado"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert ce._vivado_version() == "2025.2"
    assert os.environ.get("VIVADO") is None
