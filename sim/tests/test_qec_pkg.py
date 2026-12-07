import pathlib, pytest, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_rtl_units import build_and_run, SIM

def rtl_edges(out):
    return [tuple(int(x) for x in l.split()[2:5]) for l in out.splitlines() if l.startswith("E ")]

@pytest.mark.parametrize("d,r", [(3, 1), (5, 1), (3, 3), (5, 5), (7, 1)])
def test_rtl_graph_equals_graph_file(d, r):
    p = build_and_run("qec_pkg", d, r)
    assert p.returncode == 0, p.stdout + p.stderr
    lines = (SIM / "graphs" / f"d{d}_r{r}.edges").read_text().split("\n")
    hdr = lines[0].split()
    assert hdr[0:2] == ["QECGRAPH", "v1"] and int(hdr[2]) == d and int(hdr[3]) == r
    want = [tuple(int(x) for x in l.split()) for l in lines[1:] if l.strip()]
    got = rtl_edges(p.stdout)
    assert len(got) == int(hdr[5]) == len(want)
    assert got == want
