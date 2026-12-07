# tools/tests/test_est_table.py
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import pytest
import est_table as et

def test_est_phen_11():
    assert et.est('phen', 11) == dict(v=720, nedge=2112, lut=111075, ff=33050,
                                      bram=0, dsp=0, cyc_bound=25944, fmax_helios_mhz=157.5)

def test_est_cc_3_and_phen_13_15():
    e = et.est('cc', 3)
    assert (e['v'], e['nedge'], e['lut'], e['ff'], e['cyc_bound']) == (4, 9, 1836, 1089, 56)
    assert et.est('phen', 13)['lut'] == 184600
    assert et.est('phen', 15)['lut'] == 308635
    assert et.est('phen', 7)['fmax_helios_mhz'] == 197.5

def test_est_rejects_bad_args():
    for args in [('phen', 4), ('phen', 1), ('circuit', 5)]:
        with pytest.raises(ValueError):
            et.est(*args)

def test_d13_gate_edge():
    assert et.d13_go(97043) is True
    assert et.d13_go(97044) is False

def test_compare_lines():
    rows = [
        ['11', '11', '150.0', '0.120', '0.000', '0 of 90000', '0.020', 'yes', '152.8',
         '120000', '30000', '0', '0', '0'],
        ['9', '9', '150.0', '0.500', '0.000', '0 of 50000', '0.020', 'yes', '161.3',
         '20000', '17752', '0', '0', '2'],
        ['5', '1', 'n/a', 'n/a', 'n/a', 'n/a', 'n/a', 'run missing', 'n/a',
         'n/a', 'n/a', 'n/a', 'n/a', 'n/a'],
    ]
    out = et.compare(rows)
    assert out[0] == ('| D | rounds | LUT est | LUT meas | LUT ratio | FF est | FF meas | FF ratio '
                      '| fmax Helios (MHz) | fmax meas (MHz) | DSP | flag |')
    assert out[1] == '|' + '---|' * 12
    assert out[2] == '| 11 | 11 | 111075 | 120000 | 1.08 | 33050 | 30000 | 0.91 | 157.5 | 152.8 | 0 | ok |'
    assert out[3] == ('| 9 | 9 | 60971 | 20000 | 0.33 | 17752 | 17752 | 1.00 | 175.0 | 161.3 | 2 '
                      '| ESTIMATE_MISS, DSP_NONZERO |')
    assert out[4] == '| 5 | 1 | 2822 | n/a | n/a | 1422 | n/a | n/a | 220.0 | n/a | n/a | ok |'
