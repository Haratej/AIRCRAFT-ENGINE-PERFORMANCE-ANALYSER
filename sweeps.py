"""Parameter sweeps and 2-D maps over the engine models (pure Python, no UI dependencies)."""
import math
from dataclasses import replace

import efficiency as ef
from atmosphere import isa, R as _R_AIR, GAMMA as _GAMMA_AIR
from engines import Flight

METRICS = {
    "TSFC [mg/(N·s)]": "tsfc",
    "Specific impulse [s]": "isp",
    "Thermal efficiency": "eta_th",
    "Propulsive efficiency": "eta_p",
    "Overall efficiency": "eta_o",
    "Specific thrust [N·s/kg]": "specific_thrust",
}

# (label, attribute, low, high).  attribute "M0" means flight Mach number.
PIC = ("Compressor pressure ratio πc", "pi_c", 4.0, 40.0)
PIF = ("Fan pressure ratio πf", "pi_f", 1.1, 2.5)
ALPHA = ("Bypass ratio α", "alpha", 0.0, 12.0)
PHI = ("Power split φ", "phi", 0.5, 0.98)
TT4 = ("Max cycle temperature Tt4 [K]", "Tt4", 1100.0, 2000.0)
TT4_RAM = ("Max cycle temperature Tt4 [K]", "Tt4", 1400.0, 2400.0)
MACH_RAM = ("Flight Mach number M0", "M0", 1.5, 5.0)
MACH_SCR = ("Flight Mach number M0", "M0", 5.0, 10.0)
FUEL_AIR = ("Fuel-air ratio f", "f_fuel", 0.004, 0.025)
M_CI = ("Combustor inlet Mach", "M_ci", 2.0, 4.0)

# Pressure-ratio-like and temperature-like design variables per engine
DESIGN_VARS = {
    "Turbojet": [PIC, TT4],
    "Turbofan": [PIC, PIF, ALPHA, TT4],
    "Turboprop": [PIC, PHI, TT4],
    "Ramjet": [MACH_RAM, TT4_RAM],
    "Scramjet": [MACH_SCR, FUEL_AIR, M_CI],
}


def efficiency_vars(engine, p):
    v = []
    if engine == "Scramjet":
        v.append(("Intake KE efficiency ηKE", "eta_ke_d", 0.70, 0.98))
    elif p.intake_mode == "efficiency":
        v.append(("Intake adiabatic efficiency ηd", "eta_d", 0.80, 1.0))
    else:
        v.append(("Intake pressure recovery πd", "pi_d", 0.85, 1.0))
    if engine in ("Turbofan", "Turbojet", "Turboprop"):
        v.append(("Compressor efficiency ηc", "eta_c", 0.70, 0.95))
    if engine == "Turbofan":
        v.append(("Fan efficiency ηf", "eta_f", 0.70, 0.95))
    if engine in ("Turbojet", "Turbofan", "Turboprop"):
        v.append(("Turbine (HPT) efficiency ηt", "eta_hpt", 0.75, 0.97))
        v.append(("HPT mechanical efficiency", "eta_m_hpt", 0.95, 1.0))
    if engine in ("Turbofan", "Turboprop"):
        v.append(("LPT efficiency", "eta_lpt", 0.75, 0.97))
        v.append(("LPT mechanical efficiency", "eta_m_lpt", 0.95, 1.0))
    if engine == "Turboprop":
        v += [("Gearbox efficiency", "eta_gb", 0.94, 1.0), ("Propeller efficiency", "eta_prop", 0.6, 0.95)]
    v += [("Combustor efficiency ηb", "eta_b", 0.90, 1.0), ("Combustor pressure ratio πb", "pi_b", 0.80, 1.0)]
    if p.nozzle_mode == "efficiency":
        v.append(("Nozzle efficiency ηn", "eta_n", 0.85, 1.0))
        if engine == "Turbofan":
            v.append(("Bypass nozzle efficiency", "eta_fn", 0.85, 1.0))
    else:
        v.append(("Nozzle pressure ratio πn", "pi_n", 0.90, 1.0))
        if engine == "Turbofan":
            v.append(("Bypass nozzle pressure ratio πfn", "pi_fn", 0.90, 1.0))
    return v


def _reflight(flight, alt_km, M0, V0, hold):
    """New flight condition. ISA altitude if alt_km is given; speed from M0 or V0, else held (Mach or speed)."""
    if alt_km is not None:
        T0, P0, _, _ = isa(alt_km * 1000.0)
        a0 = math.sqrt(_GAMMA_AIR * _R_AIR * T0)
    else:
        T0, P0, a0 = flight.T0, flight.P0, flight.a0
    if M0 is not None:
        M = M0
    elif V0 is not None:
        M = V0 / a0
    elif hold == "speed":
        M = flight.V0 / a0
    else:
        M = flight.M0
    return Flight(T0, P0, a0, M, M * a0)


def run(fn, flight, p, hold="mach", **over):
    """Evaluate the cycle with overrides; returns a Result, or None if the point is infeasible.

    Special override keys: "M0" (Mach), "V0" (speed, m/s), "ALT_KM" (ISA altitude, km).
    When only the altitude changes, `hold` ("mach" or "speed") says which one stays constant."""
    try:
        if any(k in over for k in ("M0", "V0", "ALT_KM")):
            flight = _reflight(flight, over.pop("ALT_KM", None), over.pop("M0", None), over.pop("V0", None), hold)
        return fn(flight, replace(p, **over))
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def metric(r, key):
    return float("nan") if r is None else getattr(r, key)


def current_value(flight, p, attr):
    return flight.M0 if attr == "M0" else getattr(p, attr)


def linspace(lo, hi, n):
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def sweep(fn, flight, p, attr, lo, hi, n=31, **fixed):
    xs = linspace(lo, hi, n)
    return xs, [run(fn, flight, p, **{**fixed, attr: x}) for x in xs]


def family(fn, flight, p, x_var, f_var, n=31, n_curves=4):
    """Curves of every metric vs x_var, one curve per value of f_var."""
    _, xa, xlo, xhi = x_var
    _, fa, flo, fhi = f_var
    xs = linspace(xlo, xhi, n)
    out = {}
    for fv in linspace(flo, fhi, n_curves + 2)[1:-1]:      # skip the extremes, which are often infeasible
        out[fv] = [run(fn, flight, p, **{xa: x, fa: fv}) for x in xs]
    return xs, out


def grid(fn, flight, p, x_var, y_var, n=25):
    _, xa, xlo, xhi = x_var
    _, ya, ylo, yhi = y_var
    xs, ys = linspace(xlo, xhi, n), linspace(ylo, yhi, n)
    results = [[run(fn, flight, p, **{xa: x, ya: y}) for x in xs] for y in ys]
    Z = {label: [[metric(r, key) for r in row] for row in results] for label, key in METRICS.items()}
    return xs, ys, Z


# ------------------------------------------------------------------ efficiency analysis
_MACH_RANGE = {"Turbojet": (0.1, 1.0), "Turbofan": (0.1, 1.0), "Turboprop": (0.1, 0.7),
               "Ramjet": (1.5, 5.0), "Scramjet": (5.0, 10.0)}
_ALT_RANGE = {"Turbojet": (0.0, 15.0), "Turbofan": (0.0, 15.0), "Turboprop": (0.0, 10.0),
              "Ramjet": (5.0, 25.0), "Scramjet": (20.0, 32.0)}


def eff_axes(engine, flight):
    """Variables for the efficiency analysis: label -> dict(key, default lo/hi, slider min/max/step)."""
    mlo, mhi = _MACH_RANGE[engine]
    alo, ahi = _ALT_RANGE[engine]
    axes = {}
    if engine in ("Turbojet", "Turbofan", "Turboprop"):
        axes["Compressor pressure ratio πc"] = dict(key="pi_c", lo=4.0, hi=40.0, min=2.0, max=60.0, step=0.5)
    axes["Flight Mach number M0"] = dict(key="M0", lo=mlo, hi=mhi, min=0.05, max=12.0, step=0.05)
    axes["Flight speed V0 [m/s]"] = dict(key="V0", lo=round(mlo * flight.a0, -1), hi=round(mhi * flight.a0, -1),
                                         min=10.0, max=3600.0, step=10.0)
    axes["Altitude [km]"] = dict(key="ALT_KM", lo=alo, hi=ahi, min=0.0, max=32.0, step=0.5)
    return axes


def _point(fn, engine, flight, p, hold, over):
    res = run(fn, flight, p, hold=hold, **over)
    if res is None:
        return None
    stage, cycle = ef.efficiencies(engine, res, p)
    return stage, cycle, res


def eff_sweep(fn, engine, flight, p, key, lo, hi, n=41, hold="mach"):
    """Returns (xs, points); each point is (stage dict, cycle dict, Result) or None if infeasible."""
    xs = linspace(lo, hi, n)
    return xs, [_point(fn, engine, flight, p, hold, {key: x}) for x in xs]


def eff_grid(fn, engine, flight, p, xkey, xlo, xhi, ykey, ylo, yhi, n=21, hold="mach"):
    """Every efficiency (plus TSFC and Isp) on a 2-D grid. Returns xs, ys, {label: 2-D list}."""
    xs, ys = linspace(xlo, xhi, n), linspace(ylo, yhi, n)
    pts = [[_point(fn, engine, flight, p, hold, {xkey: x, ykey: y}) for x in xs] for y in ys]
    first = next((pt for row in pts for pt in row if pt), None)
    if first is None:
        return xs, ys, {}
    nan = float("nan")
    labels = list(first[0]) + list(first[1])
    Z = {lab: [[(pt[0].get(lab, pt[1].get(lab, nan)) if pt else nan) for pt in row] for row in pts] for lab in labels}
    Z["TSFC [mg/(N·s)]"] = [[pt[2].tsfc if pt else nan for pt in row] for row in pts]
    Z["Specific impulse [s]"] = [[pt[2].isp if pt else nan for pt in row] for row in pts]
    return xs, ys, Z
