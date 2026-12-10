"""Engine cycle assemblies (design point): turbojet, turbofan, turboprop, ramjet, scramjet."""
import math
from dataclasses import dataclass, field

import components as c
from atmosphere import isa, R as R_AIR, GAMMA as GAMMA_AIR

# fuel: (lower heating value [J/kg], stoichiometric fuel-air ratio)
FUELS = {
    "Jet-A / JP-8 (kerosene)": (43.0e6, 0.068),
    "Hydrogen": (120.0e6, 0.0292),
    "Methane": (50.0e6, 0.0581),
    "Ethylene": (47.2e6, 0.0676),
}


@dataclass
class Params:
    # ---- common
    fuel: str = "Jet-A / JP-8 (kerosene)"
    mdot0: float = 100.0         # total inlet air mass flow [kg/s]
    gamma_c: float = 1.4
    R_c: float = 287.0
    gamma_t: float = 1.33
    R_t: float = 287.0
    intake_mode: str = "recovery"    # "recovery" (pi_d) or "efficiency" (eta_d)
    pi_d: float = 0.98
    eta_d: float = 0.95
    eta_ke_d: float = 0.90           # scramjet intake kinetic-energy efficiency
    Tt4: float = 1500.0              # maximum cycle temperature [K]
    f_fuel: float = 0.012            # scramjet fuel-air ratio (Tt4 is then an output)
    pi_b: float = 0.96
    eta_b: float = 0.99
    nozzle_mode: str = "pressure"    # "pressure" (pi_n) or "efficiency" (eta_n)
    pi_n: float = 0.98
    eta_n: float = 0.97
    pi_fn: float = 0.98
    eta_fn: float = 0.97
    nozzle_type: str = "convergent"  # "convergent" or "cd" (set p9/p0)
    p9_ratio: float = 1.0
    p19_ratio: float = 1.0
    # ---- turbomachinery
    eff_basis: str = "polytropic"   # eta_c, eta_f, eta_hpt, eta_lpt are polytropic or isentropic
    pi_c: float = 12.0
    eta_c: float = 0.90
    pi_f: float = 1.6
    eta_f: float = 0.90
    alpha: float = 5.0               # bypass ratio
    eta_hpt: float = 0.90            # turbojet: the single turbine
    eta_lpt: float = 0.90
    eta_m_hpt: float = 0.99
    eta_m_lpt: float = 0.99
    # ---- turboprop
    phi: float = 0.90                # power split: share of post-HPT expansion taken by the power turbine
    eta_gb: float = 0.98
    eta_prop: float = 0.85
    # ---- assumed station Mach numbers (static properties only)
    M2: float = 0.5
    M13: float = 0.5
    M3: float = 0.25
    M4: float = 0.3
    M45: float = 0.35
    M5: float = 0.4
    M_ci: float = 3.0                # scramjet combustor inlet Mach

    @property
    def QR(self):
        return FUELS[self.fuel][0]

    @property
    def f_stoich(self):
        return FUELS[self.fuel][1]


@dataclass
class Flight:
    T0: float
    P0: float
    a0: float
    M0: float
    V0: float


def make_flight(altitude_m=None, mach=None, speed=None, T0=None, P0=None):
    if altitude_m is not None:
        T0, P0, _, _ = isa(altitude_m)
    a0 = math.sqrt(GAMMA_AIR * R_AIR * T0)
    if mach is None:
        mach = speed / a0
    return Flight(T0, P0, a0, mach, mach * a0)


@dataclass
class Result:
    stations: list
    f: float
    alpha: float
    mdot_air: float
    mdot_core: float
    mdot_fuel: float
    gross_thrust: float
    ram_drag: float
    net_thrust: float
    specific_thrust: float   # N per kg/s of total air
    tsfc: float              # mg/(N s)
    isp: float               # s
    eta_th: float
    eta_p: float
    eta_o: float
    areas: dict = field(default_factory=dict)
    extras: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    T0: float = 0.0
    P0: float = 0.0
    M0: float = 0.0
    V0: float = 0.0

    def station(self, name):
        return next(s for s in self.stations if s.name == name)


# ------------------------------------------------------------------ helpers
def _freestream(flight, p):
    return c.freestream(flight.T0, flight.P0, flight.M0, p.gamma_c, p.R_c)


def _poly(p):
    return p.eff_basis == "polytropic"


def _intake(p, s0, M_out):
    if p.intake_mode == "efficiency":
        return c.inlet(s0, M_out, eta_d=p.eta_d)
    return c.inlet(s0, M_out, pi_d=p.pi_d)


def _noz(p, s, P0, name, label, fan=False, force_cd=False):
    pressure = p.nozzle_mode == "pressure"
    pi = (p.pi_fn if fan else p.pi_n) if pressure else 1.0
    eta = 1.0 if pressure else (p.eta_fn if fan else p.eta_n)
    cd = force_cd or p.nozzle_type != "convergent"
    ratio = (p.p19_ratio if fan else p.p9_ratio) if cd else None
    return c.nozzle(s, P0, name, label, pi, eta, ratio)


def _assemble(flight, p, stations, f, alpha, ve9, ve19=0.0, Wsh_c=0.0, warnings=None, noz=None):
    """Turn per-kg-of-core-air quantities into the full performance set."""
    V0 = flight.V0
    warnings = list(warnings or [])
    if f > p.f_stoich:
        warnings.append(f"Fuel-air ratio {f:.4f} exceeds stoichiometric ({p.f_stoich:.4f}) for {p.fuel}.")
    if f <= 0:
        raise ValueError("Non-positive fuel-air ratio.")

    m_core = p.mdot0 / (1.0 + alpha)
    jet_net_c = (1.0 + f) * ve9 + alpha * ve19 - (1.0 + alpha) * V0
    prop_c = 0.0
    if Wsh_c > 0:
        if V0 >= 5.0:
            prop_c = p.eta_prop * p.eta_gb * Wsh_c / V0
        else:
            warnings.append("Propeller thrust is not modelled below 5 m/s (static thrust). "
                            "Net thrust shown is jet thrust only.")
    net_c = jet_net_c + prop_c

    fuel_power = f * p.QR
    ke_c = 0.5 * ((1.0 + f) * ve9 ** 2 + alpha * ve19 ** 2 - (1.0 + alpha) * V0 ** 2) + Wsh_c
    eta_th = ke_c / fuel_power
    eta_o = net_c * V0 / fuel_power
    eta_p = eta_o / eta_th if eta_th > 0 else 0.0
    if eta_p > 1.0:
        warnings.append("Propulsive efficiency > 1: net thrust is marginal, and the definition ignores the "
                        "momentum of the injected fuel. Treat these efficiencies as unreliable.")

    net = net_c * m_core
    ram = p.mdot0 * V0
    mf = f * m_core
    areas = {}
    extras = {}
    for key, st in (("A9 [m²]", noz.get("9") if noz else None), ("A19 [m²]", noz.get("19") if noz else None)):
        if st is not None:
            flow = m_core * ((1.0 + f) if key.startswith("A9") else alpha)
            areas[key] = flow * c.exit_area_per_kg(st)

    if Wsh_c > 0:
        shaft_W = Wsh_c * m_core
        prop_shaft_W = shaft_W * p.eta_gb
        extras["Turbine shaft power [kW]"] = shaft_W / 1e3
        extras["Propeller shaft power [kW]"] = prop_shaft_W / 1e3
        extras["Propeller thrust [kN]"] = prop_c * m_core / 1e3
        extras["Jet thrust (net) [kN]"] = jet_net_c * m_core / 1e3
        extras["PSFC [kg/(kW·h)]"] = mf * 3600.0 / (prop_shaft_W / 1e3)
        if V0 >= 5.0:
            eshp = prop_shaft_W + jet_net_c * m_core * V0 / p.eta_prop
            extras["Equivalent shaft power [kW]"] = eshp / 1e3
            extras["ESFC [kg/(kW·h)]"] = mf * 3600.0 / (eshp / 1e3)

    return Result(
        stations=stations, f=f, alpha=alpha, mdot_air=p.mdot0, mdot_core=m_core, mdot_fuel=mf,
        gross_thrust=net + ram, ram_drag=ram, net_thrust=net, specific_thrust=net_c / (1.0 + alpha),
        tsfc=f / net_c * 1e6 if net_c > 0 else float("nan"),
        isp=net_c / (f * c.G0) if net_c > 0 else float("nan"),
        eta_th=eta_th, eta_p=eta_p, eta_o=eta_o, areas=areas, extras=extras, warnings=warnings,
        T0=flight.T0, P0=flight.P0, M0=flight.M0, V0=V0)


# ------------------------------------------------------------------ engines
def turbojet(flight, p):
    P0 = flight.P0
    s0 = _freestream(flight, p)
    s2 = _intake(p, s0, p.M2)
    s3, w_c = c.compressor(s2, p.pi_c, p.eta_c, p.M3, "3", "Compressor exit", polytropic=_poly(p))
    s4, f = c.burner(s3, p.Tt4, p.pi_b, p.eta_b, p.QR, p.gamma_t, p.R_t, p.M4)
    s5 = c.turbine(s4, w_c / ((1 + f) * p.eta_m_hpt), p.eta_hpt, p.M5, "5", "Turbine exit", polytropic=_poly(p))
    s9 = _noz(p, s5, P0, "9", "Core nozzle exit")
    ve9 = c.exit_thrust_per_kg(s9, P0)
    return _assemble(flight, p, [s0, s2, s3, s4, s5, s9], f, 0.0, ve9, noz={"9": s9})


def turbofan(flight, p):
    """Separate-exhaust two-spool: HPT drives the compressor, LPT drives the fan. Fan PR applies to core and bypass."""
    P0 = flight.P0
    s0 = _freestream(flight, p)
    s2 = _intake(p, s0, p.M2)
    s13, w_f = c.compressor(s2, p.pi_f, p.eta_f, p.M13, "13", "Fan exit", polytropic=_poly(p))
    s3, w_c = c.compressor(s13, p.pi_c, p.eta_c, p.M3, "3", "Compressor exit", polytropic=_poly(p))
    s4, f = c.burner(s3, p.Tt4, p.pi_b, p.eta_b, p.QR, p.gamma_t, p.R_t, p.M4)
    s45 = c.turbine(s4, w_c / ((1 + f) * p.eta_m_hpt), p.eta_hpt, p.M45, "4.5", "HPT exit", polytropic=_poly(p))
    s5 = c.turbine(s45, (1 + p.alpha) * w_f / ((1 + f) * p.eta_m_lpt), p.eta_lpt, p.M5, "5", "LPT exit", polytropic=_poly(p))
    s9 = _noz(p, s5, P0, "9", "Core nozzle exit")
    s19 = _noz(p, s13, P0, "19", "Bypass nozzle exit", fan=True)
    ve9, ve19 = c.exit_thrust_per_kg(s9, P0), c.exit_thrust_per_kg(s19, P0)
    return _assemble(flight, p, [s0, s2, s13, s3, s4, s45, s5, s9, s19], f, p.alpha, ve9, ve19,
                     noz={"9": s9, "19": s19})


def turboprop(flight, p):
    """Gas generator (compressor + HPT) plus a free power turbine driving the propeller through a gearbox."""
    P0 = flight.P0
    s0 = _freestream(flight, p)
    s2 = _intake(p, s0, p.M2)
    s3, w_c = c.compressor(s2, p.pi_c, p.eta_c, p.M3, "3", "Compressor exit", polytropic=_poly(p))
    s4, f = c.burner(s3, p.Tt4, p.pi_b, p.eta_b, p.QR, p.gamma_t, p.R_t, p.M4)
    s45 = c.turbine(s4, w_c / ((1 + f) * p.eta_m_hpt), p.eta_hpt, p.M45, "4.5", "HPT exit", polytropic=_poly(p))
    pi_n = p.pi_n if p.nozzle_mode == "pressure" else 1.0
    s5, w_pt = c.power_turbine(s45, p.phi, P0 / pi_n, p.eta_lpt, p.M5, "5", "Power turbine exit", polytropic=_poly(p))
    s9 = _noz(p, s5, P0, "9", "Core nozzle exit")
    ve9 = c.exit_thrust_per_kg(s9, P0)
    Wsh_c = (1 + f) * w_pt * p.eta_m_lpt          # shaft work per kg/s of core air
    return _assemble(flight, p, [s0, s2, s3, s4, s45, s5, s9], f, 0.0, ve9, Wsh_c=Wsh_c, noz={"9": s9})


def ramjet(flight, p):
    P0 = flight.P0
    warn = []
    if flight.M0 < 1.5:
        warn.append("Ramjet below about Mach 1.5 gives little ram compression; results are not meaningful.")
    s0 = _freestream(flight, p)
    s2 = _intake(p, s0, p.M2)
    s2 = c.Station("2", "Diffuser exit / combustor inlet", s2.Tt, s2.Pt, s2.M, s2.gamma, s2.R)
    s4, f = c.burner(s2, p.Tt4, p.pi_b, p.eta_b, p.QR, p.gamma_t, p.R_t, p.M4)
    s9 = _noz(p, s4, P0, "9", "Nozzle exit")
    ve9 = c.exit_thrust_per_kg(s9, P0)
    return _assemble(flight, p, [s0, s2, s4, s9], f, 0.0, ve9, warnings=warn, noz={"9": s9})


def scramjet(flight, p):
    """Heiser & Pratt style: KE-efficiency intake, supersonic combustor with fixed fuel-air ratio, CD nozzle."""
    P0 = flight.P0
    warn = []
    if flight.M0 < 5.0:
        warn.append("Scramjet below about Mach 5 is outside its useful range; treat results with caution.")
    s0 = _freestream(flight, p)
    s2 = c.scramjet_intake(s0, p.eta_ke_d, p.M_ci)
    s4 = c.burner_fixed_f(s2, p.f_fuel, p.pi_b, p.eta_b, p.QR, p.gamma_t, p.R_t)
    if s4.Tt > 2800:
        warn.append(f"Tt4 = {s4.Tt:.0f} K: dissociation is not modelled, so this is optimistic.")
    s9 = _noz(p, s4, P0, "9", "Nozzle exit", force_cd=True)
    ve9 = c.exit_thrust_per_kg(s9, P0)
    return _assemble(flight, p, [s0, s2, s4, s9], p.f_fuel, 0.0, ve9, warnings=warn, noz={"9": s9})


ENGINES = {"Turbojet": turbojet, "Turbofan": turbofan, "Turboprop": turboprop,
           "Ramjet": ramjet, "Scramjet": scramjet}
