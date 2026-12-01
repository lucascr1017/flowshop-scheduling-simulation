# Flow-Shop Scheduling & Bottleneck Simulation
[简体中文](README.md) | [English](README.en.md)
A discrete-event simulation of a 14-station remote-control assembly line, used to
identify bottlenecks, compare dispatching rules, and evaluate resource / layout
optimisation scenarios.

> **Origin**: this is a competition project submitted to the *2025 National Collegiate
> Simulation Modeling Challenge (Problem A: simulation of an intelligent flow shop)*.
> The core modelling and programming were completed independently by the author;
> the code was later refactored and re-verified with AI assistance (fixed-priority
> queueing, shift-break safety, metric definitions, official-SimPy re-runs).

## Business background

A remote-control plant runs a 14-operation assembly line with 33 direct workers,
8 test computers, 2 screw machines and 1 hot-air sealer. Orders arrive over time,
the shop works in shifts (break 3600–3900 s of a 6000 s horizon), and management needs
answers to three questions: where is the bottleneck, which dispatching rule protects
urgent orders, and which capacity investment actually reduces flow time.

## Tech stack

- Python 3.10+ (validated on 3.12)
- **SimPy 4.1.1** (official wheel; no compatibility shim)
- pandas / NumPy for result aggregation
- pytest for automated checks

## Model architecture

`flowshop_core.py` implements the whole model:

| Component | Role |
|---|---|
| `CaseConfig` | Scenario parameters (process time, parallel positions, worker need, buffers, shift, maintenance/micro-stops, rework, transport) |
| `DynamicPriorityBuffer` | Capacity-limited queue whose priority key is **recomputed at dequeue** (FIFO / EDD / SLACK / CR / PR_CR) |
| `ShopFloor` | Resources (worker pool, test computers, screw machines, hot-air sealer), server processes, shift-break / maintenance handling |
| `ShopFloor.server()` | Break-window-safe acquisition: no new start inside [3600, 3900), no item pulled out of a buffer during a break, no device held idle through a break; jobs already started continue across the break |
| `run_case()` | Runs one scenario to `T_SIM=6000 s`, returns KPIs (throughput, on-time rate, flow time, utilisation, queues, wait, rework metrics) |
| `compute_bottleneck_scores()` | Weighted multi-criteria score (waiting / utilisation / queue / processing time / staffing) |

Scenario scripts: `q1_baseline_bottleneck_v4.py`, `q2_dynamic_scheduling_v4.py`,
`q3_optimization_scenarios_v4.py`, `scenario_c_test_supply.py`,
`semantics_sensitivity_v5.py`, orchestrated by `run_all.py`.

## Repository layout

```
flowshop-scheduling-simulation/
├── flowshop_core.py                 # simulation model (single source of truth)
├── q1_baseline_bottleneck_v4.py     # Q1: baseline + 14-operation bottleneck ranking
├── q2_dynamic_scheduling_v4.py      # Q2: FIFO / EDD / SLACK / CR / PR_CR
├── q3_optimization_scenarios_v4.py  # Q3: C1 / C2 / WIPCap / D / E scenarios
├── scenario_c_test_supply.py        # Scenario C: test-resource re-allocation
├── semantics_sensitivity_v5.py      # P04 / P10 / P12-P13 / P14 semantics checks
├── run_all.py                       # one-command reproduction
├── examples/minimal_run.py          # smallest runnable example (prints KPIs)
├── tests/                           # 25 pytest checks
├── results/                         # committed CSV/JSON + final report (no raw data)
├── README.md  README.zh-CN.md
├── requirements.txt  .gitignore
```

## How to run

```bash
python -m venv .venv && .venv/Scripts/activate     # Windows
pip install -r requirements.txt

# 1) tests (no files written)
python -m pytest tests -q -p no:cacheprovider

# 2) minimal example (one case, prints KPIs, writes nothing)
python examples/minimal_run.py

# 3) full experiment suite (~25 s; overwrites outputs/ only)
python run_all.py

# 4) individual stages
python scenario_c_test_supply.py
python semantics_sensitivity_v5.py
```

All scripts resolve outputs relative to their own location; no absolute paths are
hard-coded.

## Key results (official SimPy 4.1.1)

| Item | Result |
|---|---|
| Baseline (Q1) | 241 pieces / 6000 s, on-time 90.0%, worker utilisation 15.15% |
| Core bottleneck | P13 heat-sealing (score 1.000, utilisation 26.4%, mean queue 1.23) |
| Output interval | mean inter-completion interval **10.52 s/piece** (not a steady-state full-load takt); 6000 s window ratio 24.90 s/piece |
| Dispatching (Q2) | FIFO / EDD / SLACK / CR / PR_CR are **statistically identical** here: 253 pieces, on-time 90.9%, flow 305.43 s; O11 completes at 2004.3 s (due 2400 s) |
| Capacity +1 (A-C1) | mean flow 307.62 → **259.32 s (−15.7%)** |
| Process time −20% (A-C2) | 263.80 s (−14.2%) |
| B-C1 | 305.43 → **264.27 s (−13.5%)** |
| Transport enabled (A-D) | 1227.62 s (+920 s, matches 23 m / 0.025 m·s⁻¹) |
| Transport distance −20% | 1043.62 s (−15.0%) |
| Maintenance + micro-stop + rework (A-E, 20 paired seeds) | 328.53 ± 10.16 s; **7.05 ± 2.65 reworked units**, first-pass yield 97.07% |
| Scenario C (test resources) | no effect in the 33-position model (P07 is not the bottleneck); +6.2% flow under the legacy "8 workers per test station" semantics |

Additional semantics checks (same model, changed interpretation only):
P04 cooperative crew +58% flow; P10 single station ×3 workers +276% flow (bottleneck
moves back to P10); P12+P13 sharing one hot-air machine +41% flow; P14 = 3.1 s −0.20 s.

## Assumptions & limitations

- **33-position interpretation**: the main model treats the statement's staffing column
  as parallel staffed positions (P04 = 4, P10 = 3, P07 = 8), consistent with the
  reference thesis (Luo Junjun, 2016, Tables 5.4/5.5). Under this interpretation P13 is
  the bottleneck.
- **P12/P13 hot-air machine**: the statement lists one machine but does not define the
  sharing rule; the main model gives it to P13 only (P12 uses its own fixture). The
  shared version is reported as a sensitivity check.
- **P10 batch service**: the statement says the inspector "takes two remotes at once";
  the main model uses 3 parallel stations instead of batch service. Batch capacity
  (2 units / 15.3 s = 7.65 s/unit) is only reported analytically.
- **P14 processing time**: the statement's text says 3.3 s while Table 1 says 3.1 s;
  the main model keeps 3.3 s and reports the 3.1 s sensitivity (−0.20 s).
- Scenario D is approximated by "transport enabled / distance −20%", not a strict
  straight-vs-U layout switch. Maintenance is applied to P12 only. The scenario-C
  "+1 test computer" variant was not run.
- No personal data, credentials or raw competition data are included: all inputs are
  problem constants embedded in the code.

## Personal contribution

- Independently built the discrete-event model, the bottleneck scoring and all scenario
  experiments for the competition submission.
- Later refactored the code (dynamic priority buffer, break-window-safe resource
  acquisition, metric definitions) and re-validated every result with the **official
  SimPy 4.1.1**, adding 25 automated tests; the refactor and verification were
  AI-assisted.

## License

No license is granted for the competition statement or third-party references.
Code in this repository is shared for portfolio purposes.
