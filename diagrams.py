"""Engine schematics as SVG, labelled for the selected engine.

engine_svg(engine, res, p, show_values=True) -> str   (res: engines.Result, p: engines.Params)

The drawing is schematic (not to scale). Station numbers follow SAE AS755; the values under each station
are the total temperature and pressure from the current cycle solution.
"""
W, H = 1000, 440
CY = 185          # engine centre-line y
FONT = "Helvetica, Arial, sans-serif"

# colours
C_COLD = "#cfe6fb"      # intake / ambient-temperature air
C_COMP = "url(#gComp)"  # compressed air
C_BYP = "#bddcf7"
C_BURN = "#ffb35c"
C_HOT = "url(#gHot)"
C_NOZ = "url(#gNoz)"
C_CASE = "#4b5563"
C_SHAFT = "#6b7280"
C_BLADE = "#1e3a5f"
C_BLADE_HOT = "#7c2d12"


# ------------------------------------------------------------------ geometry helpers
def pw(points):
    """Piecewise-linear function through (x, y) points (clamped outside)."""
    def f(x):
        if x <= points[0][0]:
            return points[0][1]
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if x <= x1:
                return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 > x0 else y1
        return points[-1][1]
    return f


def Z(x):
    return 0.0


def _xs(x0, x1, step=8.0):
    n = max(1, int((x1 - x0) / step))
    return [x0 + (x1 - x0) * i / n for i in range(n + 1)]


def _poly(pts, fill, stroke="none", sw=0.0, extra=""):
    d = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return f'<polygon points="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>'


def _line(x0, y0, x1, y1, color, width=1.5, dash=None, marker=None):
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    extra += f' marker-end="url(#{marker})"' if marker else ""
    return (f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round"{extra}/>')


def _text(x, y, s, size=12, weight="normal", anchor="middle", fill="#111827", halo=True, extra=""):
    st = "paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round;" if halo else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
            f'text-anchor="{anchor}" fill="{fill}" style="{st}" {extra}>{s}</text>')


class Layers:
    ORDER = ["back", "fill", "hub", "casing", "blades", "shaft", "front"]

    def __init__(self):
        self.d = {k: [] for k in self.ORDER}
        self.stations = {}      # name -> x
        self.labels = []        # (x, name, subtitle, row)   row: "top" / "bottom" / shaft labels
        self.notes = []         # (x, y, text, colour) free-standing annotations

    def __getitem__(self, k):
        return self.d[k]

    def svg(self):
        return "\n".join("\n".join(self.d[k]) for k in self.ORDER)


def region(L, x0, x1, R, r, fill, layer="fill", extra=""):
    """Annular region between inner radius r(x) and outer radius R(x), mirrored about the centre-line."""
    xs = _xs(x0, x1)
    for s in (-1, 1):
        pts = [(x, CY + s * R(x)) for x in xs] + [(x, CY + s * r(x)) for x in reversed(xs)]
        L[layer].append(_poly(pts, fill, extra=extra))


def casing(L, x0, x1, R, t=7):
    region(L, x0, x1, lambda x: R(x) + t, R, C_CASE, "casing")


def blades(L, xs, R, r, kind="rotor", color=C_BLADE, hub=10.0):
    for x in xs:
        for s in (-1, 1):
            lo, hi = max(r(x), hub), R(x) - 2
            if kind == "rotor":
                L["blades"].append(_line(x, CY + s * lo, x, CY + s * hi, color, 2.6))
            else:                       # stator vanes hang from the casing
                L["blades"].append(_line(x, CY + s * hi, x, CY + s * (hi - 0.5 * (hi - lo)), "#6b7280", 1.8))


def row(x0, x1, n):
    return [x0 + (x1 - x0) * (i + 0.5) / n for i in range(n)]


def fuel_arrow(L, x, R, label="fuel"):
    y0 = CY + R(x) + 38
    y1 = CY + R(x) + 9
    L["front"].append(_line(x, y0, x, y1, "#b45309", 2.4, marker="aFuel"))
    L["front"].append(_text(x, y0 + 14, label, 11, fill="#b45309"))


def flames(L, x0, x1, R):
    for x in row(x0 + 12, x1 - 10, 4):
        h = R(x)
        for s in (-1, 1):
            L["fill"].append(_poly([(x - 9, CY + s * (h - 4)), (x + 11, CY + s * (h * 0.45)), (x - 9, CY + s * 4)],
                                   "#ff7a1a", extra='opacity="0.55"'))


def cone(L, x0, x1, r):
    L["hub"].append(_poly([(x0, CY - r), (x1, CY), (x0, CY + r)], "#9ca3af", "#4b5563", 1))


def spinner(L, x0, x1, r):
    L["hub"].append(_poly([(x0, CY), (x1, CY - r), (x1, CY + r)], "#9ca3af", "#4b5563", 1))


def freestream(L, x_end=52):
    for dy in (-45, 0, 45):
        L["back"].append(_line(10, CY + dy, x_end, CY + dy, "#3b82f6", 2.2, marker="aAir"))


def exhaust(L, x, h):
    for dy in (-h * 0.5, 0, h * 0.5):
        L["back"].append(_line(x + 6, CY + dy, x + 60, CY + dy, "#dc2626", 2.2, marker="aHot"))
    L.notes.append((x + 34, CY - h * 0.5 - 12, "Exhaust", "#6b7280"))


def nozzle_sub(p, fan=False):
    if p.nozzle_type == "cd" and not fan:
        return f"conv–div, p9/p0 = {p.p9_ratio:g}"
    if p.nozzle_type == "cd" and fan:
        return f"conv–div, p19/p0 = {p.p19_ratio:g}"
    return "convergent"


def nozzle_loss(p, fan=False):
    if p.nozzle_mode == "pressure":
        return f"{'πfn' if fan else 'πn'} = {(p.pi_fn if fan else p.pi_n):g}"
    return f"{'ηfn' if fan else 'ηn'} = {(p.eta_fn if fan else p.eta_n):g}"


def intake_sub(p):
    return f"πd = {p.pi_d:g}" if p.intake_mode == "recovery" else f"ηd = {p.eta_d:g}"


# ------------------------------------------------------------------ engines
def _turbojet(L, p):
    st = L.stations
    st.update({"0": 60, "2": 200, "3": 420, "4": 560, "5": 680, "9": 830})
    Rin = pw([(90, 62), (200, 85)])
    Rcomp = pw([(200, 85), (420, 45)])
    Rburn = pw([(420, 45), (560, 56)])
    Rturb = pw([(560, 56), (680, 76)])
    Rnoz = pw([(680, 76), (830, 48)])
    freestream(L)
    region(L, 90, 200, Rin, Z, C_COLD)
    region(L, 200, 420, Rcomp, Z, C_COMP)
    region(L, 420, 560, Rburn, Z, C_BURN)
    region(L, 560, 680, Rturb, Z, C_HOT)
    region(L, 680, 830, Rnoz, Z, C_NOZ)
    for x0, x1, R in ((90, 200, Rin), (200, 420, Rcomp), (420, 560, Rburn), (560, 680, Rturb), (680, 830, Rnoz)):
        casing(L, x0, x1, R)
    flames(L, 420, 560, Rburn)
    spinner(L, 140, 200, 18)
    cone(L, 680, 780, 16)
    region(L, 200, 680, lambda x: 7, Z, C_SHAFT, "shaft")
    blades(L, row(210, 410, 7), Rcomp, Z)
    blades(L, [x + 12 for x in row(210, 410, 7)][:6], Rcomp, Z, "stator")
    blades(L, row(568, 674, 3), Rturb, Z, color=C_BLADE_HOT)
    fuel_arrow(L, 490, Rburn)
    exhaust(L, 830, 48)
    L.labels += [(145, "Intake", intake_sub(p), "top"),
                 (310, "Compressor", f"πc = {p.pi_c:g}, η = {p.eta_c:g}", "top"),
                 (490, "Combustor", f"Tt4 = {p.Tt4:.0f} K, ηb = {p.eta_b:g}", "top"),
                 (620, "Turbine", f"η = {p.eta_hpt:g}", "top"),
                 (770, "Nozzle", f"{nozzle_sub(p)}, {nozzle_loss(p)}", "top")]
    L.labels.append((440, "Shaft", "", "shaftlabel"))


def _turbofan(L, p):
    st = L.stations
    st.update({"0": 60, "2": 190, "13": 250, "3": 440, "4": 560, "4.5": 620, "5": 700, "19": 800, "9": 860})
    Rout = pw([(80, 90), (190, 105), (620, 105), (800, 88)])
    core = pw([(250, 62), (440, 34), (560, 42), (620, 54), (700, 70), (860, 46)])
    freestream(L)
    region(L, 80, 190, Rout, Z, C_COLD)                  # intake
    region(L, 190, 250, Rout, Z, C_COLD)                 # fan
    region(L, 250, 800, Rout, lambda x: core(x) + 7, C_BYP)           # bypass duct
    region(L, 250, 440, core, Z, C_COMP)
    region(L, 440, 560, core, Z, C_BURN)
    region(L, 560, 700, core, Z, C_HOT)
    region(L, 700, 860, core, Z, C_NOZ)
    casing(L, 80, 800, Rout)                              # nacelle
    casing(L, 250, 860, core)                             # core casing
    flames(L, 440, 560, core)
    spinner(L, 135, 190, 24)
    cone(L, 700, 800, 18)
    region(L, 270, 630, lambda x: 10, Z, "#9ca3af", "shaft")        # HP shaft
    region(L, 190, 700, lambda x: 3.5, Z, "#374151", "shaft")       # LP shaft
    blades(L, [203, 220, 237], lambda x: 105, lambda x: 24)         # fan
    blades(L, row(258, 432, 6), core, Z)
    blades(L, [x + 14 for x in row(258, 432, 6)][:5], core, Z, "stator")
    blades(L, row(566, 614, 2), core, Z, color=C_BLADE_HOT)
    blades(L, row(626, 694, 2), core, Z, color=C_BLADE_HOT)
    blades(L, [265, 280], lambda x: 105, lambda x: core(x) + 8, "stator")   # fan outlet guide vanes
    fuel_arrow(L, 500, core)
    for dy in (-1, 1):                                    # bypass exhaust arrows
        L["back"].append(_line(806, CY + dy * 74, 862, CY + dy * 74, "#2563eb", 2.2, marker="aAir"))
    exhaust(L, 860, 46)
    L.labels += [(135, "Intake", intake_sub(p), "top"),
                 (220, "Fan", f"πf={p.pi_f:g}, η={p.eta_f:g}", "top"),
                 (345, "Compressor", f"πc = {p.pi_c:g}, η = {p.eta_c:g}", "top"),
                 (500, "Combustor", f"Tt4 = {p.Tt4:.0f} K", "top"),
                 (590, "HPT", f"η = {p.eta_hpt:g}", "top"),
                 (660, "LPT", f"η = {p.eta_lpt:g}", "top"),
                 (780, "Core nozzle", f"{nozzle_sub(p)}", "top"),
                 (450, "Bypass duct", f"BPR α = {p.alpha:g}  ·  {nozzle_loss(p, True)}", "bottom"),
                 (820, "Bypass nozzle", nozzle_sub(p, True), "bottom"),
                 (470, "HP shaft", "", "shaftlabel"),
                 (230, "LP shaft", "", "shaftlabel2")]


def _turboprop(L, p):
    st = L.stations
    st.update({"0": 42, "2": 240, "3": 400, "4": 510, "4.5": 560, "5": 650, "9": 800})
    Rin = pw([(160, 55), (240, 68)])
    Rcomp = pw([(240, 68), (400, 38)])
    Rburn = pw([(400, 38), (510, 50)])
    Rhpt = pw([(510, 50), (560, 58)])
    Rpt = pw([(560, 58), (650, 78)])
    Rnoz = pw([(650, 78), (800, 52)])
    L["back"].append(_line(8, CY - 45, 38, CY - 45, "#3b82f6", 2.2, marker="aAir"))
    L["back"].append(_line(8, CY, 38, CY, "#3b82f6", 2.2, marker="aAir"))
    L["back"].append(_line(8, CY + 45, 38, CY + 45, "#3b82f6", 2.2, marker="aAir"))
    # propeller + gearbox
    for s in (-1, 1):
        L["front"].append(f'<ellipse cx="62" cy="{CY + s * 62}" rx="7" ry="52" fill="#78716c" stroke="#44403c" stroke-width="1"/>')
    L["front"].append(f'<ellipse cx="62" cy="{CY}" rx="12" ry="20" fill="#a8a29e" stroke="#44403c" stroke-width="1"/>')
    L["front"].append(f'<rect x="96" y="{CY - 34}" width="56" height="68" rx="6" fill="#d6d3d1" stroke="#44403c" stroke-width="1.5"/>')
    L["front"].append(_text(124, CY + 4, "GB", 13, "bold", fill="#44403c", halo=False))
    region(L, 160, 240, Rin, Z, C_COLD)
    region(L, 240, 400, Rcomp, Z, C_COMP)
    region(L, 400, 510, Rburn, Z, C_BURN)
    region(L, 510, 560, Rhpt, Z, C_HOT)
    region(L, 560, 650, Rpt, Z, C_HOT)
    region(L, 650, 800, Rnoz, Z, C_NOZ)
    for x0, x1, R in ((160, 240, Rin), (240, 400, Rcomp), (400, 510, Rburn), (510, 560, Rhpt),
                      (560, 650, Rpt), (650, 800, Rnoz)):
        casing(L, x0, x1, R)
    flames(L, 400, 510, Rburn)
    cone(L, 650, 740, 16)
    region(L, 240, 560, lambda x: 9, Z, "#9ca3af", "shaft")          # gas-generator shaft
    L["shaft"].append(_line(152, CY, 650, CY, "#374151", 5))           # power shaft to gearbox
    L["shaft"].append(_line(62, CY, 96, CY, "#374151", 5))             # propeller shaft
    blades(L, row(246, 394, 5), Rcomp, Z)
    blades(L, [x + 14 for x in row(246, 394, 5)][:4], Rcomp, Z, "stator")
    blades(L, [530, 546], Rhpt, Z, color=C_BLADE_HOT)
    blades(L, row(568, 644, 3), Rpt, Z, color=C_BLADE_HOT)
    fuel_arrow(L, 455, Rburn)
    exhaust(L, 800, 52)
    L.labels += [(62, "Propeller", f"ηprop = {p.eta_prop:g}", "top"),
                 (124, "Gearbox", f"ηgb = {p.eta_gb:g}", "bottom"),
                 (200, "Intake", intake_sub(p), "top"),
                 (320, "Compressor", f"πc = {p.pi_c:g}, η = {p.eta_c:g}", "top"),
                 (455, "Combustor", f"Tt4 = {p.Tt4:.0f} K", "top"),
                 (535, "HPT", f"η = {p.eta_hpt:g}", "bottom"),
                 (605, "Power turbine", f"φ = {p.phi:g}, η = {p.eta_lpt:g}", "top"),
                 (725, "Nozzle", f"{nozzle_sub(p)}", "top"),
                 (330, "Gas-gen. shaft", "", "shaftlabel"),
                 (200, "Power shaft", "", "shaftlabel2")]


def _ramjet(L, p):
    st = L.stations
    st.update({"0": 60, "2": 340, "4": 600, "9": 860})
    Rcowl = pw([(110, 72), (220, 54), (340, 80), (600, 82), (720, 50), (860, 72)])
    body = pw([(70, 0), (210, 38), (340, 44), (600, 44), (700, 0)])
    freestream(L)
    region(L, 110, 340, Rcowl, body, C_COLD)                       # supersonic + subsonic diffuser
    region(L, 340, 600, Rcowl, body, C_BURN)                       # combustor
    region(L, 600, 720, Rcowl, body, C_HOT)
    region(L, 720, 860, Rcowl, Z, C_NOZ)
    region(L, 600, 700, Rcowl, body, C_HOT)
    casing(L, 110, 860, Rcowl)
    region(L, 70, 700, body, Z, "#9ca3af", "hub")
    # shock waves from the spike tip to the cowl lip
    for s in (-1, 1):
        L["front"].append(_line(70, CY, 110, CY + s * 72, "#7c3aed", 1.6, dash="5,4"))
    # flame holders and fuel injection
    for s in (-1, 1):
        L["blades"].append(_poly([(385, CY + s * 44), (400, CY + s * 56), (385, CY + s * 68)], "#4b5563"))
        for x in (352, 378):
            L["front"].append(_line(x, CY + s * (Rcowl(x) + 30), x, CY + s * (Rcowl(x) + 8), "#b45309", 2, marker="aFuel"))
    L["front"].append(_text(365, CY + Rcowl(365) + 44, "fuel", 11, fill="#b45309"))
    flames(L, 410, 590, lambda x: 70)
    exhaust(L, 860, 72)
    L.notes.append((96, CY - 90, "Shock system", "#7c3aed"))
    L.labels += [(225, "Diffuser", f"{intake_sub(p)}", "top"),
                 (470, "Combustor", f"Tt4 = {p.Tt4:.0f} K, πb = {p.pi_b:g}", "top"),
                 (790, "Nozzle", f"{nozzle_sub(p)}", "top"),
                 (150, "Centre-body (spike)", "", "shaftlabel")]


def _scramjet(L, p):
    st = L.stations
    st.update({"0": 60, "2": 330, "4": 600, "9": 880})
    top = [(260, 130), (330, 130), (600, 118), (880, 70)]
    bot = [(260, 222), (330, 214), (400, 214), (600, 226), (880, 300)]
    ramp = [(80, 250), (170, 238), (260, 222)]
    for dy in (-60, -20, 20):
        L["back"].append(_line(10, 150 + dy + 60, 52, 150 + dy + 60, "#3b82f6", 2.2, marker="aAir"))
    ch = top + list(reversed(bot))
    L["fill"].append(_poly(ch, C_COLD))
    # combustor + nozzle colouring
    L["fill"].append(_poly([(400, 130 - 4), (600, 118), (600, 226), (400, 214)], C_BURN, extra='opacity="0.9"'))
    L["fill"].append(_poly([(600, 118), (880, 70), (880, 300), (600, 226)], C_NOZ))
    # solid body (underside) and cowl
    L["casing"].append(_poly(ramp + bot[1:] + [(880, 322), (80, 322)], "#6b7280", "#374151", 1.5))
    L["casing"].append(_poly([top[0], top[1], top[2], top[3], (880, 56), (600, 104), (330, 116), (260, 116)],
                             "#6b7280", "#374151", 1.5))
    # oblique shocks
    L["front"].append(_line(80, 250, 262, 132, "#7c3aed", 1.6, dash="5,4"))
    L["front"].append(_line(170, 238, 300, 131, "#7c3aed", 1.6, dash="5,4"))
    L["front"].append(_text(150, 182, "shocks", 11, fill="#7c3aed"))
    # fuel injectors + flame
    for x in (415, 440):
        L["front"].append(_line(x, 262, x, 218, "#b45309", 2.2, marker="aFuel"))
    L["front"].append(_text(428, 278, "fuel", 11, fill="#b45309"))
    for x in (440, 490, 540, 585):
        L["fill"].append(_poly([(x - 14, 218), (x + 12, 186), (x - 14, 160)], "#ff7a1a", extra='opacity="0.5"'))
    for dy in (-70, 0, 70):
        L["back"].append(_line(886, 185 + dy, 940, 185 + dy, "#dc2626", 2.2, marker="aHot"))
    L.notes.append((912, 106, "Exhaust", "#6b7280"))
    L.labels += [(180, "Forebody + intake", f"ηKE = {p.eta_ke_d:g}", "top"),
                 (365, "Isolator", f"M2 = {p.M_ci:g}", "top"),
                 (500, "Combustor", f"f = {p.f_fuel:.4f}, πb = {p.pi_b:g}", "top"),
                 (740, "Nozzle", f"expansion, {nozzle_loss(p)}", "top")]


_BUILDERS = {"Turbojet": _turbojet, "Turbofan": _turbofan, "Turboprop": _turboprop,
             "Ramjet": _ramjet, "Scramjet": _scramjet}

DEFS = f"""
<defs>
 <linearGradient id="gComp" x1="0" x2="1"><stop offset="0" stop-color="#cfe6fb"/><stop offset="1" stop-color="#6aa8e6"/></linearGradient>
 <linearGradient id="gHot" x1="0" x2="1"><stop offset="0" stop-color="#ff8f5a"/><stop offset="1" stop-color="#f5b896"/></linearGradient>
 <linearGradient id="gNoz" x1="0" x2="1"><stop offset="0" stop-color="#f5b896"/><stop offset="1" stop-color="#fde6d8"/></linearGradient>
 <marker id="aAir" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#3b82f6"/></marker>
 <marker id="aHot" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#dc2626"/></marker>
 <marker id="aFuel" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#b45309"/></marker>
</defs>"""


def _bottom_extent(engine):
    return {"Turbojet": 76, "Turbofan": 112, "Turboprop": 78, "Ramjet": 82, "Scramjet": 140}[engine]


def engine_svg(engine, res, p, show_values=True):
    L = Layers()
    _BUILDERS[engine](L, p)
    sd = {s.name: s for s in res.stations}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" height="100%" '
           f'preserveAspectRatio="xMidYMid meet">',
           DEFS, f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="10" fill="#ffffff" stroke="#d1d5db"/>',
           L.svg()]

    # component labels
    low_y = CY + _bottom_extent(engine) + 26
    for x, name, sub, where in L.labels:
        if where == "top":
            out.append(_text(x, 46, name, 13, "bold"))
            if sub:
                out.append(_text(x, 60, sub, 10.5, fill="#4b5563"))
        elif where == "bottom":
            y = low_y if engine != "Turboprop" else CY + 78 + 24
            out.append(_text(x, y, name, 13, "bold"))
            if sub:
                out.append(_text(x, y + 14, sub, 10.5, fill="#4b5563"))
        elif where in ("shaftlabel", "shaftlabel2"):
            dy = 3.5 if where == "shaftlabel" else -12
            out.append(_text(x, CY + dy + (0 if where == "shaftlabel" else 0), name, 10, "bold",
                             fill="#f9fafb" if where == "shaftlabel" else "#111827", halo=False,
                             extra=""))

    for x, y, s_, col in L.notes:
        out.append(_text(x, y, s_, 11, fill=col))

    # station markers and values
    val_y = H - 62
    if show_values:
        out.append(_text(6, val_y, "Tt", 11, "bold", "start", "#6b7280", False))
        out.append(_text(6, val_y + 16, "Pt", 11, "bold", "start", "#6b7280", False))
    for name, x in L.stations.items():
        s = sd.get(name)
        tip = f"Station {name}" + (f": {s.label}" if s else "")
        out.append(_line(x, 32, x, val_y - 16, "#9ca3af", 1, dash="3,4"))
        out.append(f'<g><title>{tip}</title><circle cx="{x}" cy="18" r="12" fill="#111827"/>'
                   f'<text x="{x}" y="22" font-family="{FONT}" font-size="11" font-weight="bold" fill="#fff" '
                   f'text-anchor="middle">{name}</text></g>')
        if show_values and s:
            out.append(_text(x, val_y, f"{s.Tt:.0f} K", 11, "normal", "middle", "#111827", True))
            out.append(_text(x, val_y + 16, f"{s.Pt/1e3:.0f} kPa" if s.Pt >= 1e4 else f"{s.Pt/1e3:.1f} kPa",
                             11, "normal", "middle", "#111827", True))

    # legend
    ly = H - 16
    items = [("#cfe6fb", "ambient / cold air"), ("#6aa8e6", "compressed air"), ("#ffb35c", "combustion"),
             ("#f5b896", "hot gas"), ("#6b7280", "shaft / body")]
    x = 150
    for col, lab in items:
        out.append(f'<rect x="{x}" y="{ly-9}" width="14" height="10" fill="{col}" stroke="#6b7280" stroke-width="0.6"/>')
        out.append(_text(x + 19, ly, lab, 10.5, anchor="start", fill="#374151", halo=False))
        x += 150
    out.append(_text(W - 8, H - 16, "schematic, not to scale", 10, anchor="end", fill="#9ca3af", halo=False))
    out.append("</svg>")
    return "\n".join(out)
