import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import gen_shots as g


def _frozen(name):
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        key, _, ver = line.strip().partition("==")
        if key.lower() == name:
            return ver
    raise AssertionError(f"{name} not in requirements.txt")


def test_installed_versions_equal_pins():
    assert g.installed_versions() == g.PINS


def test_pins_are_the_planned_ones():
    assert g.PINS == {"stim": "1.16.0", "sinter": "1.16.0", "pymatching": "2.4.0",
                      "numpy": _frozen("numpy"), "matplotlib": _frozen("matplotlib")}
