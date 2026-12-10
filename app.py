"""Gas-turbine / air-breathing engine cycle explorer.   Run:  streamlit run app.py"""
from dataclasses import replace

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import diagrams
import efficiency as ef
import sweeps as sw
from atmosphere import altitude_from_pressure
from selector import ENGINE_ORDER, REGIME, WHY, region_grid, select_engine
from engines import ENGINES, FUELS, Params, make_flight

st.set_page_config(page_title="Engine Cycle Explorer", layout="wide")
st.title("Air-breathing engine cycle explorer")
st.caption("Design-point parametric cycle analysis. Set the flight condition and the program selects the engine "
           "(turboprop, turbofan, turbojet, ramjet or scramjet) from the Mach number and altitude.")


def show_plot(fig):
    try:
        st.plotly_chart(fig, width="stretch")
    except TypeError:                      # older Streamlit versions
        st.plotly_chart(fig, use_container_width=True)


def show_table(df):
    try:
        st.dataframe(df, hide_index=True, width="stretch")
    except TypeError:
        st.dataframe(df, hide_index=True, use_container_width=True)


# ====================================================================== sidebar
sb = st.sidebar
d = Params()
kw = {}


def sl(label, key, lo, hi, step, w=sb):
    kw[key] = w.slider(label, float(lo), float(hi), float(getattr(d, key)), float(step), key=f"{engine}_{key}")


sb.subheader("Flight condition")
amb = sb.radio("Ambient conditions", ["Altitude (ISA)", "Ambient T and P"], horizontal=True)
if amb.startswith("Altitude"):
    base = dict(altitude_m=sb.slider("Altitude [km]", 0.0, 32.0, 11.0, 0.5, key="alt_km") * 1000.0)
else:
    T0 = sb.number_input("Ambient temperature T0 [K]", 150.0, 330.0, 216.65, 0.5)
    P0k = sb.number_input("Ambient pressure P0 [kPa]", 0.5, 110.0, 22.63, 0.1)
    base = dict(T0=T0, P0=P0k * 1e3)
speed_mode = sb.radio("Flight speed as", ["Mach", "m/s"], horizontal=True)
if speed_mode == "Mach":
    flight = make_flight(mach=sb.slider("Flight Mach number", 0.0, 10.0, 0.8, 0.05, key="M0_in"), **base)
else:
    flight = make_flight(speed=sb.slider("Flight speed [m/s]", 0.0, 3200.0, 240.0, 5.0, key="V0_in"), **base)
sb.caption(f"T0 = {flight.T0:.1f} K, P0 = {flight.P0/1e3:.2f} kPa, a0 = {flight.a0:.1f} m/s, "
           f"M0 = {flight.M0:.2f}, V0 = {flight.V0:.0f} m/s")

# ---- automatic engine selection from Mach number and altitude
alt_sel_km = (base["altitude_m"] if "altitude_m" in base else altitude_from_pressure(base["P0"])) / 1000.0
sel = select_engine(flight.M0, alt_sel_km)
engine = sel.engine
with sb.expander("Engine selection"):
    manual = st.checkbox("Choose the engine manually instead", value=False, key="manual_engine")
    if manual:
        engine = st.radio("Engine type", ENGINE_ORDER, index=ENGINE_ORDER.index(sel.engine), key="manual_engine_choice")
sb.success(f"Engine: **{engine}**" + (" (manual)" if manual else " (selected automatically)"))

HYPER = engine in ("Ramjet", "Scramjet")
ENGINE_DEFAULTS = {"Ramjet": {"Tt4": 2200.0, "pi_b": 0.92}, "Scramjet": {"pi_b": 0.85}}
d = replace(Params(), **ENGINE_DEFAULTS.get(engine, {}))

kw["mdot0"] = sb.number_input("Total inlet air mass flow [kg/s]", 0.5, 3000.0,
                              10.0 if engine == "Turboprop" else 100.0, 5.0, key=f"mdot_{engine}")
kw["fuel"] = sb.selectbox("Fuel", list(FUELS), index=1 if engine == "Scramjet" else 0, key=f"fuel_{engine}")

with sb.expander("Gas properties"):
    kw["gamma_c"] = st.number_input("Cold section γ", 1.2, 1.5, d.gamma_c, 0.01)
    kw["R_c"] = st.number_input("Cold section R [J/(kg·K)]", 250.0, 450.0, d.R_c, 1.0)
    kw["gamma_t"] = st.number_input("Hot section γ", 1.2, 1.5, d.gamma_t, 0.01)
    kw["R_t"] = st.number_input("Hot section R [J/(kg·K)]", 250.0, 450.0, d.R_t, 1.0)

# ---- intake
sb.subheader("Intake")
if engine == "Scramjet":
    sl("Intake kinetic-energy efficiency ηKE", "eta_ke_d", 0.70, 0.98, 0.005)
    sl("Combustor inlet Mach", "M_ci", 1.5, 5.0, 0.1)
else:
    im = sb.radio("Intake loss given as", ["Total-pressure recovery πd", "Adiabatic efficiency ηd"], horizontal=False)
    if im.startswith("Total"):
        kw["intake_mode"] = "recovery"
        sl("Total-pressure recovery πd", "pi_d", 0.80, 1.0, 0.005)
    else:
        kw["intake_mode"] = "efficiency"
        sl("Intake adiabatic efficiency ηd", "eta_d", 0.80, 1.0, 0.005)

# ---- turbomachinery
sfx = ""
if engine in ("Turbojet", "Turbofan", "Turboprop"):
    sb.subheader("Component efficiency basis")
    basis = sb.radio("Compressor / fan / turbine efficiencies are", ["Polytropic (small-stage)", "Isentropic"],
                     key="eff_basis_radio")
    kw["eff_basis"] = "polytropic" if basis.startswith("Poly") else "isentropic"
    sfx = " (polytropic)" if kw["eff_basis"] == "polytropic" else " (isentropic)"
    sb.caption("Polytropic: isentropic efficiency falls as pressure ratio rises. Isentropic: held fixed.")
    sb.subheader("Compression")
    if engine == "Turbofan":
        sl("Fan pressure ratio πf", "pi_f", 1.1, 2.5, 0.05)
        sl("Fan efficiency ηf" + sfx, "eta_f", 0.70, 0.95, 0.005)
        sl("Bypass ratio α", "alpha", 0.0, 12.0, 0.5)
    sl("Compressor pressure ratio πc", "pi_c", 2.0, 40.0, 0.5)
    sl("Compressor efficiency ηc" + sfx, "eta_c", 0.70, 0.95, 0.005)

# ---- combustor
sb.subheader("Combustor")
if engine == "Scramjet":
    sl("Fuel-air ratio f  (Tt4 is an output)", "f_fuel", 0.002, 0.030, 0.001)
else:
    sl("Maximum cycle temperature Tt4 [K]", "Tt4", 1000, 2600 if HYPER else 2100, 10)
sl("Combustor efficiency ηb", "eta_b", 0.90, 1.0, 0.005)
sl("Combustor pressure ratio πb", "pi_b", 0.70, 1.0, 0.005)

# ---- turbines
if engine in ("Turbojet", "Turbofan", "Turboprop"):
    sb.subheader("Turbines")
    sl(("Turbine (HPT) efficiency ηt" if engine == "Turbojet" else "HPT efficiency") + sfx, "eta_hpt", 0.75, 0.97, 0.005)
    sl("Shaft mechanical efficiency ηm" if engine == "Turbojet" else "HPT mechanical efficiency",
       "eta_m_hpt", 0.95, 1.0, 0.0025)
    if engine in ("Turbofan", "Turboprop"):
        sl(("LPT efficiency" if engine == "Turbofan" else "Power-turbine efficiency") + sfx, "eta_lpt", 0.75, 0.97, 0.005)
        sl("LPT mechanical efficiency" if engine == "Turbofan" else "Power-turbine mechanical efficiency",
           "eta_m_lpt", 0.95, 1.0, 0.0025)
if engine == "Turboprop":
    sb.subheader("Propeller drive")
    sl("Power split φ (share of post-HPT expansion to the power turbine)", "phi", 0.50, 0.98, 0.01)
    sl("Gearbox efficiency", "eta_gb", 0.94, 1.0, 0.005)
    sl("Propeller efficiency", "eta_prop", 0.60, 0.95, 0.01)

# ---- nozzle
sb.subheader("Nozzle")
nm = sb.radio("Nozzle loss given as", ["Total-pressure ratio πn", "Adiabatic efficiency ηn"])
if nm.startswith("Total"):
    kw["nozzle_mode"] = "pressure"
    sl("Core nozzle pressure ratio πn", "pi_n", 0.85, 1.0, 0.005)
    if engine == "Turbofan":
        sl("Bypass nozzle pressure ratio πfn", "pi_fn", 0.85, 1.0, 0.005)
else:
    kw["nozzle_mode"] = "efficiency"
    sl("Core nozzle efficiency ηn", "eta_n", 0.85, 1.0, 0.005)
    if engine == "Turbofan":
        sl("Bypass nozzle efficiency ηfn", "eta_fn", 0.85, 1.0, 0.005)
if engine == "Scramjet":
    sb.caption("Scramjet nozzle is always convergent-divergent.")
    cd = True
else:
    nt = sb.radio("Nozzle type", ["Convergent", "Convergent-divergent"], index=1 if engine == "Ramjet" else 0,
                  key=f"nt_{engine}")
    cd = nt.startswith("Convergent-")
kw["nozzle_type"] = "cd" if cd else "convergent"
if cd:
    sl("Core nozzle exit pressure ratio p9/p0", "p9_ratio", 0.3, 2.0, 0.05)
    if engine == "Turbofan":
        sl("Bypass nozzle exit pressure ratio p19/p0", "p19_ratio", 0.3, 2.0, 0.05)

# ---- assumed Mach numbers
with sb.expander("Assumed station Mach numbers (static properties only)"):
    if engine != "Scramjet":
        sl("M2 (intake exit)", "M2", 0.1, 0.8, 0.05, w=st)
    if engine == "Turbofan":
        sl("M13 (fan exit)", "M13", 0.2, 0.7, 0.05, w=st)
    if engine in ("Turbojet", "Turbofan", "Turboprop"):
        sl("M3 (compressor exit)", "M3", 0.1, 0.5, 0.05, w=st)
    if engine != "Scramjet":
        sl("M4 (combustor exit)", "M4", 0.1, 0.6, 0.05, w=st)
    if engine in ("Turbofan", "Turboprop"):
        sl("M4.5 (HPT exit)", "M45", 0.1, 0.7, 0.05, w=st)
    if engine in ("Turbojet", "Turbofan", "Turboprop"):
        sl("M5 (turbine exit)", "M5", 0.1, 0.7, 0.05, w=st)
    if engine == "Scramjet":
        st.caption("Scramjet M4 is computed from Rayleigh flow.")

p = Params(**kw)
fn = ENGINES[engine]

# ====================================================================== solve
try:
    res = fn(flight, p)
except ValueError as e:
    st.error(str(e))
    st.stop()

if not manual:
    st.info(f"**{engine} selected automatically** for Mach {flight.M0:.2f} at {alt_sel_km:.1f} km. {sel.reason}")
elif engine != sel.engine:
    st.info(f"Manual choice: **{engine}**. Automatic selection for this flight condition would be **{sel.engine}**.")
for w in sel.warnings:
    st.warning(w)
for w in res.warnings:
    st.warning(w)

with st.expander(f"{engine} schematic", expanded=True):
    show_vals = st.checkbox("Show total temperature and pressure at each station", value=True, key="diag_vals")
    svg = diagrams.engine_svg(engine, res, p, show_values=show_vals)
    page = ("<html><head><style>html,body{margin:0;height:100%;background:transparent}</style></head>"
            f"<body>{svg}</body></html>")
    try:
        st.components.v1.html(page, height=490)
    except Exception:                      # very old / very new Streamlit builds
        st.markdown(svg, unsafe_allow_html=True)
    st.caption("Schematic, not to scale. Station numbers follow SAE AS755; hover a station number for its name. "
               "Values are from the current cycle solution.")

with st.expander("Why this engine? Mach–altitude selection map"):
    ms, hs, egrid = region_grid()
    zi = [[ENGINE_ORDER.index(e) for e in row_] for row_ in egrid]
    palette = ["#a5d6a7", "#90caf9", "#ffe082", "#ffab91", "#ce93d8"]
    cscale = []
    for i, col in enumerate(palette):
        cscale += [[i / 5, col], [(i + 1) / 5, col]]
    mf = go.Figure(go.Heatmap(x=ms, y=hs, z=zi, text=egrid, colorscale=cscale, zmin=-0.5, zmax=4.5,
                              showscale=False, hovertemplate="M %{x:.2f}, %{y:.1f} km<br>%{text}<extra></extra>"))
    for name in ENGINE_ORDER:
        cells = [(ms[a], hs[b]) for b, row_ in enumerate(egrid) for a, e in enumerate(row_) if e == name]
        if cells:
            mf.add_annotation(x=sum(c_[0] for c_ in cells) / len(cells), y=sum(c_[1] for c_ in cells) / len(cells),
                              text=f"<b>{name}</b>", showarrow=False, font=dict(color="#111827", size=13))
    if flight.M0 <= 10.0:
        mf.add_trace(go.Scatter(x=[flight.M0], y=[alt_sel_km], mode="markers", name="current flight condition",
                                marker=dict(symbol="star", size=16, color="white", line=dict(color="black", width=2))))
    mf.update_layout(height=420, margin=dict(t=20), xaxis_title="Flight Mach number", yaxis_title="Altitude [km]",
                     showlegend=False)
    show_plot(mf)
    show_table(pd.DataFrame([{"Engine": e, "Selected when": REGIME[e], "Why": WHY[e]} for e in ENGINE_ORDER]))
    st.caption("Rule-of-thumb operating envelopes from standard propulsion texts. The star is your current "
               "flight condition. Tick 'Choose the engine manually' in the sidebar to override.")

r1 = st.columns(5)
r1[0].metric("Net thrust", f"{res.net_thrust/1e3:.1f} kN")
r1[1].metric("Specific thrust", f"{res.specific_thrust:.0f} N·s/kg")
r1[2].metric("TSFC", f"{res.tsfc:.1f} mg/(N·s)")
r1[3].metric("Specific impulse", f"{res.isp:.0f} s")
r1[4].metric("Fuel flow", f"{res.mdot_fuel:.3f} kg/s")
r2 = st.columns(5)
r2[0].metric("Thermal η", f"{res.eta_th:.3f}")
r2[1].metric("Propulsive η", f"{res.eta_p:.3f}")
r2[2].metric("Overall η", f"{res.eta_o:.3f}")
r2[3].metric("Fuel-air ratio", f"{res.f:.4f}")
r2[4].metric("Air-fuel ratio", f"{1/res.f:.1f}")

tab_eff, tab_st, tab_perf, tab_map, tab_sweep = st.tabs(
    ["Efficiency analysis", "Station states", "Performance", "Design maps (πc, Tt4, …)", "Sweep any parameter"])

# ---------------------------------------------------------------- efficiency analysis
with tab_eff:
    stage_now, cycle_now = ef.efficiencies(engine, res, p)
    c_a, c_b = st.columns(2)
    with c_a:
        st.markdown("**Stage efficiencies at the current design point**")
        show_table(pd.DataFrame([{"Stage": k, "Value": f"{v:.4f}"} for k, v in stage_now.items()]))
    with c_b:
        st.markdown("**Cycle efficiencies at the current design point**")
        show_table(pd.DataFrame([{"Cycle": k, "Value": f"{v:.4f}"} for k, v in cycle_now.items()]))
    if engine in ("Turbojet", "Turbofan", "Turboprop"):
        st.caption("Component efficiencies are inputs on a **polytropic** or **isentropic** basis (sidebar). With a "
                   "constant polytropic efficiency, the isentropic efficiency of compressors and turbines changes "
                   "with their pressure ratio. All values here are recomputed from the station states.")

    st.markdown("### Sweep: how do the efficiencies change?")
    axes = sw.eff_axes(engine, flight)
    alabels = list(axes)
    c1, c2, c3 = st.columns(3)
    xl = c1.selectbox("Vary", alabels, key=f"effx_{engine}")
    ax = axes[xl]
    lo, hi = c2.slider("Range", float(ax["min"]), float(ax["max"]), (float(ax["lo"]), float(ax["hi"])),
                       float(ax["step"]), key=f"effr_{engine}_{ax['key']}")
    hold = "mach"
    if ax["key"] == "ALT_KM":
        hold_label = c3.radio("While varying altitude, hold constant", ["Mach number", "Flight speed"],
                              key=f"effhold_{engine}")
        hold = "mach" if hold_label.startswith("Mach") else "speed"
    elif ax["key"] in ("M0", "V0"):
        c3.caption("Altitude and everything else stay as set in the sidebar.")
    else:
        c3.caption("Flight condition stays as set in the sidebar.")
    if hi <= lo:
        st.info("Set a range with a larger maximum than minimum.")
    else:
        xs, pts = sw.eff_sweep(fn, engine, flight, p, ax["key"], lo, hi, hold=hold)
        feasible = [pt for pt in pts if pt]
        if not feasible:
            st.warning("No feasible points in this range for the current settings.")
        else:
            alt_now = base["altitude_m"] / 1000.0 if "altitude_m" in base else None
            cur = {"pi_c": p.pi_c, "M0": flight.M0, "V0": flight.V0, "ALT_KM": alt_now}[ax["key"]]
            stage_labels, cycle_labels = list(feasible[0][0]), list(feasible[0][1])
            nan = float("nan")

            def ser(group, label):
                return [nan if pt is None else pt[group][label] for pt in pts]

            def add_cur(fig, **kw_):
                if cur is not None and lo <= cur <= hi:
                    fig.add_vline(x=cur, line_dash="dot", line_color="gray", **kw_)

            # --- cycle-level efficiencies
            f1 = go.Figure()
            for lab in cycle_labels:
                f1.add_trace(go.Scatter(x=xs, y=ser(1, lab), mode="lines", name=lab,
                                        line=dict(dash="dash") if lab.startswith("Ideal") else None))
            add_cur(f1)
            f1.update_layout(height=380, margin=dict(t=40), title="Cycle efficiencies", xaxis_title=xl,
                             yaxis_title="Efficiency", legend=dict(orientation="h", y=-0.25))
            show_plot(f1)

            # --- stage efficiencies
            groups = {"Stage efficiencies (isentropic / adiabatic)": [], "Polytropic efficiencies": [],
                      "Pressure recovery / ratio": []}
            for lab in stage_labels:
                if "polytropic" in lab:
                    groups["Polytropic efficiencies"].append(lab)
                elif "pressure" in lab:
                    groups["Pressure recovery / ratio"].append(lab)
                else:
                    groups["Stage efficiencies (isentropic / adiabatic)"].append(lab)
            groups = {k: v for k, v in groups.items() if v}
            f2 = make_subplots(rows=1, cols=len(groups), subplot_titles=list(groups))
            for ci, labs in enumerate(groups.values(), start=1):
                for lab in labs:
                    f2.add_trace(go.Scatter(x=xs, y=ser(0, lab), mode="lines", name=lab), row=1, col=ci)
                add_cur(f2, row=1, col=ci)
            f2.update_xaxes(title_text=xl.split(" [")[0])
            f2.update_layout(height=460, margin=dict(t=50), legend=dict(orientation="h", y=-0.3))
            show_plot(f2)

            # --- fuel economy
            f3 = make_subplots(rows=1, cols=2, subplot_titles=("TSFC [mg/(N·s)]", "Specific impulse [s]"))
            f3.add_trace(go.Scatter(x=xs, y=[nan if pt is None else pt[2].tsfc for pt in pts], mode="lines",
                                    showlegend=False), row=1, col=1)
            f3.add_trace(go.Scatter(x=xs, y=[nan if pt is None else pt[2].isp for pt in pts], mode="lines",
                                    showlegend=False), row=1, col=2)
            f3.update_xaxes(title_text=xl.split(" [")[0])
            f3.update_layout(height=340, margin=dict(t=50))
            show_plot(f3)
            st.caption("Dotted line: current sidebar value. Gaps are infeasible points. "
                       "Altitude uses the ISA model (isothermal above 11 km).")

    st.markdown("### Two-variable efficiency map")
    m1, m2, m3 = st.columns(3)
    xl2 = m1.selectbox("X axis", alabels, index=0, key=f"gx_{engine}")
    yl2 = m2.selectbox("Y axis", alabels, index=len(alabels) - 1, key=f"gy_{engine}")
    ax2, ay2 = axes[xl2], axes[yl2]
    if ax2["key"] == ay2["key"] or {ax2["key"], ay2["key"]} == {"M0", "V0"}:
        st.info("Pick two different variables (Mach and speed are the same quantity).")
    else:
        gx, gy, Z = sw.eff_grid(fn, engine, flight, p, ax2["key"], ax2["lo"], ax2["hi"],
                                ay2["key"], ay2["lo"], ay2["hi"])
        if not Z:
            st.warning("No feasible points on this grid.")
        else:
            mlabels = list(Z)
            mlab = m3.selectbox("Efficiency / metric", mlabels,
                                index=mlabels.index("Overall efficiency") if "Overall efficiency" in mlabels else 0,
                                key=f"gm_{engine}")
            alt_now = base["altitude_m"] / 1000.0 if "altitude_m" in base else None
            curs = {"pi_c": p.pi_c, "M0": flight.M0, "V0": flight.V0, "ALT_KM": alt_now}
            cf = go.Figure(go.Contour(x=gx, y=gy, z=Z[mlab], colorbar=dict(title=mlab), connectgaps=False))
            if curs[ax2["key"]] is not None and curs[ay2["key"]] is not None:
                cf.add_trace(go.Scatter(x=[curs[ax2["key"]]], y=[curs[ay2["key"]]], mode="markers",
                                        name="current design",
                                        marker=dict(symbol="star", size=14, color="white",
                                                    line=dict(color="black", width=1.5))))
            cf.update_layout(height=520, xaxis_title=xl2, yaxis_title=yl2, margin=dict(t=30))
            show_plot(cf)
            st.caption("Altitude changes hold the Mach number constant here unless Mach or speed is the other axis.")

# ---------------------------------------------------------------- station states
with tab_st:
    df = pd.DataFrame([{"Station": s.name, "Description": s.label, "Tt [K]": s.Tt, "Pt [kPa]": s.Pt / 1e3,
                        "T [K]": s.T, "P [kPa]": s.P / 1e3, "M": s.M, "V [m/s]": s.V} for s in res.stations])
    st.dataframe(df.style.format({"Tt [K]": "{:.1f}", "Pt [kPa]": "{:.1f}", "T [K]": "{:.1f}",
                                  "P [kPa]": "{:.2f}", "M": "{:.2f}", "V [m/s]": "{:.0f}"}), hide_index=True)
    labels = df["Station"].tolist()
    fig = make_subplots(rows=2, cols=2, subplot_titles=("Total temperature Tt [K]", "Total pressure Pt [kPa]",
                                                        "Static temperature T [K]", "Static pressure P [kPa]"))
    for (r, c_), col in zip([(1, 1), (1, 2), (2, 1), (2, 2)], ["Tt [K]", "Pt [kPa]", "T [K]", "P [kPa]"]):
        fig.add_trace(go.Bar(x=labels, y=df[col], showlegend=False), row=r, col=c_)
    fig.update_xaxes(type="category", title_text="Station")
    fig.update_layout(height=550, margin=dict(t=40))
    show_plot(fig)
    st.caption("Nozzle-exit stations with an efficiency loss show an equivalent total pressure that reproduces "
               "the actual exit static state.")

# ---------------------------------------------------------------- performance table
with tab_perf:
    rows = [("Total inlet air mass flow", res.mdot_air, "kg/s")]
    if res.alpha > 0:
        rows += [("Core air mass flow", res.mdot_core, "kg/s"),
                 ("Bypass air mass flow", res.mdot_air - res.mdot_core, "kg/s")]
    rows += [("Fuel mass flow", res.mdot_fuel, "kg/s"), ("Fuel mass flow", res.mdot_fuel * 3600, "kg/h"),
             ("Fuel-air ratio", res.f, "–"), ("Air-fuel ratio", 1 / res.f, "–"),
             ("Ram drag", res.ram_drag / 1e3, "kN"), ("Gross thrust", res.gross_thrust / 1e3, "kN"),
             ("Net thrust", res.net_thrust / 1e3, "kN"), ("Specific thrust", res.specific_thrust, "N·s/kg"),
             ("TSFC", res.tsfc, "mg/(N·s)"), ("TSFC", res.tsfc * 3.6, "kg/(N·h)×10⁻³"),
             ("Specific impulse", res.isp, "s"),
             ("Thermal efficiency", res.eta_th, "–"), ("Propulsive efficiency", res.eta_p, "–"),
             ("Overall efficiency", res.eta_o, "–")]
    rows += [(k.rsplit(" [", 1)[0], v, "m²") for k, v in res.areas.items()]
    for k, v in res.extras.items():
        name, _, unit = k.partition(" [")
        rows.append((name, v, unit.rstrip("]") or "–"))
    perf = pd.DataFrame([{"Quantity": a, "Value": f"{b:.4g}", "Unit": c_} for a, b, c_ in rows])
    show_table(perf)
    st.caption("Gross thrust = net thrust + ram drag (ram drag = total air mass flow × flight speed). "
               "Efficiencies: thermal = kinetic-energy (plus shaft) gain per unit fuel energy; "
               "overall = F·V0 / (ṁf·QR); propulsive = overall / thermal. For the turboprop, propulsive "
               "efficiency includes the gearbox and propeller losses.")

# ---------------------------------------------------------------- efficiency vs pressure ratio & temperature
with tab_map:
    dvars = sw.DESIGN_VARS[engine]
    names = [v[0] for v in dvars]
    c1, c2 = st.columns(2)
    xi = c1.selectbox("X axis (pressure ratio / flight condition)", names, index=0, key=f"xvar_{engine}")
    fi = c2.selectbox("Curves / Y axis (temperature / heat addition)", names,
                      index=min(1, len(names) - 1) if engine == "Scramjet" else len(names) - 1,
                      key=f"fvar_{engine}")
    xv, fv_ = dvars[names.index(xi)], dvars[names.index(fi)]
    if xi == fi:
        st.info("Pick two different variables.")
    else:
        xs, fam = sw.family(fn, flight, p, xv, fv_)
        cur_x = sw.current_value(flight, p, xv[1])
        cur_f = sw.current_value(flight, p, fv_[1])
        st.markdown(f"**Metrics vs {xi}**, one curve per value of {fi} (all other inputs as set in the sidebar).")
        fig = make_subplots(rows=2, cols=3, subplot_titles=list(sw.METRICS))
        for k, (label, key) in enumerate(sw.METRICS.items()):
            r, c_ = divmod(k, 3)
            for fv, results in fam.items():
                fig.add_trace(go.Scatter(x=xs, y=[sw.metric(x, key) for x in results], mode="lines",
                                         name=f"{fv_[0].split(' [')[0]} = {fv:.4g}", legendgroup=f"{fv}",
                                         showlegend=(k == 0)), row=r + 1, col=c_ + 1)
            fig.add_vline(x=cur_x, line_dash="dot", line_color="gray", row=r + 1, col=c_ + 1)
        fig.update_xaxes(title_text=xi.split(" [")[0])
        fig.update_layout(height=650, margin=dict(t=50), legend=dict(orientation="h", y=-0.12))
        show_plot(fig)
        st.caption("Dotted line: current sidebar value. Gaps are infeasible points "
                   "(e.g. compressor exit hotter than Tt4, or thermal choking).")

        st.markdown(f"**Contour map: {xi} vs {fi}**")
        mlabel = st.selectbox("Metric", list(sw.METRICS), index=4, key=f"cmetric_{engine}")
        gx, gy, Z = sw.grid(fn, flight, p, xv, fv_)
        cfig = go.Figure(go.Contour(x=gx, y=gy, z=Z[mlabel], colorbar=dict(title=mlabel),
                                    connectgaps=False))
        cfig.add_trace(go.Scatter(x=[cur_x], y=[cur_f], mode="markers", name="current design",
                                  marker=dict(symbol="star", size=14, color="white",
                                              line=dict(color="black", width=1.5))))
        cfig.update_layout(height=550, xaxis_title=xi, yaxis_title=fi, margin=dict(t=30))
        show_plot(cfig)

# ---------------------------------------------------------------- sweep any parameter
with tab_sweep:
    pool = list(dvars) + sw.efficiency_vars(engine, p)
    pnames = [v[0] for v in pool]
    c1, c2, c3 = st.columns(3)
    choice = c1.selectbox("Parameter to sweep", pnames, key=f"swp_{engine}")
    attr, lo, hi = pool[pnames.index(choice)][1:]
    snames = [s.name for s in res.stations]
    stn = c2.selectbox("Station to inspect", snames, index=min(2, len(snames) - 1), key=f"stn_{engine}")
    prop = c3.selectbox("Property", ["Tt", "Pt", "T", "P", "M", "V"], key=f"prop_{engine}")
    xs, results = sw.sweep(fn, flight, p, attr, lo, hi)
    if all(r is None for r in results):
        st.warning("No feasible points in this range for the current settings.")
    else:
        fig = make_subplots(rows=2, cols=3, subplot_titles=list(sw.METRICS))
        for k, (label, key) in enumerate(sw.METRICS.items()):
            fig.add_trace(go.Scatter(x=xs, y=[sw.metric(r, key) for r in results], mode="lines", showlegend=False),
                          row=k // 3 + 1, col=k % 3 + 1)
        fig.update_xaxes(title_text=choice.split(" [")[0])
        fig.update_layout(height=600, margin=dict(t=50))
        show_plot(fig)

        scale, unit = {"Tt": (1, "K"), "T": (1, "K"), "Pt": (1e3, "kPa"), "P": (1e3, "kPa"),
                       "M": (1, ""), "V": (1, "m/s")}[prop]
        ys = [float("nan") if r is None else getattr(r.station(stn), prop) / scale for r in results]
        f3 = go.Figure(go.Scatter(x=xs, y=ys, mode="lines"))
        f3.update_layout(height=320, margin=dict(t=40), xaxis_title=choice, yaxis_title=f"{prop} [{unit}]".replace(" []", ""),
                         title=f"{prop} at station {stn} vs {choice}")
        show_plot(f3)

st.caption("Model notes: constant γ per section, convergent or convergent-divergent nozzles, MIL-E-5007D shock "
           "recovery above M1 for recovery-mode intakes, no cooling-air bleed, no dissociation, design point only.")
