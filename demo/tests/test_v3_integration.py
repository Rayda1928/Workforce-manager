"""PPO V3 Risk-Aware in the dashboard: the real checkpoint is loaded (path, SHA-256, MaskablePPO, 43-D observation, masks),
every decision shown as PPO comes from it, a broken checkpoint blocks the demo (no silent fallback), and the business
KPIs reconcile with the simulator's ground truth at closing. Demo seeds 9010-9099 only (fixed SCHEDULE)."""

from __future__ import annotations

import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

DEMO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEMO))
os.environ["DEMO_LIVE_AUTOSTART"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

import product.server as server  # noqa: E402
from api import model_v3 as V3  # noqa: E402
from api.session import RD, DemoSession  # noqa: E402
from callverse_workforce.agent.actions import V1_1_REGISTRY  # noqa: E402
from callverse_workforce.encoding import ObservationEncoder  # noqa: E402
from callverse_workforce.phase_e.scenarios import day_config  # noqa: E402
from callverse_workforce.phase_e.training import PPORoutingPolicy  # noqa: E402
from callverse_workforce.phase_d.grid import MIXTURE_CELLS  # noqa: E402
from callverse_workforce.twin.runner import run_simulation  # noqa: E402
from product import business as B  # noqa: E402
from product import monitoring as M  # noqa: E402
from product.live import SCHEDULE, LiveDay, LiveOperations  # noqa: E402

SHA = "36b4659c84a996d9d6f46117843ff23a87bb3c7e59785644e4fc2c67fdd56fe5"


def full_day(i: int) -> LiveDay:
    seed, fam, cell = SCHEDULE[i]
    d = LiveDay(i, seed, fam, cell)
    while not d.finished:
        d.step(60)
    return d


@pytest.fixture(scope="module")
def normal():
    return full_day(0)  # 9010 NORMAL


# ---------------------------------------------------------------------------------------------- A. model
def test_checkpoint_path_sha_and_load():
    p = Path(V3.checkpoint())
    assert p == DEMO / "models" / "ppo_v3_risk_aware" / "step_2700000.zip" and p.is_file()
    assert V3.card()["sha256"] == SHA
    m = V3.model()
    from callverse_workforce.phase_e.smdp import SMDPMaskablePPO

    assert isinstance(m, SMDPMaskablePPO) and m.observation_space.shape == (43,) and m.action_space.n == 4
    s = V3.status()
    assert s["ok"] and s["checkpoint"] == "demo/models/ppo_v3_risk_aware/step_2700000.zip" and s["observation_dim"] == 43


def test_observation_contract_and_action_order():
    enc = ObservationEncoder()
    assert enc.dim == 43 and enc.describe()[23]["name"] == "ai_resolution_score"
    assert [V1_1_REGISTRY.by_index(i).action_id for i in range(4)] == list(V3.ACTIONS) == list(B.ACTIONS)


def test_predictions_respect_masks_and_match_probabilities():
    """200 real decision points of a demo day: encoded state (43-D, score IA at index 23), recorded mask and random masks."""
    s = DemoSession("SUMMER", 9011, 0)
    rng = np.random.default_rng(0)
    for _ in range(200):
        s._observe()
        s.now = s.dp.timestamp
        percept = s.perception.percept(s.dp)
        vec = s.agent.state_builder.build(percept).vector
        assert vec.shape == (43,) and vec[23] == pytest.approx(percept.observation.ai_resolution_score)
        for mask in (list(percept.action_mask.valid), [bool(x) for x in rng.random(4) < 0.5]):
            mask = mask if any(mask) else [False, True, False, False]
            x = V3.proposal(vec, mask)
            assert mask[V3.ACTIONS.index(x["action"])]  # never a masked action
            pr = x["probs"]
            assert sum(pr.values()) == pytest.approx(1.0, abs=1e-5)
            assert all(pr[a] < 1e-6 for a, ok in zip(V3.ACTIONS, mask) if not ok)
            assert x["action"] == max(pr, key=pr.get)  # deterministic predict = argmax of the masked distribution
        out = s.agent.route(percept)
        assert out.policy_used == "PPO" and out.action == V3.proposal(vec, list(percept.action_mask.valid))["action"]
        s.actions.append(out.action)
        s.dp = s.executor.execute(out.action).next_decision


def test_every_ppo_decision_is_the_checkpoint_output(normal):
    recs = normal.agent.memory.records("DecisionRecord")
    ppo = [(r, p) for r, p in zip(recs, normal.percepts) if r["policy_used"] == "PPO"]
    assert ppo and all(p["ppo"]["action"] == r["action"] for r, p in ppo)
    assert normal.agent.policy.get_policy_metadata().model_sha256 == SHA
    assert M.decisions(normal)["ppo_ecarts"] == 0


def test_same_actions_as_the_v3_evaluation_pipeline():
    """PPO alone in the dashboard session = PPORoutingPolicy + run_simulation (the V3 DEV evaluation code path)."""
    seed, fam, cell = SCHEDULE[3]
    s = DemoSession(fam, seed, cell, policy="ppo")
    while not s.finished:
        s.step(120)
    base = RD.AE._base(RD.BASE_PATH)
    ref = run_simulation(day_config(base, fam, MIXTURE_CELLS[cell]), PPORoutingPolicy(V3.model()), seed=seed)
    assert s.actions == [d.action.value for d in ref.decisions]


def test_broken_checkpoint_blocks_the_demo(monkeypatch):
    real = V3.card()
    monkeypatch.setattr(V3, "card", lambda: real | {"sha256": "0" * 64})
    with pytest.raises(V3.ModelUnavailable, match="SHA-256"):
        V3.checkpoint()
    with pytest.raises(V3.ModelUnavailable):
        DemoSession("NORMAL", 9010, 0)
    assert V3.status()["ok"] is False
    monkeypatch.setattr(server, "LIVE", None)
    c = TestClient(server.app)
    assert c.get("/biz/model").json()["ok"] is False
    r = c.get("/biz/overview")
    assert r.status_code == 503 and "PPO V3 indisponible" in r.json()["detail"]


# ---------------------------------------------------------------------------------------------- B/C. simulation and KPIs
def test_issues_partition_and_temporal_consistency():
    seed, fam, cell = SCHEDULE[4]  # AI_DEGRADATION
    d = LiveDay(4, seed, fam, cell)
    d.step(180)  # 11:00
    assert all(e["t"] <= d.clock + 1e-9 for evs in d.contact_events.values() for e in evs)  # nothing from the future
    x = B.issues(d)
    assert x["recus"] == x["termines"] + x["actifs"]
    assert x["termines"] == x["confirmees"] + x["ia_apparentes"] + x["fausses_ia"] + x["abandons"] + x["autres_echecs"]
    assert M.retrospective(d) == {"disponible": False} and M.cloture(d)["terminee"] is False
    cid = d.percepts[0]["contact_id"]
    assert M.explorer(d, cid)["verite"] is None  # ground truth never shown during the day


def test_end_of_day_reconciles_with_ground_truth(normal):
    d = normal
    x = B.issues(d)
    truth = Counter(c.outcome.value for c in d.result.contacts)
    ev = Counter(e.event_type.value for e in d.result.events)
    assert x["recus"] == len(d.result.contacts) and x["actifs"] == truth["UNFINISHED"]
    assert x["confirmees"] == truth["RESOLVED_HUMAN"] + truth["RESOLVED_CALLBACK"]
    assert x["par_rappel"] == truth["RESOLVED_CALLBACK"] and x["abandons"] == truth["ABANDONED"]
    # an apparent AI resolution is either correct or a false resolution not discovered before closing
    assert x["ia_apparentes"] == truth["RESOLVED_AI"] + ev["FALSE_AI_SETTLED_AT_HORIZON"]
    assert x["fausses_ia"] == ev["FALSE_AI_DISCOVERED"]
    assert B._human_minutes(d) == pytest.approx(d.metrics["human_busy_minutes"], abs=1e-6)
    r = M.retrospective(d)
    assert r["resolution_correcte_racine"] == d.metrics["resolution_rate_root"]
    assert r["correctes"] == truth["RESOLVED_AI"] + truth["RESOLVED_HUMAN"] + truth["RESOLVED_CALLBACK"]
    k = B.kpis(d)
    assert k["abandon"]["value"] == x["abandons"] / x["recus"] == d.metrics["abandonment_rate"]


def test_actions_and_callbacks(normal):
    d = M.decisions(normal)
    pa = {a["action"]: a["decisions"] for a in d["par_action"]}
    assert pa["AI"] > 0 and pa["HUMAN"] > 0 and pa["CALLBACK"] > 0 and sum(pa.values()) == d["decisions"]
    assert d["humain_ia_autorisee"] > 0  # PPO V3 freely chooses HUMAN while AI is allowed
    cb = B.rappels(normal)
    assert cb["programmes"] == cb["resolus"] + cb["echoues"] + cb["ouverts"] == pa["CALLBACK"]
    assert cb["echoues"] == cb["max_tentatives"] + cb["expires"] + cb["perdus"] + cb["echeance"]
    truth = Counter(c.outcome.value for c in normal.result.contacts)
    assert cb["resolus"] == truth["RESOLVED_CALLBACK"] and cb["max_tentatives"] == truth["CALLBACK_FAILED"]
    w = M.effectifs(normal)
    p = w["parametres_rappel"]
    cfg = normal.env.config.callback
    assert (p["probabilite_reponse"], p["tentatives_max"], p["fenetre_min"], p["delai_relance_min"]) == (
        cfg.b1_5.answer_probability, cfg.b1_5.max_attempts, cfg.b1_5.max_delay_minutes, cfg.retry_delay_minutes)
    assert w["planning"] == 8 and w["decisions_humain"] == w["humain_conseiller_libre"] + w["humain_sans_conseiller_libre"]


def test_unfinished_at_closing_matches_simulator():
    for i in range(len(SCHEDULE)):  # first scheduled day with an unfinished contact (late HUMAN routing)
        d = full_day(i)
        c = M.cloture(d)
        assert c["coherent"], (i, c)
        if c["n"]:
            break
    else:
        pytest.skip("no unfinished contact on the demo days")
    row = c["liste"][0]
    assert row["verite"] == "Non terminé à la fermeture" and row["etat_fermeture"]
    det = M.explorer(d, row["contact"])
    assert det["non_termine_fermeture"] and det["etat_actuel"].startswith("Non terminé à la fermeture")
    assert next(r for r in B.contact_rows([d]) if r["identifiant"] == row["contact"])["etat"] == "Non terminé à la fermeture"


def test_explanations_state_observed_facts(normal):
    for r, p in zip(normal.agent.memory.records("DecisionRecord"), normal.percepts):
        txt = M.interpretation(r["action"], p)
        h = int(p["obs"]["humans_available"])
        if sum(p["mask"]) > 1 and p["mask"][0]:
            assert f"{p['ai_confidence'] * 100:.0f} %" in txt
            assert (f"{h} conseiller(s) disponible(s)" in txt) if h else ("aucun conseiller" in txt)
        assert "PPO V3" in txt or sum(p["mask"]) == 1 or not p["mask"][0]


# ---------------------------------------------------------------------------------------------- E. reproducibility
def test_same_seed_same_day(normal):
    again = full_day(0)
    assert again.actions == normal.actions
    assert dict(again.contact_events) == dict(normal.contact_events)
    assert [p["ppo"] for p in again.percepts] == [p["ppo"] for p in normal.percepts]
    assert again.metrics == normal.metrics


def test_seed_choice_reset_and_advance():
    ops = LiveOperations(idle=True)
    seeds = [x["seed"] for x in ops.seeds("SUMMER")]
    assert seeds and all(9010 <= s <= 9099 for s in seeds)
    ops.start_family("SUMMER", seeds[1])
    assert (ops.day.seed, ops.day.family) == (seeds[1], "SUMMER")
    with pytest.raises(LookupError):
        ops.start_family("SUMMER", 9010)  # 9010 is a NORMAL day
    with pytest.raises(LookupError):
        ops.advance(15)  # only on a paused day
    ops.paused = True
    ops.advance(15)
    assert ops.day.clock == 15 and ops.phase() == "pause"
    ops.reset()
    assert ops.phase() == "pret" and ops.history[-1].seed == seeds[1]
