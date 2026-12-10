"""Automatic engine selection from flight Mach number and altitude.

The rules follow the usual textbook operating envelopes (e.g. Mattingly, Hill & Peterson, Heiser & Pratt):
propeller engines at low subsonic speed, turbofans for subsonic/transonic cruise, turbojets through low
supersonic, ramjets for roughly M3-5.5, scramjets above that. Altitude limits the propeller (efficiency and
ceiling) and turbofan regimes and keeps scramjets at altitudes where dynamic pressure and heating are workable.
"""
from dataclasses import dataclass, field

# (engine, Mach low, Mach high, altitude low [km], altitude high [km]); the first matching row wins.
REGIONS = [
    ("Turboprop", 0.0, 0.65, 0.0, 11.0),
    ("Turbofan", 0.0, 1.30, 0.0, 20.0),
    ("Turbojet", 0.0, 3.00, 0.0, 32.0),
    ("Ramjet", 3.0, 5.50, 0.0, 32.0),
    ("Scramjet", 5.5, 12.0, 15.0, 32.0),
    ("Ramjet", 5.5, 7.00, 0.0, 15.0),      # low-altitude hypersonic: beyond the usual ramjet range
]

WHY = {
    "Turboprop": "Below about Mach 0.65 and 11 km a propeller is the most fuel-efficient way to turn shaft "
                 "power into thrust, because it accelerates a large mass of air by a small amount.",
    "Turbofan": "From about Mach 0.65 to 1.3 (up to ~20 km) a bypass fan keeps propulsive efficiency high "
                "without the propeller tip-speed limit, which is why it dominates subsonic and transonic flight.",
    "Turbojet": "Up to about Mach 3 the exhaust velocity has to exceed the flight speed by a useful margin, "
                "which favours the high jet velocity of a pure turbojet over a high-bypass fan.",
    "Ramjet": "Between about Mach 3 and 5.5 ram compression does the work of the compressor, so a ramjet is "
              "simpler and avoids the turbine temperature limit that caps the turbojet.",
    "Scramjet": "Above about Mach 5.5 decelerating the flow to subsonic speed costs too much pressure and "
                "temperature, so combustion is done in supersonic flow.",
}

ENGINE_ORDER = ["Turboprop", "Turbofan", "Turbojet", "Ramjet", "Scramjet"]


@dataclass
class Selection:
    engine: str
    reason: str
    warnings: list = field(default_factory=list)


def select_engine(mach, alt_km):
    warnings = []
    for eng, m_lo, m_hi, h_lo, h_hi in REGIONS:
        if m_lo <= mach < m_hi and h_lo <= alt_km <= h_hi:
            engine = eng
            break
    else:                                   # outside every region: fall back on Mach alone
        engine = "Scramjet" if mach >= 5.5 else "Turbojet"
        warnings.append("This Mach/altitude combination is outside the usual envelopes; "
                        f"{engine} is the closest match.")
    reason = WHY[engine]

    if engine == "Ramjet" and mach >= 5.5:
        warnings.append("Mach above 5.5 at low altitude is beyond the normal ramjet range (very high stagnation "
                        "temperature and dynamic pressure); a scramjet would normally fly higher.")
    if engine == "Scramjet" and alt_km < 15.0:
        warnings.append("A scramjet at this low altitude would face very high dynamic pressure and heating.")
    if engine == "Scramjet" and mach > 10.0:
        warnings.append("Above Mach 10 dissociation and real-gas effects, which this model ignores, dominate.")
    if mach < 0.05:
        warnings.append("At (nearly) zero flight speed the propulsive efficiency is zero by definition, and "
                        "propeller thrust is not modelled.")
    if engine == "Turboprop" and mach < 0.1:
        warnings.append("Static / very low speed turboprop thrust is not modelled.")
    return Selection(engine, reason, warnings)


def region_grid(m_max=10.0, h_max=32.0, dm=0.05, dh=0.5):
    """Selected engine on a Mach-altitude grid: (mach list, altitude list, 2-D list of engine names)."""
    ms = [i * dm for i in range(int(round(m_max / dm)) + 1)]
    hs = [j * dh for j in range(int(round(h_max / dh)) + 1)]
    return ms, hs, [[select_engine(m, h).engine for m in ms] for h in hs]


REGIME = {
    "Turboprop": "M < 0.65, up to 11 km",
    "Turbofan": "M 0.65–1.3 up to 20 km (and M < 0.65 between 11 and 20 km)",
    "Turbojet": "M 1.3–3.0, or M < 1.3 above 20 km",
    "Ramjet": "M 3.0–5.5 (to M 7 below 15 km, with a warning)",
    "Scramjet": "M > 5.5, 15 km and above",
}
