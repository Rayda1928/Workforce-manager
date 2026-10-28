"""Live operations: the contact centre running now, routed by the agent. No policy, day or scenario to choose."""

import altair as alt
import pandas as pd
import streamlit as st

import ui

ui.setup()
ui.nav("live.py")


def bars(rows, color_map, title):
    if not rows:
        return None
    df = pd.DataFrame(rows).melt("time", var_name="series", value_name="n").fillna(0)
    keys = [k for k in color_map if k in set(df["series"])]
    return (alt.Chart(df, title=title, height=210).mark_bar()
            .encode(x=alt.X("time:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
                    y=alt.Y("n:Q", title=None, stack=True),
                    color=alt.Color("series:N", title=None, scale=alt.Scale(domain=keys, range=[color_map[k] for k in keys]),
                                    legend=alt.Legend(orient="top")),
                    tooltip=["time", "series", "n"]))


@st.fragment(run_every=2.0)
def live() -> None:
    s = ui.get("/live/state")
    head = st.columns([3, 2])
    color = ui.STATUS_COLOR[s["status_code"]]
    head[0].markdown(f"<span class='ov-badge' style='background:{color}'>● {s['status']}</span>"
                     + ("&nbsp;&nbsp;<span class='ov-sub'>Day closed — next day starts shortly</span>" if s["day_closed"] else "")
                     + ("&nbsp;&nbsp;<span class='ov-sub'>⏸ paused</span>" if s["paused"] else ""), unsafe_allow_html=True)
    head[1].markdown(f"<div class='ov-clock'>{s['clock']}</div><div class='ov-sub' style='text-align:right'>"
                     f"{s['day_title']}</div>", unsafe_allow_html=True)

    k = s["kpis"]
    t = st.columns(8)
    ui.tile(t[0], "Contacts handled", f"{k['contacts_handled']:,}")
    ui.tile(t[1], "Automation rate", f"{k['automation_rate']:.0%}")
    ui.tile(t[2], "Waiting now", f"{k['waiting_now']}")
    ui.tile(t[3], "Average wait", ui.minutes(k["avg_wait"]))
    ui.tile(t[4], "Longest wait", ui.minutes(k["longest_wait"]))
    ui.tile(t[5], "Abandonments", f"{k['abandonments']}")
    ui.tile(t[6], "AI failures detected", f"{k['ai_failures']}")
    ui.tile(t[7], "Advisors busy", f"{k['advisors_busy']:.0%}")

    inbox = ui.get("/live/inbox")
    p = inbox["pending"]
    if p:
        with st.container(border=True):
            st.markdown(f"#### 🔔 Manager inbox — {p['headline']}")
            st.markdown(f"<div class='ov-card req'><div class='m'>{p['explanation']}</div></div>", unsafe_allow_html=True)
            st.markdown(f"Estimated effect: **{p['gain']:+.1f} points** of service score over the next 2 hours. "
                        f"If nobody answers, the standard manager rule decides at **{p['auto_answer_at']}**.")
            a, b, _ = st.columns([1, 1, 5])
            if a.button("✅ Approve", type="primary", key=f"ap{p['request_id']}"):
                ui.post("/live/manager", json={"decision": "approve"})
                st.rerun(scope="fragment")
            if b.button("❌ Refuse", key=f"rf{p['request_id']}"):
                ui.post("/live/manager", json={"decision": "refuse"})
                st.rerun(scope="fragment")
    elif inbox["history"]:
        h = inbox["history"][-1]
        st.caption(f"Manager inbox: last proposal ({h['sent']}) — {h['status']}.")

    c = ui.get("/live/charts")
    g = st.columns(2)
    ch = bars(c["arrivals"], ui.CHANNEL_COLOR, "New contacts per 15 min, by channel")
    if ch is not None:
        g[0].altair_chart(ch, width="stretch")
    ch = bars(c["routing"], ui.ACTION_COLOR, "Routing per 15 min: AI assistant vs human advisor")
    if ch is not None:
        g[1].altair_chart(ch, width="stretch")
    g = st.columns(2)
    if c["queue"]:
        q = pd.DataFrame(c["queue"]).melt("time", var_name="series", value_name="v")
        g[0].altair_chart(alt.Chart(q, title="Human queue and longest wait", height=210).mark_line(interpolate="step-after")
                          .encode(x=alt.X("time:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
                                  y=alt.Y("v:Q", title=None),
                                  color=alt.Color("series:N", title=None, legend=alt.Legend(orient="top"),
                                                  scale=alt.Scale(range=["#0B5CAD", "#E07A1F"]))), width="stretch")
    if c["ai_failure"]:
        f = pd.DataFrame(c["ai_failure"])
        line = alt.Chart(f, title="AI failure rate (last 30 min) and alert level", height=210).mark_line(point=True, color="#0B5CAD") \
            .encode(x=alt.X("time:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
                    y=alt.Y("AI failure rate:Q", title=None, axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])))
        rule = alt.Chart(pd.DataFrame({"y": [c["alert_threshold"]]})).mark_rule(color="#D1495B", strokeDash=[6, 4]).encode(y="y:Q")
        g[1].altair_chart(line + rule, width="stretch")

    left, right = st.columns([3, 2])
    with left:
        st.markdown("##### Live routing decisions")
        feed = ui.get("/live/feed", last=12)
        st.markdown("<div class='ov-feed'>" + "<br>".join(r["text"] for r in reversed(feed)) + "</div>", unsafe_allow_html=True)
    with right:
        st.markdown("##### Alerts")
        al = ui.get("/live/alerts")
        if not al:
            st.caption("No alert today.")
        for a in reversed(al[-5:]):
            rec = f"<br><b>Recommendation:</b> {a['recommendation']} · <i>{a['outcome']}</i>" if a["recommendation"] else ""
            st.markdown(f"<div class='ov-card alert'><div class='t'>{a['time']} · {a['title']}</div>"
                        f"<div class='m'>{a['text']}{rec}</div></div>", unsafe_allow_html=True)


live()
c1, c2, _ = st.columns([1, 1, 8])
if c1.button("⏸ Pause"):
    ui.post("/live/pause")
if c2.button("▶ Resume"):
    ui.post("/live/resume")
ui.footer()
