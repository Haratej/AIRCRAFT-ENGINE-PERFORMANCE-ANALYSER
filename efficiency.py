"""Stage and cycle efficiencies derived from the station states (independent of how the inputs were specified)."""
import math

NAN = float("nan")


def _st(res, name):
    return next((s for s in res.stations if s.name == name), None)


def _compression(s_in, s_out):
    g = s_in.gamma
    pi, tau = s_out.Pt / s_in.Pt, s_out.Tt / s_in.Tt
    if pi <= 1.0 or tau <= 1.0:
        return NAN, NAN
    return (pi ** ((g - 1.0) / g) - 1.0) / (tau - 1.0), (g - 1.0) / g * math.log(pi) / math.log(tau)


def _expansion(s_in, s_out):
    g = s_in.gamma
    pi, tau = s_out.Pt / s_in.Pt, s_out.Tt / s_in.Tt
    if not (0.0 < pi < 1.0 and 0.0 < tau < 1.0):
        return NAN, NAN
    return (1.0 - tau) / (1.0 - pi ** ((g - 1.0) / g)), math.log(tau) / ((g - 1.0) / g * math.log(pi))


def _nozzle(s_in, s_out):
    g = s_in.gamma
    T_s = s_in.Tt * (s_out.P / s_in.Pt) ** ((g - 1.0) / g)
    den = s_in.Tt - T_s
    return (s_in.Tt - s_out.T) / den if den > 0 else NAN


def efficiencies(engine, res, p):
    """Returns (stage, cycle): two ordered dicts label -> value."""
    stage = {}
    s0, s2 = _st(res, "0"), _st(res, "2")
    # intake: adiabatic efficiency vs ambient, and total-pressure recovery
    g = s0.gamma
    if engine == "Scramjet":       # kinetic-energy efficiency (Heiser & Pratt), the scramjet intake's own definition
        T2s = s2.T * (res.P0 / s2.P) ** ((g - 1.0) / g)
        stage["Intake – kinetic energy"] = (s0.Tt - T2s) / (s0.Tt - res.T0)
    elif res.M0 >= 0.05:
        stage["Intake – adiabatic"] = ((s2.Pt / res.P0) ** ((g - 1.0) / g) - 1.0) / (s0.Tt / res.T0 - 1.0)
    else:
        stage["Intake – adiabatic"] = NAN
    stage["Intake – pressure recovery"] = s2.Pt / s0.Pt

    prev = s2
    s13 = _st(res, "13")
    if s13:
        iso, poly = _compression(s2, s13)
        stage["Fan – isentropic"], stage["Fan – polytropic"] = iso, poly
        prev = s13
    s3 = _st(res, "3")
    if s3:
        iso, poly = _compression(prev, s3)
        stage["Compressor – isentropic"], stage["Compressor – polytropic"] = iso, poly
        prev = s3
    s4 = _st(res, "4")
    stage["Burner – combustion"] = p.eta_b
    stage["Burner – pressure ratio"] = s4.Pt / prev.Pt

    s45, s5, s9, s19 = _st(res, "4.5"), _st(res, "5"), _st(res, "9"), _st(res, "19")
    if s45:
        first, second = ("HPT", "LPT" if engine == "Turbofan" else "Power turbine")
        iso, poly = _expansion(s4, s45)
        stage[f"{first} – isentropic"], stage[f"{first} – polytropic"] = iso, poly
        iso, poly = _expansion(s45, s5)
        stage[f"{second} – isentropic"], stage[f"{second} – polytropic"] = iso, poly
    elif s5:
        iso, poly = _expansion(s4, s5)
        stage["Turbine – isentropic"], stage["Turbine – polytropic"] = iso, poly

    stage["Core nozzle – adiabatic" if s19 else "Nozzle – adiabatic"] = _nozzle(s5 or s4, s9)
    if s19:
        stage["Bypass nozzle – adiabatic"] = _nozzle(s13, s19)
    if engine == "Turboprop":
        stage["Gearbox"], stage["Propeller"] = p.eta_gb, p.eta_prop

    # cycle level
    Pt_b = (s3 or s2).Pt
    cycle = {
        "Thermal efficiency": res.eta_th,
        "Propulsive efficiency": res.eta_p,
        "Overall efficiency": res.eta_o,
        "Ideal Brayton thermal efficiency": 1.0 - (res.P0 / Pt_b) ** ((g - 1.0) / g),
    }
    return stage, cycle
