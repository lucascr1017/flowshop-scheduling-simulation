# -*- coding: utf-8 -*-
"""Q3 场景公平性：A-D（搬运）与 A-E（维护+微停+返工）必须真实生效。"""
import numpy as np

from flowshop_core import CONVEYOR_SPEED, MOVE_DISTANCE, CaseConfig, run_case


def _ae(seed: int) -> CaseConfig:
    return CaseConfig(
        name="A-E", seed=seed,
        maintenance={"op": 12, "start": 2700.0, "end": 2850.0},
        microstop={"op": 7, "mtbf": 1200.0, "repair": 30.0},
        rework={"op": 7, "gamma": 0.97, "back_to_probs": {2: 0.5, 4: 0.5},
                "t_rework": 30.0, "kmax": 2},
    )


def test_a_d_move_time_takes_effect():
    base = run_case(CaseConfig(name="base", seed=42))
    d = run_case(CaseConfig(name="A-D", use_move_time=True, seed=42))
    # 只有 op1..op13 之后有搬运段（op14 是终检）
    expected = sum(MOVE_DISTANCE[i] for i in range(1, 14)) / CONVEYOR_SPEED
    assert abs((d.avg_flow - base.avg_flow) - expected) < 1.0
    assert d.throughput == base.throughput


def test_a_e_rework_and_downtime_take_effect():
    flows = []
    for seed in (3, 7, 11):
        base = run_case(CaseConfig(name="base", seed=seed))
        e = run_case(_ae(seed))
        assert (e.records["rework_count"] > 0).any(), "A-E 返工未触发"
        assert abs(e.avg_flow - base.avg_flow) > 1e-6, "A-E 与基线无差异"
        flows.append(e.avg_flow)
    assert np.std(flows) > 0, "A-E 应随随机种子变化"
