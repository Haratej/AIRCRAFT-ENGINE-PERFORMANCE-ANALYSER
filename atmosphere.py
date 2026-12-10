"""International Standard Atmosphere (ISA), 0-32 km, closed form."""
import math

G0 = 9.80665
R = 287.053
GAMMA = 1.4

# (base altitude [m], lapse rate [K/m]); last row only marks the top of the model
_LAYERS = [(0.0, -0.0065), (11000.0, 0.0), (20000.0, 0.0010), (32000.0, None)]


def isa(h):
    """Return (T [K], P [Pa], rho [kg/m^3], a [m/s]) at geometric altitude h [m]."""
    if not 0.0 <= h <= 32000.0:
        raise ValueError("Altitude must be between 0 and 32,000 m for this ISA model.")
    T_b, P_b = 288.15, 101325.0
    T, P = T_b, P_b
    for i in range(len(_LAYERS) - 1):
        h_b, L = _LAYERS[i]
        h_top = _LAYERS[i + 1][0]
        dh = min(h, h_top) - h_b
        if L == 0.0:
            T = T_b
            P = P_b * math.exp(-G0 * dh / (R * T_b))
        else:
            T = T_b + L * dh
            P = P_b * (T / T_b) ** (-G0 / (L * R))
        if h <= h_top:
            break
        T_b, P_b = T, P
    return T, P, P / (R * T), math.sqrt(GAMMA * R * T)


def altitude_from_pressure(P0):
    """Pressure altitude [m] for a given ambient pressure [Pa] (inverse of isa(), by bisection)."""
    lo, hi = 0.0, 32000.0
    if P0 >= isa(lo)[1]:
        return lo
    if P0 <= isa(hi)[1]:
        return hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if isa(mid)[1] > P0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)
