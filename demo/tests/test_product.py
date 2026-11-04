"""Product dashboard backend: live days advance and chain in the fixed order; manager inbox (approve / refuse /
expiry without answer); every Performance number matches its source artifact; protected seeds are refused.

The inbox tests use the natural proposal of PPO V3 on the isolated DEV day 9001 with a test-only gain threshold
(tests/hil_days.py): with the frozen supervisor no demo day produces a proposal (reports/hitl_reintegration_validation.md).
It never appears on the live page, which runs 9010-9099 in the fixed SCHEDULE order with PPO V3.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import numpy as np
import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
os.environ["DEMO_LIVE_AUTOSTART"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import product.server as server  # noqa: E402
from api.session import RD, SeedRefused, frozen_inputs  # noqa: E402
from callverse_workforce.phase_e import evaluation as EV  # noqa: E402
from callverse_workforce.phase_e.scenarios import FAMILIES  # noqa: E402
from product import performance as PF  # noqa: E402
from hil_days import proposal_day  # noqa: E402
from product.live import CALENDAR, SCHEDULE, LiveDay, LiveOperations, day_date, day_title  # noqa: E402


def reference(seed, family, cell):
    model, rule, cfg = frozen_inputs()
    day = RD.DaySpec(family, RD.MIXTURE_CELLS[cell], seed)
    return RD.AE.run_agent_day(day, model, cfg, rule, RD.BASE_PATH, keep_audit=True)  # what run_demo.py runs


def until_pending(day: LiveDay, minutes: float = 1.0):  # the live clock ticks 1.5 min
    while not day.finished:
        day.step(minutes)
        if day.pending():
            return day.pending()
    raise AssertionError("no proposal on this day")


# ---------------------------------------------------------------------------------------------- schedule and seeds
def test_schedule_is_fixed_in_advance():
    assert [s for s, _, _ in SCHEDULE] == list(range(9010, 9100))
    assert all(f == FAMILIES[i % 8] and c == (i // 8) % 4 for i, (_, f, c) in enumerate(SCHEDULE))
    assert SCHEDULE[:3] == ((9010, "NORMAL", 0), (9011, "SUMMER", 0), (9012, "RAMADAN", 0))


def test_calendar_dates_are_distinct_and_labels_plain():
    dates = [day_date(i) for i in range(len(SCHEDULE))]
    assert len(set(dates)) == len(SCHEDULE)
    assert [day_title(i) for i in range(3)] == ["Tuesday 7 April 2026 · normal day", "Wednesday 1 July 2026 · summer high season",
                                                "Monday 23 February 2026 · Ramadan"]
    ramadan = [d for d, (_, f, _) in zip(dates, SCHEDULE) if f == "RAMADAN"]
    assert min(ramadan).isoformat() >= "2026-02-18" and max(ramadan).isoformat() <= "2026-03-19"  # Ramadan 2026
    codes = {f for f in CALENDAR} | {"seed", "cell"}
    for i in range(len(SCHEDULE)):
        assert not any(c in day_title(i) for c in codes) and str(SCHEDULE[i][0]) not in day_title(i)


def test_product_views_never_expose_seed_cell_or_family():
    ops = LiveOperations(schedule=SCHEDULE[:1])
    server.LIVE = ops
    client = TestClient(server.app)
    ops.tick(90)
    blob = " ".join(client.get(p).text for p in ("/live/state", "/live/charts", "/live/feed", "/live/alerts", "/live/inbox",
                                                  "/live/audit"))  # Performance shows family labels only (see page)
    for word in ("9010", '"seed"', '"cell"', "h0_m1_p0", '"family"', "NORMAL\"", "AI_DEGRADATION\""):
        assert word not in blob, word


@pytest.mark.parametrize("seed", [2000, 2500, 2999, 3500, 3769, 4000, 4089])
def test_protected_seeds_refused(seed):
    with pytest.raises(SeedRefused, match="protected"):
        LiveOperations(schedule=[(seed, "NORMAL", 0)])
    with pytest.raises(SeedRefused, match="protected"):
        LiveDay(0, seed, "NORMAL", 0)
    assert TestClient(server.app).post("/sessions", json={"family": "NORMAL", "seed": seed}).status_code == 403


@pytest.mark.parametrize("seed", [9000, 9004, 9009, 1700])
def test_live_page_uses_9010_to_9099_only(seed):
    with pytest.raises(SeedRefused, match="9010-9099"):
        LiveOperations(schedule=[(seed, "NORMAL", 0)])


def test_choosing_a_day_type_starts_the_next_day_of_that_type_in_fixed_order():
    ops = LiveOperations()
    server.LIVE = ops
    client = TestClient(server.app)
    types = client.get("/live/types").json()
    assert [t["code"] for t in types] == list(CALENDAR)
    r = client.post("/live/start", json={"family": "RAMADAN"}).json()
    assert (ops.day.seed, r["day_title"], ops.chain) == (9012, "Monday 23 February 2026 · Ramadan", False)
    client.post("/live/start", json={"family": "RAMADAN"})
    assert ops.day.seed == 9020  # the 2nd Ramadan day of SCHEDULE, whatever the 1st showed
    client.post("/live/start", json={"family": "NORMAL"})
    assert ops.day.seed == 9018  # 9010 (1st normal day) was already used at start-up
    assert client.post("/live/start", json={"family": "NOPE"}).status_code == 404
    ops.day.finished = True  # a chosen day stops at its end instead of chaining
    ops.tick(30)
    assert ops.day.seed == 9018
    assert client.post("/live/speed", params={"x": 4}).json() == {"speed": 4.0} and ops.speed == 4.0


def test_lab_accepts_unseen_live_days():
    r = TestClient(server.app).post("/sessions", json={"family": "WORST_DAY", "seed": 9099, "cell": 3})
    assert r.status_code == 200


# ---------------------------------------------------------------------------------------------- live days
def test_live_advances_and_chains_days_in_fixed_order():
    ops = LiveOperations()
    server.LIVE = ops
    client = TestClient(server.app)  # no lifespan: the background clock stays off, the test drives tick()
    s0 = client.get("/live/state").json()
    assert (s0["day_title"], s0["clock"], s0["day_number"], s0["status"]) == \
        ("Tuesday 7 April 2026 · normal day", "08:00", 1, "Normal: PPO routing")
    clocks = []
    while ops.index == 0:
        ops.tick(30)
        clocks.append(ops.day.clock)
        if ops.index == 0 and not ops.day.finished:
            assert client.get("/live/state").json()["kpis"]["contacts_handled"] > 0
    assert clocks == sorted(clocks[:-1]) + [0.0]  # the clock only moves forward, then the next day starts at 08:00
    first = ops.history[0]
    assert (first.seed, first.family, first.cell, first.finished) == (9010, "NORMAL", 0, True)
    ref = reference(9010, "NORMAL", 0)
    assert first.state()["action_hash"] == ref["action_hash"] and first.cumulative_reward() == ref["total_reward"]
    s1 = client.get("/live/state").json()
    assert (ops.day.seed, s1["day_title"], s1["day_number"], s1["clock"]) == \
        (9011, "Wednesday 1 July 2026 · summer high season", 2, "08:00")
    ops.tick(60)
    audit = client.get("/live/audit").json()
    assert {d["day"] for d in audit["decisions"]} == {day_title(0), day_title(1)}
    assert len([d for d in audit["decisions"] if d["day"] == day_title(0)]) == len(first.actions)
    feed = client.get("/live/feed", params={"last": 3}).json()
    assert len(feed) == 3 and re.match(r"^\d\d:\d\d · \w+ · .+ · AI confidence \d\.\d\d → ", feed[-1]["text"])
    ch = client.get("/live/charts").json()
    assert ch["alert_threshold"] == frozen_inputs()[2].t_ai and ch["arrivals"] and ch["routing"] and ch["queue"]
    assert client.post("/live/pause").json() == {"paused": True, "phase": "pause"} and ops.paused
    assert client.post("/live/resume").json() == {"paused": False, "phase": "en_cours"} and not ops.paused


# ---------------------------------------------------------------------------------------------- manager inbox
@pytest.mark.parametrize("answer,mode,status", [("approve", "TEMPORARY_PRUDENCE", "approved by you"),
                                                 ("refuse", "NORMAL_PPO", "refused by you")])
def test_inbox_answer_by_the_manager(answer, mode, status):
    ops = LiveOperations(schedule=SCHEDULE[:1])
    ops.day = proposal_day()  # natural proposal, real PPO V3 (see docstring)
    server.LIVE = ops
    client = TestClient(server.app)
    reply = lambda c: {"run_id": c["run_id"], "request_id": c["request_id"], "decision": answer, "expected_version": c["version"]}
    not_yet = {"run_id": ops.day.id, "request_id": "Q001", "version": 1}
    assert client.post("/live/manager", json=reply(not_yet)).status_code == 404  # never issued
    card = ops.day.pending()
    assert card["status"] == "waiting" and card["expires_at"] == RD.clock(ops.day.inbox.requests[card["request_id"]].sent_t + 5)
    assert client.get("/live/state").json()["inbox"]["request_id"] == card["request_id"]
    r = client.post("/live/manager", json=reply(card))  # the proposal shown, identified (run, request, version)
    assert r.status_code == 200
    assert client.post("/live/manager", json=reply(card)).status_code == 409  # answered once only
    ops.day.step(3)
    assert ops.day.agent.mode.value == mode and ops.day.pending() is None
    hist = client.get("/live/inbox").json()["history"]
    assert hist[-1]["status"] == status and hist[-1]["answered_at"] == r.json()["answered_at"]
    assert client.get("/live/alerts").json()[-1]["outcome"] == status


def test_inbox_unanswered_proposal_expires_and_is_never_approved():
    """No automatic approval any more: a proposal nobody answers expires at its deadline (frozen 5 min) and activates
    nothing; the day goes on with PPO V3 and the usual mask (same day replayed with a refusal: same routing)."""
    day = proposal_day()
    rid = day.pending()["request_id"]
    while not day.finished:
        day.step(37)
    final = day.card(rid)
    assert final["status"] == "expired" and final["answer"]["decision"] == "EXPIRE" and not final["answer"]["by_person"]
    assert final["answered_at"] == RD.clock(day.inbox.requests[rid].sent_t + 5)
    m = day.agent.memory
    assert not any(e["event"] == "activated" for e in m.records("InterventionEvent"))
    assert not m.records("PrudencePeriod") and not any("final_mask" in r for r in m.records("DecisionRecord"))
    assert {r["policy_used"] for r in m.records("DecisionRecord")} == {"PPO"}


# ---------------------------------------------------------------------------------------------- performance page
def test_every_performance_number_matches_its_artifact():
    p = server.perf()
    prim, stab, fam, v2 = PF.read("primary"), PF.read("stability"), PF.read("by_family"), PF.read("v2")
    o = PF.read("overall_kpi")
    assert p["n_days"] == 240 == prim["n_days"]
    for k in ("mean", "lo", "hi"):
        assert p["reward"]["ppo_minus_rule"][k] == prim["ppo_minus_rule"][k]
        assert p["reward"]["ppo_minus_aifirst"][k] == prim["ppo_minus_aifirst"][k]
    assert (p["reward"]["ppo_mean"], p["reward"]["rule_mean"], p["reward"]["margin"]) == \
        (prim["ppo_mean_reward"], prim["rule_mean_reward"], prim["margin"])
    assert p["reward"]["verdict"] == "V1.1 FINAL — PPO NON-INFERIOR TO RULEPOLICY"
    v = PF.per_day_values()["total_reward"]  # the pre-registered interval is reproduced exactly from per_day.json
    re_ = EV.paired_bootstrap(EV.paired_diff(v["PPO"], v["RulePolicy"]), key=1)
    assert {k: re_[k] for k in ("mean", "lo", "hi")} == p["reward"]["ppo_minus_rule"]
    assert (round(prim["ppo_minus_rule"]["mean"], 2), round(prim["ppo_minus_rule"]["lo"], 2),
            round(prim["ppo_minus_rule"]["hi"], 2)) == (-4.90, -13.32, 3.46)
    pol = {"PPO": "PPO", "RulePolicy": "RulePolicy", "AIFirstPolicy": "AIFirstPolicy"}
    for x in p["kpis"]:
        for name, key in pol.items():
            ref = o[key]
            for part in PF.OVERALL_KEY[x["key"]]:
                ref = ref[part]
            assert x["mean"][name] == pytest.approx(ref, rel=1e-12, abs=1e-12)  # reported overall means
        for b in PF.BASELINES:
            d = np.array(EV.paired_diff(PF.per_day_values()[x["key"]]["PPO"], PF.per_day_values()[x["key"]][b]))
            assert x["diff"][b]["mean"] == pytest.approx(d.mean(), abs=1e-12) and x["diff"][b]["lo"] <= x["diff"][b]["hi"]
    for f in p["families"]:
        assert {k: f[k] for k in ("mean", "lo", "hi", "n_days")} == {k: fam[f["family"]]["ppo_minus_rule"][k]
                                                                    for k in ("mean", "lo", "hi", "n_days")}
    got = {f["family"]: round(f["mean"], 1) for f in p["families"]}
    assert (got["WORST_DAY"], got["NORMAL"], got["AI_DEGRADATION"], got["RAMADAN"]) == (76.8, -34.2, -49.2, -58.2)
    assert (p["stability"]["noninferior"], p["stability"]["n"], p["stability"]["seed_sd"], p["stability"]["label"]) == \
        (stab["noninferior_seed_count"], stab["n_seeds"], stab["seed_sd"], "TRAINING STABILITY: STABLE")
    assert p["stability"]["operational_model"]["mean"] == stab["per_seed"][0]["mean"]
    assert p["aifirst_agreement"] == prim["aifirst_agreement_mean"]
    assert p["phase_f"]["labels"] == ["PHASE F RUNTIME — IMPLEMENTED AND VALIDATED",
                                      "PHASE F EMERGENCY ESCALATION — NOT SUPPORTED BY DEV", "PHASE F TEST — NOT OPENED"]
    assert p["v2"]["gate"] == v2["gate"]["verdict"] == "PPO V2 TRAINING NOT YET JUSTIFIED"
    assert p["v2"]["h1_share"] == {c: v2["sets"][f"primary_{c}"]["h1_share"] for c in ("B1", "B2")}
    text = " ".join(p["summary"])
    for needle in ("-4.90", "-13.32", "+3.46", "5/5", f"{-p['kpis'][1]['diff']['RulePolicy']['mean']:.0f} fewer human minutes",
                   "Worst day (overload), Summer / high season", "Normal / off-season, AI degradation, Ramadan", "99%"):
        assert needle in text, needle
    for name in PF.SOURCES.values():
        assert (PF.ROOT / name).is_file(), name
