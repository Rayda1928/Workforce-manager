"""Demo API tests: endpoints, live manager (approve / refuse), technical fallback, seed policy, and exact equivalence
with agent.evaluation.run_agent_day under the simulated manager (PPO V3). The live-manager test is a mechanism test: PPO V3
never triggers a proposal on the demo days, so that path is driven by a controlled stub policy (tests/stub_policy.py, always HUMAN), never the V1 checkpoint."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))

from fastapi.testclient import TestClient  # noqa: E402

import run_demo as RD  # noqa: E402
from api.app import app  # noqa: E402
from api import app as lab  # noqa: E402
from api.session import DemoSession, frozen_inputs  # noqa: E402
from stub_policy import FixedActionStub  # noqa: E402

ALERT_DAY = {"family": "AI_DEGRADATION", "seed": 9004, "cell": 2}


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def new(client, **kw):
    r = client.post("/sessions", json=kw)
    assert r.status_code == 200, r.text
    return r.json()["session_id"]


def run_until(client, sid, cond, minutes=30, max_steps=60):
    for _ in range(max_steps):
        s = client.post(f"/sessions/{sid}/step", params={"minutes": minutes}).json()
        if cond(s):
            return s
    raise AssertionError("condition never reached")


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


@pytest.mark.parametrize("seed", [2000, 2240, 2999, 3500, 3769, 4000, 4080, 4089])
def test_protected_seeds_refused(client, seed):
    r = client.post("/sessions", json={"family": "NORMAL", "seed": seed})
    assert r.status_code == 403 and "protected" in r.json()["detail"]


@pytest.mark.parametrize("seed", [1680, 1761, 5000, 8999, 9100])
def test_unlisted_seeds_refused(client, seed):
    assert client.post("/sessions", json={"family": "NORMAL", "seed": seed}).status_code == 403


def test_simulated_manager_reproduces_run_demo_exactly(client):
    sid = new(client, policy="agent", manager="simulated", **ALERT_DAY)
    s = client.get(f"/sessions/{sid}/state").json()
    assert s["agent_state"] == "NORMAL_PPO" and s["clock"] == "08:00" and s["decisions"] == 0
    s = run_until(client, sid, lambda s: s["finished"], minutes=37, max_steps=40)
    model, rule, cfg = frozen_inputs()
    day = RD.DaySpec(ALERT_DAY["family"], RD.MIXTURE_CELLS[ALERT_DAY["cell"]], ALERT_DAY["seed"])
    ref = RD.AE.run_agent_day(day, model, cfg, rule, RD.BASE_PATH, keep_audit=True)  # exactly what run_demo.py runs
    assert s["action_hash"] == ref["action_hash"]
    assert s["cumulative_reward"] == ref["total_reward"]
    assert s["routed_by"] == ref["agent"]["routed_by"]
    series = client.get(f"/sessions/{sid}/series").json()
    assert series and abs(series[-1]["reward"] - ref["total_reward"]) < 25  # running reward tracks the final score
    al = client.get(f"/sessions/{sid}/alerts").json()
    assert [a["status"] for a in al if a["type"] == "EMERGENCY"] == ["KEEP_PPO (no request)"] * 2  # PPO V3 day
    assert all(a["whatif"] and a["explanation"] for a in al)
    dec = client.get(f"/sessions/{sid}/decisions", params={"last": 5}).json()
    assert len(dec) == 5 and {"clock", "action", "policy_used"} <= set(dec[0])
    assert client.post(f"/sessions/{sid}/manager", json={"decision": "approve"}).status_code == 409  # not live
    c = client.get(f"/sessions/{sid}/comparison").json()
    assert c["this_session"]["total_reward"] == ref["total_reward"] and len(c["reference"]) == 4 and "240 days" in c["note"]
    assert c["reference"][0]["total_reward"] == ref["total_reward"]


@pytest.mark.parametrize("answer,after", [("approve", "TEMPORARY_PRUDENCE"), ("refuse", "NORMAL_PPO")])
def test_live_manager_pauses_then_applies_answer(client, answer, after):
    s = DemoSession(ALERT_DAY["family"], ALERT_DAY["seed"], ALERT_DAY["cell"], "agent", "live",
                    mechanism_policy=FixedActionStub("HUMAN"))
    lab.SESSIONS[s.id] = s
    sid = s.id
    assert client.post(f"/sessions/{sid}/manager", json={"decision": answer}).status_code == 409  # nothing pending
    s = run_until(client, sid, lambda s: s["paused_for_manager"])
    assert s["agent_state"] == "WAITING_MANAGER_APPROVAL" and s["pending_request"]["recommendation"].startswith("RECOMMEND")
    n, clock = s["decisions"], s["clock"]
    s = client.post(f"/sessions/{sid}/step", params={"minutes": 30}).json()
    assert s["decisions"] == n and s["clock"] == clock and s["paused_for_manager"]  # paused: nothing advances
    r = client.post(f"/sessions/{sid}/manager", json={"decision": answer})
    assert r.status_code == 200 and r.json()["answered_at"] == clock
    s = client.post(f"/sessions/{sid}/step", params={"minutes": 5}).json()
    assert s["agent_state"] == after and not s["paused_for_manager"] and s["decisions"] > n
    status = [a["status"] for a in client.get(f"/sessions/{sid}/alerts").json() if a["type"] == "EMERGENCY"][-1]
    assert status == ("manager APPROVE" if answer == "approve" else "manager REJECT")
    if answer == "approve":
        s = run_until(client, sid, lambda s: s["agent_state"] == "NORMAL_PPO", minutes=10, max_steps=6)
        assert s["routed_by"]["RULE_PRUDENCE"] > 0  # prudence happened, then automatic return to PPO


def test_ppo_failure_triggers_technical_fallback_and_recovery(client):
    sid = new(client, family="NORMAL", seed=9000, cell=0, policy="agent", manager="simulated")
    client.post(f"/sessions/{sid}/step", params={"minutes": 120})
    o = client.post(f"/sessions/{sid}/fail-ppo", params={"minutes": 30}).json()
    assert o["outage_from"].startswith("10:")
    s = client.post(f"/sessions/{sid}/step", params={"minutes": 10}).json()
    assert s["agent_state"] == "TECHNICAL_FALLBACK" and s["active_policy"] == "RULE_TECH_FALLBACK"
    assert s["ppo_outage_until"] is not None
    assert all(d["policy_used"] == "RULE_TECH_FALLBACK" for d in client.get(f"/sessions/{sid}/decisions", params={"last": 3}).json())
    s = run_until(client, sid, lambda s: s["agent_state"] == "NORMAL_PPO", minutes=5, max_steps=12)
    assert s["routed_by"]["RULE_TECH_FALLBACK"] > 0
    phases = [a["status"] for a in client.get(f"/sessions/{sid}/alerts").json() if a["type"] == "TECHNICAL"]
    assert phases == ["start", "end"]


def test_rule_session_labels_and_no_ppo_to_fail(client):
    sid = new(client, family="NORMAL", seed=9000, cell=0, policy="rule", manager="simulated")
    s = client.post(f"/sessions/{sid}/step", params={"minutes": 30}).json()
    assert s["active_policy"] == "RulePolicy" and s["decisions"] > 0
    assert client.post(f"/sessions/{sid}/fail-ppo").status_code == 409


def test_unknown_session_and_bad_input(client):
    assert client.get("/sessions/nope/state").status_code == 404
    assert client.post("/sessions", json={"family": "NOPE", "seed": 9000}).status_code == 422
    assert client.post("/sessions", json={"family": "NORMAL", "seed": 9000, "policy": "x"}).status_code == 422
