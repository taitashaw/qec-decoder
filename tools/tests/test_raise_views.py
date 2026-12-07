# tools/tests/test_raise_views.py
import os, importlib.util
P = os.path.join(os.path.dirname(__file__), '..', '..', 'boards', 'zcu104', 'raise_views.py')
spec = importlib.util.spec_from_file_location('raise_views', P)
rv = importlib.util.module_from_spec(spec); spec.loader.exec_module(rv)

def test_match_with_children():
    table = [(100, 1, '/tools/Xilinx/2025.2/Vivado/bin/unwrapped/lnx64.o/xsim --gui /x/gate_d3_cc.wdb -tclbatch view_gate.tcl'),
             (101, 100, '/tools/Xilinx/2025.2/Vivado/bin/unwrapped/lnx64.o/xsimk'),
             (200, 1, 'vim /x/gate_d3_cc.wdb')]
    assert rv.match_views(table, rv.VIEWS) == {'gate': {100, 101}}

def test_titles_and_order():
    assert rv.ORDER == ['rtl', 'gate', 'bd']
    assert rv.VIEWS['bd'][1].startswith('qec 1/3  Block design qec_bd')
    assert '0xA000_0000 and 0xA001_0000' in rv.VIEWS['bd'][1]
