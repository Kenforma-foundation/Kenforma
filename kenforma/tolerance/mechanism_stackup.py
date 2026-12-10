"""Nonlinear kinematic mechanism tolerance stack-up & sensitivity engine.

Pure-Python + NumPy (zero OCC/Qt imports). Provides exact analytical and
deterministic seeded Monte Carlo error propagation for:

1. :func:`analyze_slider_crank_tolerance` — inline slider-crank piston position,
   exact partial derivatives, linear RSS 3-sigma & % variance contribution,
   and nonlinear Monte Carlo statistics.
2. :func:`analyze_four_bar_transmission` — 4-bar Grashof classification,
   exact loop-closure output rocker angle ``theta4`` & transmission angle ``mu``,
   sensitivity ranking, and Monte Carlo tolerance propagation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Mapping, Sequence

import numpy as np

_LINK_NAMES: tuple[str, str, str, str] = ('ground', 'crank', 'coupler', 'rocker')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {mag}')
    elif mag <= 0.0:
        raise ValueError(f'{name} must be > 0 mm, got {mag}')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f'{name} must be finite, got {val!r}')
    if min_val is not None and fval < min_val:
        raise ValueError(f'{name} must be >= {min_val}, got {fval}')
    return fval


def _req_samples(samples: int) -> int:
    if isinstance(samples, bool) or not isinstance(samples, (int, np.integer)):
        raise TypeError(f'samples must be an integer, got {type(samples).__name__}.')
    n = int(samples)
    if n < 10:
        raise ValueError(f'samples must be >= 10, got {n}')
    return n


def _parse_link_tols_mm(link_tols_mm: Sequence[float] | Mapping[str, float]) -> tuple[float, float, float, float]:
    if isinstance(link_tols_mm, Mapping):
        missing = [k for k in _LINK_NAMES if k not in link_tols_mm]
        if missing:
            raise ValueError(f'link_tols_mm missing keys: {missing}')
        raw = [link_tols_mm[k] for k in _LINK_NAMES]
    elif isinstance(link_tols_mm, Sequence) and not isinstance(link_tols_mm, (str, bytes)):
        if len(link_tols_mm) != 4:
            raise ValueError(f'link_tols_mm must have 4 entries, got {len(link_tols_mm)}')
        raw = list(link_tols_mm)
    else:
        raise TypeError(f'link_tols_mm must be a 4-element sequence or dict, got {type(link_tols_mm).__name__}.')
    out: list[float] = []
    for name, item in zip(_LINK_NAMES, raw):
        if hasattr(item, 'to'):
            out.append(_req_len_mm(item, f'link_tols_mm[{name}]', allow_zero=True))
        else:
            out.append(_req_float(item, f'link_tols_mm[{name}]', min_val=0.0))
    return (out[0], out[1], out[2], out[3])


@dataclass(frozen=True)
class SliderCrankToleranceResult:
    """Kinematic tolerance stack-up result for an inline slider-crank mechanism."""

    crank_radius_mm: float
    rod_length_mm: float
    crank_angle_deg: float
    nominal_position_mm: float
    dx_dr: float
    dx_dL: float
    dx_dtheta_mm_per_rad: float
    dx_dtheta_mm_per_deg: float
    rss_3sigma_mm: float
    variance_contributions_pct: dict[str, float]
    mc_mean_mm: float
    mc_std_mm: float
    mc_3sigma_mm: float
    mc_min_mm: float
    mc_max_mm: float
    samples: int
    valid_samples: int
    seed: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_slider_crank_tolerance(
    crank_radius: Any,
    crank_tol: Any,
    rod_length: Any,
    rod_tol: Any,
    crank_angle_deg: float,
    angle_tol_deg: float = 0.1,
    samples: int = 5000,
    seed: int = 42,
) -> SliderCrankToleranceResult:
    """Propagate crank, rod, and angle tolerances through an inline slider-crank.

    Nominal piston position: ``x = r * cos(theta) + sqrt(L^2 - (r * sin(theta))^2)``.
    Tolerances are bilateral 3-sigma half-bands (``sigma = tol / 3``).
    """
    r_mm = _req_len_mm(crank_radius, 'crank_radius')
    tr_mm = _req_len_mm(crank_tol, 'crank_tol', allow_zero=True)
    l_mm = _req_len_mm(rod_length, 'rod_length')
    tl_mm = _req_len_mm(rod_tol, 'rod_tol', allow_zero=True)
    th_deg = _req_float(crank_angle_deg, 'crank_angle_deg')
    t_th_deg = _req_float(angle_tol_deg, 'angle_tol_deg', min_val=0.0)
    n_samples = _req_samples(samples)
    seed_int = int(seed)

    if l_mm <= r_mm:
        raise ValueError(f'rod_length ({l_mm} mm) must be strictly greater than crank_radius ({r_mm} mm).')

    theta = math.radians(th_deg)
    t_theta = math.radians(t_th_deg)
    s = math.sin(theta)
    c = math.cos(theta)
    denom = math.sqrt(l_mm * l_mm - (r_mm * s) ** 2)

    x_nom = r_mm * c + denom
    dx_dr = c - (r_mm * s * s) / denom
    dx_dl = l_mm / denom
    dx_dtheta_rad = -r_mm * s * (1.0 + (r_mm * c) / denom)
    dx_dtheta_deg = dx_dtheta_rad * (math.pi / 180.0)

    e_r = abs(dx_dr) * tr_mm
    e_l = abs(dx_dl) * tl_mm
    e_th = abs(dx_dtheta_rad) * t_theta
    rss_var = e_r * e_r + e_l * e_l + e_th * e_th
    rss_3sigma = math.sqrt(rss_var)
    if rss_var > 0.0:
        var_pct = {
            'crank_radius': 100.0 * (e_r * e_r) / rss_var,
            'rod_length': 100.0 * (e_l * e_l) / rss_var,
            'crank_angle': 100.0 * (e_th * e_th) / rss_var,
        }
    else:
        var_pct = {'crank_radius': 0.0, 'rod_length': 0.0, 'crank_angle': 0.0}

    rng = np.random.default_rng(seed_int)
    r_s = r_mm + rng.normal(0.0, tr_mm / 3.0, size=n_samples) if tr_mm > 0.0 else np.full(n_samples, r_mm)
    l_s = l_mm + rng.normal(0.0, tl_mm / 3.0, size=n_samples) if tl_mm > 0.0 else np.full(n_samples, l_mm)
    th_s = theta + rng.normal(0.0, t_theta / 3.0, size=n_samples) if t_theta > 0.0 else np.full(n_samples, theta)

    radicand = l_s * l_s - (r_s * np.sin(th_s)) ** 2
    valid_mask = (r_s > 0.0) & (l_s > 0.0) & (radicand >= 0.0)
    valid_count = int(np.count_nonzero(valid_mask))
    if valid_count == 0:
        raise ValueError('No valid slider-crank Monte Carlo samples (L^2 < (r*sin(theta))^2).')

    x_s = r_s[valid_mask] * np.cos(th_s[valid_mask]) + np.sqrt(radicand[valid_mask])
    mc_mean = float(np.mean(x_s))
    mc_std = float(np.std(x_s, ddof=1)) if valid_count > 1 else 0.0

    return SliderCrankToleranceResult(
        crank_radius_mm=r_mm, rod_length_mm=l_mm, crank_angle_deg=th_deg,
        nominal_position_mm=x_nom, dx_dr=dx_dr, dx_dL=dx_dl,
        dx_dtheta_mm_per_rad=dx_dtheta_rad, dx_dtheta_mm_per_deg=dx_dtheta_deg,
        rss_3sigma_mm=rss_3sigma, variance_contributions_pct=var_pct,
        mc_mean_mm=mc_mean, mc_std_mm=mc_std, mc_3sigma_mm=3.0 * mc_std,
        mc_min_mm=float(np.min(x_s)), mc_max_mm=float(np.max(x_s)),
        samples=n_samples, valid_samples=valid_count, seed=seed_int,
    )


def _classify_grashof(l1: float, l2: float, l3: float, l4: float) -> tuple[bool, str, float]:
    s_min, p_mid, q_mid, l_max = sorted((l1, l2, l3, l4))
    margin = (p_mid + q_mid) - (s_min + l_max)
    eps = 1e-12 * max(l_max, 1.0)
    if margin < -eps:
        return False, 'non-grashof', margin
    if abs(margin) <= eps:
        return True, 'change-point', 0.0
    if abs(l1 - s_min) <= eps:
        return True, 'double-crank', margin
    if abs(l2 - s_min) <= eps or abs(l4 - s_min) <= eps:
        return True, 'crank-rocker', margin
    return True, 'double-rocker', margin


def _solve_four_bar_scalar(
    l1: float, l2: float, l3: float, l4: float, th2_rad: float
) -> tuple[float, float, float]:
    """Solve open-mode 4-bar loop closure; returns (theta3_deg, theta4_deg, mu_deg)."""
    ax, ay = l2 * math.cos(th2_rad), l2 * math.sin(th2_rad)
    dx, dy = ax - l1, ay
    d = math.hypot(dx, dy)
    if d <= 1e-12:
        raise ValueError('Degenerate 4-bar configuration: crank pin coincides with rocker pivot.')
    if d > l3 + l4 + 1e-9 or d < abs(l3 - l4) - 1e-9:
        raise ValueError(
            f'4-bar linkage does not close at crank angle {math.degrees(th2_rad):.3f} deg '
            f'(diagonal d={d:.4f} mm outside [|{l3}-{l4}|, {l3}+{l4}]).'
        )
    cos_mu = max(-1.0, min(1.0, (l3 * l3 + l4 * l4 - d * d) / (2.0 * l3 * l4)))
    cos_psi = max(-1.0, min(1.0, (d * d + l4 * l4 - l3 * l3) / (2.0 * d * l4)))
    th4_rad = (math.atan2(dy, dx) - math.acos(cos_psi)) % (2.0 * math.pi)
    bx, by = l1 + l4 * math.cos(th4_rad), l4 * math.sin(th4_rad)
    th3_rad = math.atan2(by - ay, bx - ax) % (2.0 * math.pi)
    return math.degrees(th3_rad), math.degrees(th4_rad), math.degrees(math.acos(cos_mu))


def _solve_four_bar_vec(
    l1: np.ndarray, l2: np.ndarray, l3: np.ndarray, l4: np.ndarray, th2_rad: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized open-mode 4-bar loop closure returning (valid_mask, theta4_deg, mu_deg)."""
    dx = l2 * math.cos(th2_rad) - l1
    dy = l2 * math.sin(th2_rad)
    d = np.hypot(dx, dy)
    valid = (
        (l1 > 0.0) & (l2 > 0.0) & (l3 > 0.0) & (l4 > 0.0)
        & (d > 1e-12) & (d <= l3 + l4) & (d >= np.abs(l3 - l4))
    )
    th4_deg = np.full_like(d, np.nan)
    mu_deg = np.full_like(d, np.nan)
    if not np.any(valid):
        return valid, th4_deg, mu_deg
    dv, l3v, l4v = d[valid], l3[valid], l4[valid]
    cos_mu = np.clip((l3v * l3v + l4v * l4v - dv * dv) / (2.0 * l3v * l4v), -1.0, 1.0)
    cos_psi = np.clip((dv * dv + l4v * l4v - l3v * l3v) / (2.0 * dv * l4v), -1.0, 1.0)
    th4_rad = np.mod(np.arctan2(dy[valid], dx[valid]) - np.arccos(cos_psi), 2.0 * math.pi)
    th4_deg[valid] = np.degrees(th4_rad)
    mu_deg[valid] = np.degrees(np.arccos(cos_mu))
    return valid, th4_deg, mu_deg


@dataclass(frozen=True)
class FourBarToleranceResult:
    """Kinematic tolerance & transmission-angle analysis for a 4-bar linkage."""

    ground_len_mm: float
    crank_len_mm: float
    coupler_len_mm: float
    rocker_len_mm: float
    crank_angle_deg: float
    is_grashof: bool
    grashof_type: str
    grashof_margin_mm: float
    nominal_theta3_deg: float
    nominal_theta4_deg: float
    nominal_transmission_angle_deg: float
    dtheta4_dL_deg_per_mm: dict[str, float]
    dmu_dL_deg_per_mm: dict[str, float]
    rss_theta4_3sigma_deg: float
    rss_mu_3sigma_deg: float
    theta4_variance_contributions_pct: dict[str, float]
    sensitivity_ranking: tuple[str, ...]
    mc_theta4_mean_deg: float
    mc_theta4_std_deg: float
    mc_theta4_min_deg: float
    mc_theta4_max_deg: float
    mc_mu_mean_deg: float
    mc_mu_std_deg: float
    mc_mu_min_deg: float
    mc_mu_max_deg: float
    samples: int
    valid_samples: int
    seed: int

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['sensitivity_ranking'] = list(self.sensitivity_ranking)
        return payload


def analyze_four_bar_transmission(
    ground_len: Any,
    crank_len: Any,
    coupler_len: Any,
    rocker_len: Any,
    crank_angle_deg: float,
    link_tols_mm: Sequence[float] | Mapping[str, float],
    samples: int = 3000,
    seed: int = 42,
) -> FourBarToleranceResult:
    """Analyze 4-bar Grashof condition, loop-closure output, and link tolerance stack-up."""
    l1 = _req_len_mm(ground_len, 'ground_len')
    l2 = _req_len_mm(crank_len, 'crank_len')
    l3 = _req_len_mm(coupler_len, 'coupler_len')
    l4 = _req_len_mm(rocker_len, 'rocker_len')
    th2_deg = _req_float(crank_angle_deg, 'crank_angle_deg')
    tols = _parse_link_tols_mm(link_tols_mm)
    n_samples = _req_samples(samples)
    seed_int = int(seed)

    is_grashof, g_type, g_margin = _classify_grashof(l1, l2, l3, l4)
    th2_rad = math.radians(th2_deg)
    th3_nom, th4_nom, mu_nom = _solve_four_bar_scalar(l1, l2, l3, l4, th2_rad)

    nom_links = [l1, l2, l3, l4]
    dth4: dict[str, float] = {}
    dmu: dict[str, float] = {}
    e_th4_sq: dict[str, float] = {}
    e_mu_sq: dict[str, float] = {}
    for idx, name in enumerate(_LINK_NAMES):
        h = 1e-5 * max(nom_links[idx], 1.0)
        plus, minus = list(nom_links), list(nom_links)
        plus[idx] += h
        minus[idx] -= h
        _, th4_p, mu_p = _solve_four_bar_scalar(plus[0], plus[1], plus[2], plus[3], th2_rad)
        _, th4_m, mu_m = _solve_four_bar_scalar(minus[0], minus[1], minus[2], minus[3], th2_rad)
        s_th4 = (((th4_p - th4_m + 180.0) % 360.0) - 180.0) / (2.0 * h)
        s_mu = (mu_p - mu_m) / (2.0 * h)
        dth4[name] = s_th4
        dmu[name] = s_mu
        e_th4_sq[name] = (s_th4 * tols[idx]) ** 2
        e_mu_sq[name] = (s_mu * tols[idx]) ** 2

    tot_th4_var = sum(e_th4_sq.values())
    tot_mu_var = sum(e_mu_sq.values())
    th4_var_pct = (
        {k: 100.0 * e_th4_sq[k] / tot_th4_var for k in _LINK_NAMES}
        if tot_th4_var > 0.0
        else {k: 0.0 for k in _LINK_NAMES}
    )

    def _rank_key(link_name: str) -> tuple[float, float, str]:
        return (-th4_var_pct[link_name], -abs(dth4[link_name]), link_name)

    ranking = tuple(sorted(_LINK_NAMES, key=_rank_key))
    rng = np.random.default_rng(seed_int)
    sampled = [
        nom_v + rng.normal(0.0, tol_v / 3.0, size=n_samples) if tol_v > 0.0 else np.full(n_samples, nom_v)
        for nom_v, tol_v in zip(nom_links, tols)
    ]
    valid_mask, th4_s, mu_s = _solve_four_bar_vec(sampled[0], sampled[1], sampled[2], sampled[3], th2_rad)
    valid_count = int(np.count_nonzero(valid_mask))
    if valid_count == 0:
        raise ValueError('No valid 4-bar Monte Carlo samples closed.')

    th4_valid = ((th4_s[valid_mask] - th4_nom + 180.0) % 360.0) - 180.0 + th4_nom
    mu_valid = mu_s[valid_mask]

    return FourBarToleranceResult(
        ground_len_mm=l1, crank_len_mm=l2, coupler_len_mm=l3, rocker_len_mm=l4,
        crank_angle_deg=th2_deg, is_grashof=is_grashof, grashof_type=g_type,
        grashof_margin_mm=g_margin, nominal_theta3_deg=th3_nom, nominal_theta4_deg=th4_nom,
        nominal_transmission_angle_deg=mu_nom, dtheta4_dL_deg_per_mm=dth4,
        dmu_dL_deg_per_mm=dmu, rss_theta4_3sigma_deg=math.sqrt(tot_th4_var),
        rss_mu_3sigma_deg=math.sqrt(tot_mu_var), theta4_variance_contributions_pct=th4_var_pct,
        sensitivity_ranking=ranking, mc_theta4_mean_deg=float(np.mean(th4_valid)),
        mc_theta4_std_deg=float(np.std(th4_valid, ddof=1)) if valid_count > 1 else 0.0,
        mc_theta4_min_deg=float(np.min(th4_valid)), mc_theta4_max_deg=float(np.max(th4_valid)),
        mc_mu_mean_deg=float(np.mean(mu_valid)),
        mc_mu_std_deg=float(np.std(mu_valid, ddof=1)) if valid_count > 1 else 0.0,
        mc_mu_min_deg=float(np.min(mu_valid)), mc_mu_max_deg=float(np.max(mu_valid)),
        samples=n_samples, valid_samples=valid_count, seed=seed_int,
    )


__all__ = [
    'FourBarToleranceResult',
    'SliderCrankToleranceResult',
    'analyze_four_bar_transmission',
    'analyze_slider_crank_tolerance',
]
