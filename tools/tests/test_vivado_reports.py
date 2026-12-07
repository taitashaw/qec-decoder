import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import vivado_reports as vr
F = os.path.join(os.path.dirname(__file__), 'fixtures')

def test_timing_ref_ooc():
    t = vr.parse_timing_summary(f'{F}/ref_timing_route.rpt')
    assert t == dict(met=True, wns=0.992, tns=0.0, tns_failing=0, tns_total=23954,
                     whs=0.039, ths=0.0, ths_failing=0, ths_total=23954)

def test_timing_ref2():
    t = vr.parse_timing_summary(f'{F}/ref2_timing_impl2.rpt')
    assert t['met'] is True and t['wns'] == 0.090 and t['tns_total'] == 25475 and t['whs'] == 0.013

def test_utilization_ref_ooc():
    assert vr.parse_utilization(f'{F}/ref_util_route.rpt') == dict(lut=3164, ff=4936, bram=82.0, uram=0, dsp=78)

def test_fmax():
    assert round(vr.fmax_mhz(6.667, 0.992), 1) == 176.2

def test_summary_ref():
    s = vr.parse_summary(f'{F}/ref_SUMMARY.txt')
    assert s['met'] is True and s['wns'] == 1.739 and s['tns'] == 0.0 and s['whs'] == 0.005
    assert s['setup_failing'] == 0 and s['endpoints'] == 26281
    assert (s['lut'], s['ff'], s['bram'], s['uram'], s['dsp']) == (4680, 5728, 82, 0, 78)
    assert s['clock'] == 'clk_pl_0 period 6.666 ns (150.015 MHz)'
    assert s['sha256'] == 'f59a8cf2afe2617dc7eb596f2be51832e06e00d8d532f18a46fcb6fd237163bc'
