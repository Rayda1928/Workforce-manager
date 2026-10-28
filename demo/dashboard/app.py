"""CallVerse Workforce Manager — live dashboard (Streamlit), a client of the demo API. Demonstration only.

Run:  demo\\.venv\\Scripts\\python.exe -m streamlit run demo/dashboard/app.py   (the API must be running; see run_dashboard.ps1)
"""

from __future__ import annotations

import os
import time

import pandas as pd
import requests
import streamlit as st

API = os.environ.get("DEMO_API_URL", "http://127.0.0.1:8000")
FAMILIES = ["NORMAL", "SUMMER", "RAMADAN", "OMRA_HOLIDAYS", "AI_DEGRADATION", "HUMAN_SHORTAGE", "DEMAND_SHOCK", "WORST_DAY"]
PRESETS = {  # see demo/README.md for how each demo day was chosen
    "1 · Normal routing (NORMAL 9000, cell 0)": ("NORMAL", 9000, 0),
    "2 · AI degradation with an alert (AI_DEGRADATION 9004, cell 2)": ("AI_DEGRADATION", 9004, 2),
    "3 · AI degradation, alerts kept on PPO (AI_DEGRADATION 9001, cell 0)": ("AI_DEGRADATION", 9001, 0),
    "Custom": None,
}
POLICY = {"Agent (PPO + supervisor)": "agent", "PPO alone": "ppo", "RulePolicy": "rule"}
STATE_COLOR = {"NORMAL_PPO": "#1a7f37", "EMERGENCY_ANALYSIS": "#bf8700", "WAITING_MANAGER_APPROVAL": "#d1242f",
               "TEMPORARY_PRUDENCE": "#8250df", "TECHNICAL_FALLBACK": "#cf222e"}
STATE_TEXT = {"NORMAL_PPO": "Normal — PPO routes", "EMERGENCY_ANALYSIS": "Emergency analysis",
              "WAITING_MANAGER_APPROVAL": "Waiting for the manager", "TEMPORARY_PRUDENCE": "Temporary prudence — RulePolicy",
              "TECHNICAL_FALLBACK": "Technical fallback — RulePolicy"}

st.set_page_config(page_title="CallVerse Workforce Manager", page_icon="📞", layout="wide")
ss = st.session_state
ss.setdefault("sid", None)
ss.setdefault("playing", False)


def call(method: str, path: str, **kw):
    try:
        r = requests.request(method, f"{API}{path}", timeout=300, **kw)
    except requests.ConnectionError:
        st.error(f"Demo API not reachable at {API}. Start it with demo/run_dashboard.ps1.")
        st.stop()
    if r.status_code >= 400:
        st.error(f"{r.status_code}: {r.json().get('detail', r.text)}")
        return None
    return r.json()


# ---------------------------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Scenario")
    preset = st.selectbox("Demo day", list(PRESETS))
    if PRESETS[preset] is None:
        family = st.selectbox("Scenario family", FAMILIES)
        seed = st.number_input("Seed (9000-9099 or 1681-1760)", 1681, 9099, 9000)
        cell = st.selectbox("Cell", [0, 1, 2, 3])
    else:
        family, seed, cell = PRESETS[preset]
    policy = POLICY[st.radio("Policy", list(POLICY))]
    manager = "live" if st.radio("Manager", ["Live (I decide)", "Simulated"]).startswith("Live") else "simulated"
    speed = st.select_slider("Speed (simulated minutes per tick)", [1, 5, 10, 15, 30, 60], value=10)
    if st.button("Start new day", type="primary", width="stretch"):
        s = call("post", "/sessions", json={"family": family, "seed": int(seed), "cell": int(cell), "policy": policy,
                                            "manager": manager})
        if s:
            ss.sid, ss.playing = s["session_id"], False
    c1, c2, c3 = st.columns(3)
    if c1.button("▶ Play", width="stretch", disabled=ss.sid is None):
        ss.playing = True
    if c2.button("⏸ Pause", width="stretch", disabled=ss.sid is None):
        ss.playing = False
    if c3.button("Step", width="stretch", disabled=ss.sid is None):
        call("post", f"/sessions/{ss.sid}/step", params={"minutes": speed})
    st.divider()
    outage = st.number_input("Outage length (min)", 10, 120, 30, step=10)
    if st.button("⚠ Simulate PPO failure", width="stretch", disabled=ss.sid is None or policy == "rule"):
        o = call("post", f"/sessions/{ss.sid}/fail-ppo", params={"minutes": outage})
        if o:
            st.warning(f"PPO outage {o['outage_from']}–{o['outage_until']}")
    st.caption("Demonstration only — no result or performance claim comes from this dashboard.")

st.title("CallVerse Workforce Manager — live demo")
if ss.sid is None:
    st.info("Choose a demo day in the sidebar and press **Start new day**.")
    st.stop()

if ss.playing:
    cur = call("get", f"/sessions/{ss.sid}/state")
    if cur and not cur["finished"] and not cur["paused_for_manager"]:
        call("post", f"/sessions/{ss.sid}/step", params={"minutes": speed})
s = call("get", f"/sessions/{ss.sid}/state")
if s is None:
    st.stop()
if s["finished"]:
    ss.playing = False

# ---------------------------------------------------------------------------------------------- top
col = STATE_COLOR[s["agent_state"]]
top = st.columns([3, 1, 1, 1])
top[0].markdown(f"<div style='font-size:2.1rem;font-weight:700;color:{col}'>{STATE_TEXT[s['agent_state']]}</div>"
                f"<div style='opacity:.75'>{s['agent_state']} · routing by <b>{s['active_policy']}</b> · "
                f"{s['family']} seed {s['seed']} · {s['manager_mode']} manager</div>", unsafe_allow_html=True)
top[1].metric("Simulated clock", s["clock"] + (" (end)" if s["finished"] else ""))
top[2].metric("Cumulative reward", f"{s['cumulative_reward']:.1f}", help="Simulator score; never visible to the agent")
top[3].metric("Contacts routed", s["decisions"])
if s["ppo_outage_until"]:
    st.error(f"Simulated PPO outage until {s['ppo_outage_until']}")

# ---------------------------------------------------------------------------------------------- manager panel
if s["paused_for_manager"]:
    p = s["pending_request"]
    with st.container(border=True):
        st.markdown(f"### 🔔 Proposal {p['request_id']} — simulation paused for your decision")
        st.write(f"Recommendation: **{p['recommendation']}** · estimated gain {p['estimated_gain']:+.1f} reward "
                 f"(Digital Twin what-if) · sent {p['sent']}")
        a, b, _ = st.columns([1, 1, 4])
        if a.button("✅ Approve", type="primary"):
            call("post", f"/sessions/{ss.sid}/manager", json={"decision": "approve"})
            st.rerun()
        if b.button("❌ Refuse"):
            call("post", f"/sessions/{ss.sid}/manager", json={"decision": "refuse"})
            st.rerun()

# ---------------------------------------------------------------------------------------------- charts
k = s["kpis"]
m = st.columns(5)
m[0].metric("Human queue", k["human_queue"])
m[1].metric("Oldest human wait", f"{k['oldest_human_wait']:.1f} min")
m[2].metric("Abandonments (total)", k["abandonments_total"])
m[3].metric("AI failure rate (recent)", f"{k['ai_failure_rate']:.0%}")
m[4].metric("Human utilisation", f"{k['human_utilization']:.0%}")
series = call("get", f"/sessions/{ss.sid}/series") or []
if series:
    df = pd.DataFrame(series).set_index("clock")
    g = st.columns(3)
    g[0].caption("Human queue (contacts)")
    g[0].line_chart(df[["human_queue"]], height=180)
    g[1].caption("Oldest human wait (min)")
    g[1].line_chart(df[["oldest_human_wait"]], height=180)
    g[2].caption("Abandonments in the last 30 min")
    g[2].bar_chart(df[["abandonments_30min"]], height=180)
    h = st.columns(3)
    h[0].caption("AI failure rate (observable, recent)")
    h[0].line_chart(df[["ai_failure_rate"]], height=180)
    h[1].caption("Share of contacts routed: AI vs HUMAN (cumulative)")
    h[1].line_chart(df[["share_ai", "share_human"]], height=180)
    h[2].caption("Cumulative reward")
    h[2].line_chart(df[["reward"]], height=180)

# ---------------------------------------------------------------------------------------------- alerts + decisions
left, right = st.columns([1, 1])
with left:
    st.subheader("Alerts")
    al = call("get", f"/sessions/{ss.sid}/alerts") or []
    if not al:
        st.caption("No alert yet.")
    for x in reversed(al):
        with st.container(border=True):
            icon = "🛠" if x["type"] == "TECHNICAL" else "🚨"
            st.markdown(f"**{icon} {x['clock']} — {x['trigger']}** · {x['status']}")
            if x.get("whatif"):
                w = x["whatif"]
                st.write(f"What-if ({w['k']} futures, {w['horizon']:g} min): estimated gain of prudence "
                         f"**{w['estimated_gain']:+.1f}**, positive in {w['share_positive']:.0%} of futures → "
                         f"**{x['recommendation']}**")
            if x.get("explanation"):
                st.caption(x["explanation"])
with right:
    st.subheader("Last 20 decisions")
    dec = call("get", f"/sessions/{ss.sid}/decisions", params={"last": 20}) or []
    if dec:
        st.dataframe(pd.DataFrame(dec)[["clock", "contact_id", "decision_type", "action", "policy_used", "mode", "guardrail"]]
                     .iloc[::-1], hide_index=True, width="stretch", height=420)

# ---------------------------------------------------------------------------------------------- end of day
if s["finished"]:
    st.divider()
    st.subheader("End of day — same day, same customers")
    with st.spinner("Running the reference policies on the same day..."):
        c = call("get", f"/sessions/{ss.sid}/comparison")
    if c:
        rows = ([{"policy": "This session (your decisions)"} | c["this_session"]] if c["this_session"] else []) + c["reference"]
        t = pd.DataFrame(rows).rename(columns={"total_reward": "reward", "resolution_rate_instance": "resolved",
                                               "abandonment_rate": "abandon", "online_wait_p90": "wait p90 (min)"})
        st.dataframe(t.style.format({"reward": "{:.1f}", "resolved": "{:.1%}", "abandon": "{:.1%}", "wait p90 (min)": "{:.1f}"}),
                     hide_index=True, width="stretch")
        st.info(c["note"])

if ss.playing:
    time.sleep(0.4)
    st.rerun()
