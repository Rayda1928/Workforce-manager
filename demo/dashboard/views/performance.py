"""Performance: the agent's proven value. Static; every number comes from GET /performance, which reads only the
frozen, already-reported artifacts (sources listed in demo/product/performance.py and shown on this page)."""

import altair as alt
import pandas as pd
import streamlit as st

import ui

ui.setup()
ui.nav("performance.py")
p = ui.get("/performance")
r, s = p["reward"], p["stability"]

st.markdown("## Validated on 240 unseen days (pre-registered final test)")
st.markdown("<div class='ov-sub'>What was validated is the <b>AI routing core</b> of the agent (the trained routing "
            "model, average of its 5 independent trainings), against the expert routing rule and the 'AI-first' strategy, "
            "on 240 simulated days never used for training or tuning. The supervision layer was evaluated separately "
            "(see below).</div>", unsafe_allow_html=True)
st.write("")

t = st.columns(4)
d = r["ppo_minus_rule"]
ui.tile(t[0], "Verdict vs expert rule", "Non-inferior ✔")
ui.tile(t[1], "Service score vs rule (per day)", f"{d['mean']:+.2f} <span style='font-size:.9rem'>[{d['lo']:+.2f} ; {d['hi']:+.2f}]</span>")
ui.tile(t[2], "Trainings non-inferior", f"{s['noninferior']} / {s['n']} — stable")
k = {x["key"]: x for x in p["kpis"]}
ui.tile(t[3], "Advisor time saved vs rule", f"{-k['human_minutes']['diff']['RulePolicy']['mean'] / 60:.1f} h / day")
st.caption(f"Non-inferiority margin: {r['margin']:.1f} points (−2% of the rule's daily score); the whole 95% interval is above it. "
           f"Source: {r['source']}.")

st.markdown("#### Business indicators per day")


def fmt(v: float, unit: str, signed: bool = False) -> str:
    sg = "+" if signed else ""
    if unit == "pct":
        return f"{v * 100:{sg}.1f}" + (" pts" if signed else " %")
    return f"{v:{sg},.0f}" + (" min" if unit == "min" else "")


rows = []
for x in p["kpis"]:
    u = x["unit"]
    dr, da = x["diff"]["RulePolicy"], x["diff"]["AIFirstPolicy"]
    rows.append({"Indicator": x["label"], "Agent (AI routing)": fmt(x["mean"]["PPO"], u), "Expert rule": fmt(x["mean"]["RulePolicy"], u),
                 "AI-first": fmt(x["mean"]["AIFirstPolicy"], u),
                 "Agent − rule [95% interval]": f"{fmt(dr['mean'], u, True)}  [{fmt(dr['lo'], u, True)} ; {fmt(dr['hi'], u, True)}]",
                 "Agent − AI-first [95% interval]": f"{fmt(da['mean'], u, True)}  [{fmt(da['lo'], u, True)} ; {fmt(da['hi'], u, True)}]"})
rows.append({"Indicator": "Total service score (reward)", "Agent (AI routing)": f"{r['ppo_mean']:,.1f}", "Expert rule": f"{r['rule_mean']:,.1f}",
             "AI-first": "—", "Agent − rule [95% interval]": f"{d['mean']:+.2f}  [{d['lo']:+.2f} ; {d['hi']:+.2f}]  (pre-registered)",
             "Agent − AI-first [95% interval]": "{mean:+.2f}  [{lo:+.2f} ; {hi:+.2f}]".format(**r["ppo_minus_aifirst"])})
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
st.caption("Means over the 240 days. Intervals: paired day-bootstrap (95%). Only the service-score comparison with the rule "
           "was pre-registered; the other intervals are descriptive, computed from the frozen per-day outputs "
           f"({k['automation_rate']['source']}). 'AI failures detected' rises with automation, because more contacts are "
           "tried by the AI assistant first.")

st.markdown("#### Results by type of day (agent − expert rule, service score per day)")
fam = pd.DataFrame(p["families"])
fam["result"] = fam.apply(lambda f: "better" if f["lo"] > 0 else "weaker" if f["hi"] < 0 else "no clear difference", axis=1)
base = alt.Chart(fam).encode(y=alt.Y("label:N", sort=list(fam["label"]), title=None))
chart = (base.mark_bar().encode(x=alt.X("mean:Q", title="points per day (95% interval)"),
                                color=alt.Color("result:N", title=None, legend=alt.Legend(orient="top"),
                                                scale=alt.Scale(domain=["better", "no clear difference", "weaker"],
                                                                range=["#1A7F37", "#8D99AE", "#D1495B"])),
                                tooltip=["label", alt.Tooltip("mean:Q", format="+.1f"), alt.Tooltip("lo:Q", format="+.1f"),
                                         alt.Tooltip("hi:Q", format="+.1f"), "n_days"])
         + base.mark_rule(color="#1B2330").encode(x="lo:Q", x2="hi:Q")
         + base.mark_text(align="left", dx=6, dy=-8, fontSize=11).encode(x="hi:Q", text=alt.Text("mean:Q", format="+.1f")))
st.altair_chart(chart.properties(height=300), width="stretch")
st.caption(f"30 days per type of day. These per-type intervals are descriptive (not pre-registered). Source: {p['families_source']}.")

with st.container(border=True):
    st.markdown("#### In short")
    for line in p["summary"]:
        st.markdown(f"- {line}")

st.markdown("#### Supervision layer and next step")
c = st.columns(2)
with c[0].container(border=True):
    st.markdown("**Supervision (alerts, what-if, manager approval)** — Phase F development tests")
    for lab in p["phase_f"]["labels"]:
        st.markdown(f"- {lab.replace('PHASE F ', '').capitalize()}")
    st.caption(f"Source: {p['phase_f']['source']}")
with c[1].container(border=True):
    v = p["v2"]
    st.markdown("**Room for a smarter second-stage routing (V2 headroom)**")
    st.markdown(f"- Better decisions after an AI failure exist in only {v['h1_share']['B1']:.1%} (vs the simple human "
                f"handover) and {v['h1_share']['B2']:.1%} (vs the context rule) of situations")
    st.markdown(f"- Conclusion: {v['gate'].capitalize()} · Monte-Carlo check: {v['stability']['B1'].lower()}")
    st.caption(f"Source: {v['source']}")

with st.expander("Sources of every number on this page"):
    st.markdown("\n".join(f"- `{x}`" for x in sorted({r["source"], s["source"], p["families_source"], p["phase_f"]["source"],
                                                      p["v2"]["source"], k["automation_rate"]["source"]})))
    st.caption(f"Routing model used live in the dashboard: one of the 5 trainings (service score vs rule "
               f"{s['operational_model']['mean']:+.2f} [{s['operational_model']['lo']:+.2f} ; {s['operational_model']['hi']:+.2f}]).")
ui.footer()
