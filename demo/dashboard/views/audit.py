"""Supervision & audit: full decision log and alert history of the current and previous demo days, manager decisions,
technical fallbacks, and how the agent decides."""

import pandas as pd
import streamlit as st

import ui

ui.setup()
ui.nav("audit.py")
a = ui.get("/live/audit")
st.markdown("## Supervision & audit")

log = pd.DataFrame(a["decisions"])
if log.empty:
    st.info("No decision yet today.")
else:
    f = st.columns([1.3, 1.6, 1.3, 1.3, 1.3])
    days = list(dict.fromkeys(log.sort_values("date", ascending=False)["day"]))  # most recent day first
    day = f[0].multiselect("Day", days, default=days[:1])
    t0, t1 = f[1].slider("Time", 8.0, 21.0, (8.0, 21.0), step=0.25, format="%.2f h")
    chan = f[2].multiselect("Channel", sorted(log["channel"].unique()))
    act = f[3].multiselect("Routed to", sorted(log["routed_to"].unique()))
    by = f[4].multiselect("Decided by", sorted(log["decided_by"].unique()))
    v = log[log["day"].isin(day or days) & (log["t"] / 60 + 8 >= t0) & (log["t"] / 60 + 8 <= t1)]
    for col, sel in (("channel", chan), ("routed_to", act), ("decided_by", by)):
        if sel:
            v = v[v[col].isin(sel)]
    cols = ["day", "time", "contact", "channel", "request", "language", "ai_confidence", "routed_to", "decided_by", "agent_status"]
    st.markdown(f"##### Decision log — {len(v):,} decisions")
    st.dataframe(v[cols].iloc[::-1], hide_index=True, width="stretch", height=330,
                 column_config={"ai_confidence": st.column_config.NumberColumn("AI confidence", format="%.2f")})
    st.download_button("⬇ Export CSV", v[cols].to_csv(index=False).encode("utf-8"), "decision_log.csv", "text/csv")

c = st.columns(2)
with c[0]:
    st.markdown("##### Alert history")
    al = pd.DataFrame(a["alerts"])
    if al.empty:
        st.caption("No alert in the days shown.")
    else:
        st.dataframe(al[["day", "time", "title", "recommendation", "outcome", "text"]].iloc[::-1], hide_index=True,
                     width="stretch", height=260)
        st.download_button("⬇ Export alerts CSV", al.drop(columns=["date"]).to_csv(index=False).encode("utf-8"), "alerts.csv", "text/csv")
with c[1]:
    st.markdown("##### Manager decisions")
    md = pd.DataFrame(a["manager"])
    if md.empty:
        st.caption("No proposal sent to the manager in the days shown.")
    else:
        st.dataframe(md[["day", "sent", "headline", "gain", "status", "answered_at"]].iloc[::-1], hide_index=True,
                     width="stretch", column_config={"gain": st.column_config.NumberColumn("estimated effect", format="%+.1f")})
    st.markdown("##### Technical fallback events")
    fb = pd.DataFrame(a["fallbacks"])
    if fb.empty:
        st.caption("None: the AI routing answered every contact.")
    else:
        st.dataframe(fb[["day", "time", "text"]], hide_index=True, width="stretch")

st.markdown("##### How the agent decides")
d = st.columns([3, 2])
d[0].graphviz_chart("""
digraph {
  rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, color="#C9D2DE"];
  subgraph cluster_fast { label="Fast loop — every contact (milliseconds)"; fontname="Helvetica"; fontsize=12; color="#0B5CAD";
    c [label="New contact\\n(observable data only)", fillcolor="#FFFFFF"];
    s [label="State builder\\n43 features", fillcolor="#EAF2FB"];
    p [label="Trained routing model\\n(reinforcement learning)", fillcolor="#D6E6F7"];
    g [label="Guardrails\\n(allowed actions)", fillcolor="#EAF2FB"];
    x [label="Route: AI · Human ·\\nWait · Callback", fillcolor="#FFFFFF"];
    c -> s -> p -> g -> x; }
  subgraph cluster_slow { label="Supervision loop — every 15 minutes"; fontname="Helvetica"; fontsize=12; color="#B7791F";
    k [label="KPIs & forecast", fillcolor="#FFF6E5"];
    e [label="Anomaly detector", fillcolor="#FFF6E5"];
    w [label="What-if in the\\nDigital Twin", fillcolor="#FFF6E5"];
    m [label="Manager approval\\n(inbox)", fillcolor="#FDE8EB"];
    r [label="Cautious rule 30 min,\\nthen automatic return", fillcolor="#F1EAFB"];
    k -> e -> w -> m -> r; }
  x -> k [style=dashed, label="outcomes", fontsize=9];
  r -> p [style=dashed, label="hands back", fontsize=9];
  f [label="Safety fallback\\n(if the model fails)", fillcolor="#FBE3E4"]; p -> f [style=dotted];
}
""", width="stretch")
d[1].markdown("""
- **Fast loop**: every contact is described only with what the centre can observe (request type, channel, language,
  AI confidence, queues, staffing). The trained routing model picks the action; guardrails make sure it is allowed.
- **Supervision loop**: every 15 minutes the agent checks its KPIs. On an anomaly it simulates the next 2 hours in the
  Digital Twin, with and without the cautious rule, and asks the manager **only if** switching clearly helps.
- **Manager by exception**: the manager approves or refuses in the inbox; without an answer, the standard manager rule
  decides after 5 minutes.
- **Safety**: if the routing model stops answering, a fixed rule routes automatically until it recovers.
- The model does **not learn online**: it was trained offline and is frozen.
""")
ui.footer()
