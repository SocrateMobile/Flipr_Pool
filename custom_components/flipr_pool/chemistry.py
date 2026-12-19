"""Independent pool water chemistry calculations for Flipr Pool Control.

Implements standard Langelier Saturation Index (LSI / ASTM D3739),
Nernst-based ORP-to-free-chlorine estimation, and hypochlorous acid (HOCl)
active-chlorine calculation accounting for pH, temperature, and cyanuric acid.
"""
from __future__ import annotations

import logging
import math

_LOGGER = logging.getLogger(__name__)


def _saturation_ph(temp_c: float, tac_ppm: float, th_ppm: float, tds_ppm: float) -> float:
    """Compute Langelier saturation pH (pHs) using ASTM D3739 / APHA formula."""
    factor_tds = (math.log10(max(1.0, tds_ppm)) - 1.0) / 10.0
    factor_temp = -13.12 * math.log10(temp_c + 273.15) + 34.55
    factor_hardness = math.log10(max(1.0, th_ppm)) - 0.4
    factor_alkalinity = math.log10(max(1.0, tac_ppm))
    return (9.3 + factor_tds + factor_temp) - (factor_hardness + factor_alkalinity)


def _hocl_dissociation_fraction(ph: float, temp_c: float) -> float:
    """Return the fraction of free chlorine present as active HOCl vs OCl-."""
    clamped_temp = max(0.0, min(float(temp_c), 55.0))
    # Standard linear approximation around pKa(25°C) = 7.54
    pka_hocl = 7.54 - 0.014 * (clamped_temp - 25.0)
    return 1.0 / (1.0 + math.pow(10.0, float(ph) - pka_hocl))


def compute_isl(
    temp: float | None,
    ph: float | None,
    tac: float | None,
    th: float | None,
    tds: float | None,
) -> float | None:
    """Compute the Langelier Saturation Index (LSI = pH - pHs)."""
    if temp is None or ph is None or tac is None or th is None or tds is None:
        return None
    if tac <= 0 or th <= 0 or tds <= 0:
        return None
    try:
        phs = _saturation_ph(float(temp), float(tac), float(th), float(tds))
        return round(float(ph) - phs, 2)
    except (ValueError, TypeError, OverflowError) as err:
        _LOGGER.debug("LSI calculation failed: %s", err)
        return None


def compute_ph_equilibrium(
    temp: float | None,
    tac: float | None,
    th: float | None,
    tds: float | None,
) -> float | None:
    """Compute the equilibrium saturation pH (pHs) of the pool water."""
    if temp is None or tac is None or th is None or tds is None:
        return None
    if tac <= 0 or th <= 0 or tds <= 0:
        return None
    try:
        phs = _saturation_ph(float(temp), float(tac), float(th), float(tds))
        return round(phs, 2)
    except (ValueError, TypeError, OverflowError) as err:
        _LOGGER.debug("Equilibrium pH calculation failed: %s", err)
        return None


def estimate_free_chlorine(
    orp: float | None,
    ph: float | None,
    cya: float = 40.0,
) -> float | None:
    """Estimate total free chlorine (mg/L) from ORP (mV), pH, and CYA (mg/L)."""
    if orp is None or ph is None:
        return None
    try:
        orp_mv = float(orp)
        ph_val = float(ph)
        cya_ppm = max(0.0, float(cya))

        if orp_mv < 400.0:
            return 0.0

        # Empirical Pt/Ag-AgCl pool electrode response anchored at 715 mV for 1 mg/L HOCl at pH 7.4
        hocl_fraction = max(0.05, _hocl_dissociation_fraction(ph_val, 25.0))
        potential_shift = (orp_mv - 715.0) + 60.0 * (ph_val - 7.4)
        hocl_mg_l = math.pow(10.0, potential_shift / 115.0)
        free_chlorine = (hocl_mg_l / hocl_fraction) * (1.0 + cya_ppm / 60.0)

        return round(max(0.0, min(free_chlorine, 15.0)), 2)
    except (ValueError, TypeError, OverflowError, ZeroDivisionError) as err:
        _LOGGER.debug("Free chlorine estimation failed: %s", err)
        return None


def compute_active_chlorine_from_fc(
    fc_estimated: float | None,
    ph: float,
    temp_c: float,
    cya: float,
) -> float | None:
    """Compute disinfecting active chlorine (HOCl in mg/L) from free chlorine, pH, temp, and CYA."""
    if fc_estimated is None:
        return None
    try:
        fc_val = float(fc_estimated)
        if fc_val <= 0.0:
            return 0.0

        hocl_fraction = _hocl_dissociation_fraction(float(ph), float(temp_c))
        cya_ppm = max(0.0, float(cya))
        # CYA binding attenuation (O'Brien cyanurate equilibrium approximation)
        cya_attenuation = 1.0 + 0.03 * cya_ppm
        active_hocl = (fc_val * hocl_fraction) / cya_attenuation
        return round(max(0.0, active_hocl), 4)
    except (ValueError, TypeError, OverflowError, ZeroDivisionError) as err:
        _LOGGER.debug("Active chlorine calculation failed: %s", err)
        return None
