"""Report the version of every pinned tool and exit 1 if any pin differs.

Vivado is optional: it is needed only for bitstreams and XSim. The Vivado path comes from
the VIVADO environment variable when it is set (as in boards/zcu104/build.sh), else from
VIVADO_ROOT/<pin>/Vivado/bin/vivado. A missing Vivado is reported but does not change the
exit code; a Vivado of another version is a mismatch.
"""
import os
import platform
import re
import subprocess
import sys

PINS = {
    "stim": "1.16.0",
    "sinter": "1.16.0",
    "pymatching": "2.4.0",
    "python": "3.12",
    "verilator": "5.020",
    "vivado": "2025.2",
}
VIVADO_ROOT = "/tools/Xilinx"
OPTIONAL = {"vivado": "bitstreams and XSim only"}


def _verilator_version() -> str:
    try:
        out = subprocess.run(["verilator", "--version"], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return "missing"
    words = out.split()
    return words[1] if len(words) > 1 else "missing"


def _vivado_version() -> str:
    """Vivado version from its install path (.../<version>/Vivado/bin/vivado), else from
    'vivado -version'; 'missing' when no Vivado executable is found."""
    exe = os.environ.get("VIVADO") or os.path.join(VIVADO_ROOT, PINS["vivado"], "Vivado",
                                                   "bin", "vivado")
    if not os.path.isfile(exe):
        return "missing"
    for part in reversed(os.path.normpath(exe).split(os.sep)):
        if re.fullmatch(r"\d{4}\.\d+", part):
            return part
    try:
        out = subprocess.run([exe, "-version"], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, timeout=120).stdout
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    m = re.search(r"Vivado v(\d{4}\.\d+)", out)
    return m.group(1) if m else "unknown"


def check_env() -> dict[str, str]:
    import pymatching
    import sinter
    import stim
    return {
        "stim": stim.__version__,
        "sinter": sinter.__version__,
        "pymatching": pymatching.__version__,
        "python": platform.python_version(),
        "verilator": _verilator_version(),
        "vivado": _vivado_version(),
    }


def main() -> int:
    versions = check_env()
    bad = 0
    for tool, pin in PINS.items():
        got = versions[tool]
        if got == "missing" and tool in OPTIONAL:
            print(f"{tool:<11} {got:<10} optional ({OPTIONAL[tool]}), pin {pin}")
            continue
        ok = got.startswith(pin) if tool in ("python", "verilator") else got == pin
        bad += not ok
        print(f"{tool:<11} {got:<10} {'ok' if ok else 'MISMATCH, pin ' + pin}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
