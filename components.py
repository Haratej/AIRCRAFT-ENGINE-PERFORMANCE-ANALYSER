"""Component models. Each is a pure function: Station in -> Station out.

All specific quantities are per kg/s of the gas passing through that component.
Static properties are derived from total properties and the station Mach number.
"""
import math
from dataclasses import dataclass

R_DEFAULT = 287.0
G0 = 9.80665


def cp_of(gamma, R=R_DEFAULT):
    return gamma * R / (gamma - 1.0)


@dataclass(frozen=True)
class Station:
    name: str      # SAE AS755 station number, e.g. "3"
    label: str
    Tt: float      # total temperature [K]
    Pt: float      # total pressure [Pa]
    M: float
    gamma: float
    R: float = R_DEFAULT

    @property
    def cp(self):
        return cp_of(self.gamma, self.R)

    @property
    def _tau(self):                      # Tt / T
        return 1.0 + 0.5 * (self.gamma - 1.0) * self.M ** 2

    @property
    def T(self):
        return self.Tt / self._tau

    @property
    def P(self):
        return self.Pt / self._tau ** (self.gamma / (self.gamma - 1.0))

    @property
    def V(self):
        return self.M * math.sqrt(self.gamma * self.R * self.T)


# ------------------------------------------------------------------ intake
def freestream(T0, P0, M0, gamma, R):
    tau = 1.0 + 0.5 * (gamma - 1.0) * M0 ** 2
    return Station("0", "Ambient (freestream)", T0 * tau, P0 * tau ** (gamma / (gamma - 1.0)), M0, gamma, R)


def inlet(s_in, M_out, pi_d=0.98, eta_d=None, name="2", label="Intake exit / compressor face"):
    """Subsonic/supersonic diffuser.

    eta_d given  -> adiabatic efficiency: (Pt2/P0) = (1 + eta_d (g-1)/2 M0^2)^(g/(g-1))
    eta_d None   -> total-pressure recovery pi_d, times MIL-E-5007D shock loss above M1.
    """
    g, M0 = s_in.gamma, s_in.M
    if eta_d is not None:
        a = 0.5 * (g - 1.0) * M0 ** 2
        pi = ((1.0 + eta_d * a) / (1.0 + a)) ** (g / (g - 1.0))
    else:
        pi = pi_d * (1.0 if M0 <= 1.0 else max(1.0 - 0.075 * (M0 - 1.0) ** 1.35, 0.05))
    return Station(name, label, s_in.Tt, s_in.Pt * pi, M_out, g, s_in.R)


def scramjet_intake(s_in, eta_ke, M_out, name="2", label="Intake exit / combustor inlet"):
    """Kinetic-energy-efficiency intake (Heiser & Pratt).

    eta_KE = (Tt0 - T2') / (Tt0 - T0), where T2' is the exit state expanded isentropically to P0.
    """
    g = s_in.gamma
    T0, P0 = s_in.T, s_in.P
    if M_out >= s_in.M:
        raise ValueError("Combustor inlet Mach must be below the flight Mach number.")
    T2 = s_in.Tt / (1.0 + 0.5 * (g - 1.0) * M_out ** 2)
    T2s = s_in.Tt - eta_ke * (s_in.Tt - T0)
    if T2s >= T2:
        raise ValueError("Intake KE efficiency is too low for this combustor inlet Mach "
                         "(static pressure would fall below ambient).")
    P2 = P0 * (T2 / T2s) ** (g / (g - 1.0))
    Pt2 = P2 * (s_in.Tt / T2) ** (g / (g - 1.0))
    return Station(name, label, s_in.Tt, Pt2, M_out, g, s_in.R)


# ------------------------------------------------------------- turbomachinery
def compressor(s_in, pi, eta, M_out, name, label, polytropic=False):
    """eta is isentropic, or polytropic (small-stage) when polytropic=True.
    Returns (station, specific work [J/kg])."""
    g = s_in.gamma
    if polytropic:
        tau = pi ** ((g - 1.0) / (g * eta))
    else:
        tau = 1.0 + (pi ** ((g - 1.0) / g) - 1.0) / eta
    Tt_out = s_in.Tt * tau
    return Station(name, label, Tt_out, s_in.Pt * pi, M_out, g, s_in.R), s_in.cp * (Tt_out - s_in.Tt)


def turbine(s_in, work_per_kg, eta_t, M_out, name="5", label="Turbine exit", polytropic=False):
    """Extract `work_per_kg` [J per kg of hot gas]."""
    Tt_out = s_in.Tt - work_per_kg / s_in.cp
    if Tt_out <= 0.3 * s_in.Tt:
        raise ValueError(f"Turbine work demand is too high (station {name} temperature collapses). "
                         "Lower the pressure ratio / bypass ratio or raise Tt4.")
    g = s_in.gamma
    if polytropic:
        Pt_out = s_in.Pt * (Tt_out / s_in.Tt) ** (g / ((g - 1.0) * eta_t))
    else:
        base = 1.0 - (1.0 - Tt_out / s_in.Tt) / eta_t
        if base <= 0.0:
            raise ValueError("Turbine efficiency too low for the required work.")
        Pt_out = s_in.Pt * base ** (g / (g - 1.0))
    return Station(name, label, Tt_out, Pt_out, M_out, g, s_in.R)


def power_turbine(s_in, phi, P_end, eta, M_out, name="5", label="Power turbine exit", polytropic=False):
    """Turboprop power turbine. It takes the fraction `phi` of the ideal (isentropic) enthalpy
    drop available between s_in and P_end. Returns (station, actual work [J/kg hot gas])."""
    g = s_in.gamma
    if P_end >= s_in.Pt:
        raise ValueError("No expansion left after the gas-generator turbine: raise Tt4 or πc, or lower the nozzle losses.")
    tau_s = 1.0 - phi * (1.0 - (P_end / s_in.Pt) ** ((g - 1.0) / g))
    Tt_out = s_in.Tt * (tau_s ** eta if polytropic else 1.0 - eta * (1.0 - tau_s))
    out = Station(name, label, Tt_out, s_in.Pt * tau_s ** (g / (g - 1.0)), M_out, g, s_in.R)
    return out, s_in.cp * (s_in.Tt - Tt_out)


# ------------------------------------------------------------------ burners
def burner(s_in, Tt4, pi_b, eta_b, QR, gamma_t, R_t, M_out):
    """Specified Tt4 -> fuel-air ratio. Returns (station, f)."""
    cp_c, cp_t = s_in.cp, (gamma_t * R_t / (gamma_t - 1.0))
    if Tt4 <= s_in.Tt:
        raise ValueError(f"Tt4 ({Tt4:.0f} K) must exceed the combustor inlet Tt ({s_in.Tt:.0f} K): "
                         "lower the pressure ratio or raise Tt4.")
    den = eta_b * QR - cp_t * Tt4
    if den <= 0:
        raise ValueError("Tt4 is above what this fuel and burner efficiency can reach.")
    f = (cp_t * Tt4 - cp_c * s_in.Tt) / den
    return Station("4", "Combustor exit / turbine inlet", Tt4, s_in.Pt * pi_b, M_out, gamma_t, R_t), f


def _rayleigh_tt(M, g):
    return (g + 1.0) * M * M * (2.0 + (g - 1.0) * M * M) / (1.0 + g * M * M) ** 2


def burner_fixed_f(s_in, f, pi_b, eta_b, QR, gamma_t, R_t):
    """Supersonic combustor with specified fuel-air ratio. Tt4 follows from the energy balance and the
    exit Mach number from constant-area Rayleigh flow (supersonic branch). Returns the station."""
    if s_in.M <= 1.0:
        raise ValueError("Scramjet combustor inlet must be supersonic (M > 1).")
    cp_t = gamma_t * R_t / (gamma_t - 1.0)
    Tt4 = (s_in.cp * s_in.Tt + eta_b * f * QR) / ((1.0 + f) * cp_t)
    target = _rayleigh_tt(s_in.M, gamma_t) * Tt4 / s_in.Tt
    if target >= 1.0:
        raise ValueError("Thermal choking: too much heat addition for this combustor inlet Mach. "
                         "Lower the fuel-air ratio or raise the combustor inlet Mach.")
    lo, hi = 1.0, s_in.M
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _rayleigh_tt(mid, gamma_t) > target:
            lo = mid
        else:
            hi = mid
    return Station("4", "Combustor exit", Tt4, s_in.Pt * pi_b, 0.5 * (lo + hi), gamma_t, R_t)


# ------------------------------------------------------------------- nozzle
def nozzle(s_in, P0, name, label, pi_n=1.0, eta_n=1.0, p9_ratio=None):
    """Nozzle with total-pressure ratio pi_n and adiabatic efficiency eta_n.

    p9_ratio None -> convergent, choked when the pressure ratio allows.
    p9_ratio given -> convergent-divergent expanding to p9 = p9_ratio * P0.
    Losses from eta_n are folded into an equivalent exit total pressure so the static state stays consistent.
    """
    g, Tt = s_in.gamma, s_in.Tt
    Pt = s_in.Pt * pi_n
    if p9_ratio is None:
        crit = ((g + 1.0) / 2.0) ** (g / (g - 1.0))
        P9 = P0 if Pt / P0 < crit else Pt / crit
    else:
        P9 = p9_ratio * P0
    if P9 >= Pt:
        raise ValueError(f"Nozzle ({name}) has no pressure ratio left to expand through: no thrust at this condition.")
    T9s = Tt * (P9 / Pt) ** ((g - 1.0) / g)
    T9 = Tt - eta_n * (Tt - T9s)
    M9 = math.sqrt(2.0 / (g - 1.0) * (Tt / T9 - 1.0))
    Pt_eq = P9 * (Tt / T9) ** (g / (g - 1.0))
    return Station(name, label, Tt, Pt_eq, M9, g, s_in.R)


def exit_thrust_per_kg(s_exit, P0):
    """Effective exhaust velocity: V + (Pe - P0)/(rho_e V)  [N s per kg/s]."""
    rho = s_exit.P / (s_exit.R * s_exit.T)
    return s_exit.V + (s_exit.P - P0) / (rho * s_exit.V)


def exit_area_per_kg(s_exit):
    """Nozzle exit area per kg/s of gas [m^2 per kg/s]."""
    return s_exit.R * s_exit.T / (s_exit.P * s_exit.V)
