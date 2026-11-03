# CallVerse Workforce Manager — demos

Two demos of the frozen agent (PPO `e1_s500` + the Phase F supervision loop) on one Digital Twin day.
**They are demonstrations, not experiments: no result or performance claim comes from them.** The validated evidence
is the pre-registered final test V1.1 (240 days, `reports/final_test_v1_1_report.md`) and the Phase F and V2 verdicts.

Both demos use the project code read-only: nothing under `src/`, `tests/`, `scripts/`, `configs/`, `docs/` or
`artifacts/` is written.

## Installation sur un autre PC (Windows, Python 3.12)

```powershell
git clone https://github.com/Rayda1928/Workforce-manager.git callverse-workforce-rl
cd callverse-workforce-rl
py -3.12 -m venv demo\.venv
demo\.venv\Scripts\python.exe -m pip install -r demo\requirements.txt
"$PWD\src" | Out-File -Encoding ascii demo\.venv\Lib\site-packages\callverse_src.pth
powershell -ExecutionPolicy Bypass -File demo\run_dashboard.ps1     # puis http://localhost:8501
```
The repository versions only the frozen artifacts the demo reads (about 27 MB: the PPO `e1_s500` checkpoint, the
Phase F selection, the frozen RulePolicy, the V1.1 final-test outputs and the V2 headroom summary); the other
artifacts (training runs, logs, large evaluation data) stay local. The checkpoint path recorded in
`artifacts/final_test_v1_1/model_hashes.json` is absolute; `run_demo.model_path()` re-roots it on the current clone
and checks its recorded SHA-256, so the same frozen model is used on every PC. Check: `demo\.venv\Scripts\python.exe
-m pytest demo/tests -q`.

## Application métier « Ozone Voyages — Centre de relation client » (page unique)

```powershell
powershell -ExecutionPolicy Bypass -File demo\run_dashboard.ps1     # puis http://localhost:8501
```
ONE business page, entirely in French (`dashboard/metier/ozone.py`, data in `product/business.py`, `GET /biz/*`).
Layout: header, then « À surveiller » (manager validation, waiting requests) always visible, then one tab per subject, each
opened by a one-line explanation: 📊 Vue d'ensemble (12 indicators grouped as Demandes clients / Routage et assistant IA /
Conseillers / Rappels, plus a reading guide) · 📋 Demandes en direct · 👥 Historique clients · 📈 Activité et qualité ·
🛡️ Superviseur.

**Historique des clients et des contacts** (`GET /biz/historique/jours`, `GET /biz/historique/{date}`): for each day kept
in memory (up to 10), one tab per client and one per contact, with the successive routing decisions and who really handled
the contact (`traite_par`, from the recorded events). Ticking a row in either tab opens the client's full history
(`GET /biz/historique/{date}/{client}`): one card per contact, with every recorded decision and event. Rows are oldest
first, so new contacts are appended and a tick stays on its row. The Digital Twin has no customer identifier: a "client" is a contact
plus its possible recontact (`C00740` + `C00740-R1`), within one day, so most clients have a single contact. No customer
identity or repeat contact is invented.
- **Returns** (`retours` in `GET /biz/historique/{date}`, `business.retours`): clients who came back, share of discovered
  false AI resolutions followed by a return, outcome of the returns, who handled them, mean delay between the discovery and
  the return. In the Digital Twin a client only comes back after a discovered false AI resolution
  (`twin/digital_twin.py: _maybe_schedule_recontact`); the "Motif du retour" column shows the recorded outcome of the first
  contact, never an assumption.
- **Exports**: "⬇ Exporter (CSV)" for the clients tab, the contacts tab and the open client card (`;` separator, UTF-8
  with BOM, opens directly in a French Excel).
- **From a contact's path**: "🕘 Historique du client ↓" opens that client's card in the history section.
- **"Prise en charge par heure"** tab: contacts per arrival hour and per "Traité par" (filters applied).
- **Archive** (`product/archive.py`): each finished day is written to `demo/archive/historique/<date>.json` (or
  `DEMO_ARCHIVE_DIR`; in Docker the `historique` volume), so the history is still there after a restart (label
  "· archivée"). The 30 most recent days are kept; a replayed date replaces its file; interrupted days are not archived.

**Routing policy: PPO V3 Risk-Aware only.**
- **Checkpoint:** `demo/models/ppo_v3_risk_aware/step_2700000.zip`, with SHA-256 `36b4659c…fdd56fe5` checked at every
  load (`api/model_v3.py`).
- **Compatibility checks:** 43-D observation, AI score at index 23, AI / HUMAN / WAIT / CALLBACK order.
- **No other model:** no PPO V1, no version selector, no comparison. If V3 cannot be loaded, the page shows a blocking
  error and falls back to nothing.
- **Unchanged design:** the page is the V1 page of commit 549c345. Its only additions are the PPO V3 proposal shown in
  the journey when the supervisor's rule decided, the status « Non terminé à la fermeture », and the AI-failure wording
  of the supervisor card.
- **Outside the dashboard:** the technical Lab (`app.py`: policy selector and comparisons) is no longer registered. The
  terminal demo `run_demo.py` still runs PPO V1 and is not part of the dashboard.

Validation: `docs/dashboard_v3_validation.md`; demo script: `DEMO_GUIDE.md`.


| Zone | Contenu |
|---|---|
| **En-tête** | « Ozone Voyages — Centre de relation client », « Pilotage intelligent des demandes clients », « Simulation — Données synthétiques »; simulated time, scénario, day, simulation status, **politique active** (from the supervisor mode, = POLICY_BY_MODE) and supervisor state; the state-dependent command (Pause / Reprendre / Consulter le bilan) and **🎬 Préparer une démonstration** |
| **Indicateurs** | contacts reçus, décisions vers l'IA, taux de résolution observé, taux d'abandon, demandes en attente (online; pending callbacks stated separately), conseillers disponibles; then occupation, échecs IA at the last supervisor check (rate, failures and AI treatments on the same window), charge humaine cumulée, rappels programmés / résolus / échoués. Each card states its numerator / denominator or its observation time. Validation card only when the supervisor asks; « À surveiller » chips |
| **Suivi des demandes clients** | contacts, most recent first (Contact, Heure, Demande, Canal, Priorité = urgence estimée, Routage, Statut, Résultat observé, Attente), search + statut / routage / résultat filters; clicking a row opens the 7-step journey (demande reçue → analyse → charge du centre → décision de routage with the recorded mask and `policy_used` → orientation → traitement simulé, tagged « Parcours simulé par le Digital Twin » → résultat) |
| **Activité, routage et qualité de service** | contacts reçus / 15 min by channel; routing totals for the 4 actions (zeros kept); advisor occupation; online waiting vs pending callbacks; résolutions / abandons / échecs IA per 15 min |
| **Superviseur** | centre state and active policy, last check (AI failures, abandonment, queue) with the factual reason an alert did or did not fire, recent alerts and recommendations, journal on demand |

KPI definitions (recorded decisions, observable events or observed state only; a rate on an empty denominator is
« Indisponible »): `kpis()` in `product/business.py`. CALLBACK is a simulated routing path (no real call is made).

**Mode démonstration** (dialog): choose one of the 8 implemented scenarios; the day is selected automatically (the
next day of that type in the fixed order 9010–9099, shown before starting); speed Lente / Normale / Rapide (1 simulated
hour ≈ 40 / 20 / 10 s; decisions are identical at every speed, tested); Démarrer. Before the first start nothing runs
(`LiveOperations(idle=True)`). Restarting while a day runs requires ticking « Interrompre la journée en cours ».
At the end: « Consulter le bilan » (business summary of the day actually simulated, no comparison between policies).

Not shown in the business page by design: reward, confidence intervals, policy comparisons, the 240-day evaluation,
headroom, training details, artefact paths. The selected client is kept in the URL (`?client=`), so a browser
refresh keeps it; the day itself lives in the service and is never reset by a refresh.

## 0. Product dashboard: "Ozone Voyages Contact Centre — Workforce Manager" (earlier version, not registered)

```powershell
powershell -ExecutionPolicy Bypass -File demo\run_dashboard.ps1
```
Open **http://localhost:8501**. It starts on a running day with nothing to choose. The service (port 8000) runs
the live clock by itself; the dashboard is only a view of it. Ctrl+C stops both.

| Page | What it shows |
|---|---|
| **Live operations** (default) | header with the agency name, the simulated date and day label (for example *Tuesday 7 April 2026 · normal day*) and time, and the agent-status badge (green Normal: PPO routing · amber Analysing anomaly · red Waiting for manager · purple Temporary prudence · dark red Technical fallback). Then 8 KPI tiles for today so far, 4 live charts (new contacts per 15 min by channel; AI vs human routing per 15 min; human queue and longest wait; AI failure rate with the alert level as a dashed line), the plain-language routing feed, the alerts feed and the **manager inbox** (Approve / Refuse; without an answer the standard Phase F manager rule decides after 5 simulated minutes, and the card says so). Pause / Resume only |
| **Performance** | static, from the frozen final-test, Phase F and V2 artifacts (see §0.2). Verdict tiles, business indicators per day with 95% intervals, results by type of day (chart), the summary box, the supervision and V2 verdicts, and the list of sources |
| **Supervision & audit** | full decision log of the current and previous demo days (up to 10), with filters by day, time, channel, routed-to and decided-by, and CSV export; alert history; manager decisions; technical-fallback events; a "How the agent decides" diagram (fast loop and supervision loop) |
| **Admin** (small link at the bottom right, `/lab`) | the earlier Lab dashboard, unchanged: policy, seed (any of 9010–9099 for an unseen day), live manager, PPO-failure button. Seeds, cells and scenario codes appear only here |

### 0.1 Live days: fixed order, fixed calendar
- **Order (fixed in the code before any live day was run, `product/live.py: SCHEDULE`)**: seeds 9010, 9011, …, 9099.
  Day types follow the registry order (normal, summer, Ramadan, holidays/Omra, AI degraded, staff shortage, demand
  surge, peak overload), and the cell rotates every 8 days. No day is picked or skipped for what it shows. After the
  last day, the order starts again.
- **Calendar (`CALENDAR`)**: each day type has a realistic 2026 period. Ramadan days fall between 23 February and 15 March;
  summer high season from 1 July to 3 August; the peak overload between 10 and 20 August; school holidays and Omra between 21 and 31 December; and so on. All 90
  dates are distinct. The date and label are for display only: the agent never sees them, and it does not know in
  advance that a day is, for example, "AI service degraded".
- **Speed**: 1 simulated hour in about 20 s, so a day lasts about 4.5 min. While a proposal waits in the inbox, the
  clock slows to 1 simulated minute every 3 s, which leaves about 15 s to answer before the automatic answer. After
  the day closes, the next day starts after 6 s.
- **No answer = Phase F**: an unattended day gives exactly the decisions and score of `run_agent_day` (tested).

### 0.2 Where each Performance number comes from
All are read by `product/performance.py`; the file names are in `SOURCES`.

| Number | Source |
|---|---|
| Verdict, service score PPO − rule −4.90 [−13.32 ; +3.46], margin −30.4, PPO − AI-first, means | `artifacts/final_test_v1_1/paired_statistics/primary.json` (also recomputed exactly from `per_day.json` in a test) |
| 5/5 trainings non-inferior, seed SD, "STABLE", the live model's own result | `artifacts/final_test_v1_1/seed_stability/stability.json` |
| Automation rate, human minutes, abandonment, AI failures detected, resolution (means per day) | computed from `artifacts/final_test_v1_1/raw_results/per_day.json`; the means equal `scenario_results/overall_kpi.json` (tested) |
| 95% intervals of these indicators | **descriptive**, computed for this page from `per_day.json` with the frozen bootstrap (`phase_e.evaluation.paired_bootstrap`); not pre-registered |
| Results by type of day (Worst day +76.8, Normal −34.2, AI degradation −49.2, Ramadan −58.2, …) | `artifacts/final_test_v1_1/scenario_results/by_family.json` (descriptive) |
| 99% identical decisions to AI-first | `primary.json` (`aifirst_agreement_mean`) |
| Supervision verdicts | `reports/phase_f_dev_closure_report.md` |
| V2 headroom (1.5% / 0.75% of situations, "not yet justified", stable) | `artifacts/v2_headroom/dev/headroom_results.json` (primary analysis) |

"PPO" on that page means the **routing core**, which is what the final test validated (the day-level mean of the 5
trainings). The supervision layer was evaluated separately in Phase F, and the page says so.

## 1. Terminal demo — `run_demo.py`

Runs the whole day, then replays the agent's log line by line (routing, KPIs, alerts, what-if, manager, prudence,
return to PPO), then a same-day comparison with PPO alone, RulePolicy and AI-first.

```powershell
.venv\Scripts\python.exe demo\run_demo.py                          # AI_DEGRADATION 9004, cell 2 (approval path)
.venv\Scripts\python.exe demo\run_demo.py --seed 9001 --cell 0     # alerts, the what-if says KEEP_PPO
.venv\Scripts\python.exe demo\run_demo.py --family NORMAL --seed 9000 --pace 0.05
```
`--pace` = seconds between lines (0 = instant), `--no-compare` skips the comparison.
(`demo\.venv\Scripts\python.exe` works too; the two environments give identical results.)

## 2. Live dashboard — FastAPI + Streamlit (you are the manager)

### Setup (once)
A separate environment, so the main `.venv` is never modified:
```powershell
py -3.12 -m venv demo\.venv
demo\.venv\Scripts\python.exe -m pip install -r demo\requirements.txt
"$PWD\src" | Out-File -Encoding ascii demo\.venv\Lib\site-packages\callverse_src.pth
```
The `.pth` line makes `src/` importable from `demo/.venv`. It works the same way as an editable install, but
`pip install -e .` would rewrite `src/callverse_workforce_rl.egg-info`, and `src/` must stay untouched.

### Launch
```powershell
powershell -ExecutionPolicy Bypass -File demo\run_dashboard.ps1
```
This starts the API on http://127.0.0.1:8000 (interactive docs at `/docs`) and the dashboard on
**http://localhost:8501**. Ctrl+C stops both.

### API (`demo/api/`)
| Endpoint | What it does |
|---|---|
| `POST /sessions` | `{family, seed, cell, policy: agent / ppo / rule, manager: simulated / live}`. Seeds outside the allowed list are refused (403) |
| `POST /sessions/{id}/step?minutes=N` | advance the day N simulated minutes (in live mode it does not advance while a proposal waits) |
| `GET /sessions/{id}/state` | clock, agent state, active policy, KPIs, cumulative reward, pending proposal |
| `GET /sessions/{id}/decisions?last=N` | last N routing decisions |
| `GET /sessions/{id}/alerts` | emergencies with what-if result, recommendation, explanation, outcome; technical fallbacks |
| `GET /sessions/{id}/series` | chart data, one sample per 5 simulated minutes |
| `POST /sessions/{id}/manager` | `{decision: approve / refuse}` for the pending proposal (live mode only) |
| `POST /sessions/{id}/fail-ppo?minutes=N` | simulated PPO outage starting at the next contact |
| `GET /sessions/{id}/comparison` | end of day: this session + agent / PPO alone / RulePolicy / AI-first on the same day |
| `GET /health` | liveness |

A session runs exactly the loop of `agent.evaluation.run_agent_day`, advanced in chunks. With the simulated manager
it gives the same decisions (action hash) and the same reward as `run_demo.py`; a test checks this. The PPO-failure
button wraps the frozen policy so that `predict` raises during the outage. The agent's own `TECHNICAL_FALLBACK`
path then runs, and the agent returns to PPO at the first supervision check after the outage. The model itself is
only loaded, never changed.

### Dashboard panels
- **Sidebar:** demo day (3 presets or custom), policy, manager mode (live by default), speed (simulated minutes per
  tick), Start / Play / Pause / Step, outage length and *Simulate PPO failure*.
- **Top:** agent state in large coloured text (green = normal PPO, amber = emergency analysis, red = waiting for the
  manager or technical fallback, purple = temporary prudence), active policy, simulated clock, cumulative reward
  (simulator score, never visible to the agent), contacts routed.
- **Proposal panel** (live mode): appears when the agent asks for approval. The day is paused and **Approve** /
  **Refuse** are shown with the recommendation and the what-if gain.
- **KPI tiles + 6 live charts:** human queue, oldest human wait, abandonments in the last 30 min, observable AI
  failure rate, cumulative share of AI vs HUMAN routing, cumulative reward.
- **Alerts:** each emergency with its trigger value, the what-if estimate (K futures, gain, share of positive
  futures), the recommendation, the template explanation and its outcome (KEEP_PPO / manager APPROVE / REJECT /
  cancelled), plus technical-fallback start and end.
- **Decision log:** the last 20 decisions (clock, contact, action, policy used, mode, guardrail).
- **End of day:** your session plus the four reference runs on the same day and customers, with the note *"One
  illustrative day. The validated evidence is the pre-registered final test V1.1 (240 days) and the Phase F and V2
  verdicts."*

## 3. Five-minute script for the jury
1. **(1 min) Normal routing.** Preset *1 · NORMAL 9000*, policy *Agent*, Start, Play at 30 min per tick. Point at the
   green state, PPO sending about 88% of contacts to AI and the rest to humans, the queue staying low. No alert all day.
2. **(2.5 min) AI degradation, you approve live.** Preset *2 · AI_DEGRADATION 9004*, manager *Live*, Start, Play at
   15 min per tick.
   - **15:15**: first alert (AI failure 73%). The what-if gives +0.2 and the agent decides on its own to keep PPO.
     Point at the explanation.
   - **16:00**: second alert (82%). The what-if gives +11.4, positive in 81% of futures. The day **pauses** for your
     decision. Click **Approve**: the state turns purple, RulePolicy routes for 30 min, then the agent returns to PPO
     automatically.
3. **(1 min) Technical fallback.** In the same day (or a new NORMAL 9000 day), click **Simulate PPO failure**
   (30 min). The state turns red (TECHNICAL_FALLBACK) and the decision log shows `RULE_TECH_FALLBACK`. After the
   outage, the next supervision check returns to PPO, and both events appear under Alerts.
4. **(0.5 min) End of day.** Play to 21:00 and show the comparison table and the note. Say plainly that on 9004 the
   supervisor's intervention did not pay off. The agent scored 1317, against 1325 for PPO alone and 1347 for
   RulePolicy. This agrees with the validated verdict: PPO is non-inferior to RulePolicy, and the benefit of emergency
   escalation is not supported.

## 4. How each demo day was chosen (honest provenance)
Allowed seeds: **9000–9099** (demo only; no registered range uses them) and **1681–1760** (E.1 DEV days, already
opened). The API refuses everything else, including the protected ranges 2000–2999, 3500–3769 and 4000–4089.

| Day | How it was chosen |
|---|---|
| NORMAL 9000, cell 0 | **Fixed in advance** (first demo seed, first cell) before it was ever run. Result seen afterwards: 0 alerts, 902 contacts routed by PPO |
| AI_DEGRADATION 9001, cell 0 | **Fixed in advance** as the default of the first `run_demo.py` version, before it was run. Result seen afterwards: 3 alerts, all KEEP_PPO, no manager request |
| AI_DEGRADATION 9004, cell 2 | **Picked after a scan, because it shows the approval path.** 11 AI_DEGRADATION demo days were scanned (seeds 9002–9007, cells 0 and 2, scan stopped early); 9004/cell 2 was the only one with a manager request. Counting 9001, the approval path appeared on **1 of 12** AI-degradation demo days looked at |

So day 9004 is **chosen to illustrate the mechanism, and it is not representative**. On most degraded days the
what-if finds that switching to prudence would not help, and the agent stays on PPO.

## 5. Honest limits
- One day says nothing about performance. Day-to-day variance is larger than the differences between policies.
- Everything runs in the Digital Twin (synthetic tourism contact centre), not on real data.
- The simulated manager approves according to a fixed rule; the live manager is you. Neither is a real manager study.
- The PPO outage is injected at the policy call; it shows the fallback path, not a realistic failure model.
- The cumulative reward shown live is the simulator's score (it uses hidden truth); the agent never sees it.
- The dashboard is single-user, in-memory (at most 8 sessions), with no authentication. It is meant for a local defence.

## 6. Tests
```powershell
$env:PYTHONDONTWRITEBYTECODE="1"; demo\.venv\Scripts\python.exe -m pytest demo/tests -p no:cacheprovider -q --rootdir demo -c NUL
```
These cover start / step / state / decisions / alerts, live approve and refuse (including the pause), the technical
fallback and recovery, the RulePolicy session, protected and unlisted seeds being refused, and exact equivalence
with `run_demo.py` (action hash, reward, routed-by counts) under the simulated manager.
