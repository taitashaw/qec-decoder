"""Logical error counting, Wilson intervals, per-round rate and Lambda."""
import math

import numpy as np


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for k errors in n shots. Lower bound clipped at 0.0."""
    if n <= 0:
        raise ValueError("wilson: n must be positive")
    if not 0 <= k <= n:
        raise ValueError(f"wilson: k = {k} outside 0..n = {n}")
    ph = k / n
    denom = 1.0 + z * z / n
    center = (ph + z * z / (2 * n)) / denom
    half = z / denom * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))
    return max(0.0, center - half), center + half


def per_round(p_shot: float, rounds: int) -> float:
    """Per-round error rate from the whole-shot rate: (1 - (1 - 2p)^(1/rounds)) / 2.

    The formula has no real value for p_shot >= 0.5, so that case returns nan.
    """
    if rounds < 1:
        raise ValueError(f"per_round: rounds = {rounds} must be at least 1")
    if p_shot >= 0.5:
        return float("nan")
    if rounds == 1:
        return p_shot
    return (1.0 - (1.0 - 2.0 * p_shot) ** (1.0 / rounds)) / 2.0


def logical_errors(pred, obs, len_err=None, overflow=None) -> np.ndarray:
    """Bool per shot: pred != obs, or len_err == 1, or overflow == 1 (SPEC 0.6)."""
    bad = np.asarray(pred) != np.asarray(obs)
    if len_err is not None:
        bad = bad | (np.asarray(len_err) == 1)
    if overflow is not None:
        bad = bad | (np.asarray(overflow) == 1)
    return bad


def header_fields(h: np.ndarray) -> dict[str, np.ndarray]:
    """Split header beats (SPEC 5.4) into fields."""
    h = np.asarray(h, dtype=np.uint64)
    return {
        "pred_obs0": (h & np.uint64(1)).astype(np.uint8),
        "len_err": ((h >> np.uint64(1)) & np.uint64(1)).astype(np.uint8),
        "overflow": ((h >> np.uint64(2)) & np.uint64(1)).astype(np.uint8),
        "num_events": ((h >> np.uint64(8)) & np.uint64(0xFFFF)).astype(np.uint32),
        "seq": ((h >> np.uint64(24)) & np.uint64(0xFF)).astype(np.uint8),
        "cycles": ((h >> np.uint64(32)) & np.uint64(0xFFFFFFFF)).astype(np.uint32),
    }


def lambda_fit(ds: list[int], eps: list[float]) -> float:
    """Least squares of ln(eps) on (d + 1)/2; returns exp(-slope)."""
    x = (np.asarray(ds, dtype=float) + 1.0) / 2.0
    y = np.log(np.asarray(eps, dtype=float))
    slope = np.polyfit(x, y, 1)[0]
    return float(math.exp(-slope))


def lambda_pair(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float, float]:
    """Lambda = (k1/n1)/(k2/n2) with 95% interval exp(+/- 1.96 sqrt(1/k1 + 1/k2))."""
    if k1 == 0 or k2 == 0:
        raise ValueError("lambda_pair: k1 and k2 must be nonzero")
    lam = (k1 / n1) / (k2 / n2)
    f = math.exp(1.96 * math.sqrt(1.0 / k1 + 1.0 / k2))
    return lam, lam / f, lam * f
