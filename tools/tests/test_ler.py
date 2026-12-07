import math, pathlib, sys
import numpy as np, pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import ler

@pytest.mark.parametrize("k,n,lo,hi", [
    (100, 10_000, 8.229307e-3, 1.214703e-2),
    (400, 100_000, 3.627382e-3, 4.410725e-3),
    (10, 1_000_000, 5.431936e-6, 1.840957e-5),
    (0, 100_000, 0.0, 3.841452e-5),
])
def test_wilson_values(k, n, lo, hi):
    a, b = ler.wilson(k, n)
    assert a == pytest.approx(lo, rel=1e-6, abs=1e-12) and b == pytest.approx(hi, rel=1e-6)

def test_per_round():
    assert ler.per_round(0.1, 2) == pytest.approx(0.0527864045, rel=1e-9)
    assert ler.per_round(0.02, 1) == 0.02

def test_logical_errors_rule():
    pred = np.array([0, 1, 0, 0]); obs = np.array([0, 1, 1, 0])
    le = np.array([0, 0, 0, 1]); ov = np.array([0, 0, 0, 0])
    assert ler.logical_errors(pred, obs, le, ov).tolist() == [False, False, True, True]

def test_header_fields():
    h = np.array([0x0000_0123_0100_0201, 0x0000_0000_FF00_0002], dtype=np.uint64)
    f = ler.header_fields(h)
    assert f["pred_obs0"].tolist() == [1, 0] and f["len_err"].tolist() == [0, 1]
    assert f["overflow"].tolist() == [0, 0] and f["num_events"].tolist() == [2, 0]
    assert f["seq"].tolist() == [1, 255] and f["cycles"].tolist() == [291, 0]

def test_lambda_fit_exact():
    assert ler.lambda_fit([3, 5, 7], [1e-2, 5e-3, 2.5e-3]) == pytest.approx(2.0, rel=1e-12)

def test_lambda_pair():
    lam, lo, hi = ler.lambda_pair(100, 10_000, 100, 10_000)
    assert lam == 1.0
    assert lo == pytest.approx(0.7579136, rel=1e-6) and hi == pytest.approx(1.3194116, rel=1e-6)

@pytest.mark.parametrize("p,rounds", [(0.5, 11), (0.51, 11), (1.0, 11), (0.5, 3), (0.51, 1)])
def test_per_round_nan_at_or_above_half(p, rounds):
    r = ler.per_round(p, rounds)
    assert isinstance(r, float) and math.isnan(r)

def test_per_round_below_half_is_real():
    r = ler.per_round(0.49, 11)
    assert isinstance(r, float) and 0.0 < r < 0.5

@pytest.mark.parametrize("rounds", [0, -1])
def test_per_round_rounds_below_one_raises(rounds):
    with pytest.raises(ValueError):
        ler.per_round(0.1, rounds)

@pytest.mark.parametrize("k,n", [(-1, 100), (101, 100), (0, 0), (0, -5)])
def test_wilson_bad_args_raise(k, n):
    with pytest.raises(ValueError):
        ler.wilson(k, n)
