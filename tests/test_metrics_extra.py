# -*- coding: utf-8 -*-
"""返工口径 / O11 完工 / 节拍定义 的回归测试。"""
import pytest

from flowshop_core import T_SIM, CaseConfig, Strategy, result_row, run_case


def _ae(seed: int) -> CaseConfig:
    return CaseConfig(
        name="A-E", seed=seed,
        maintenance={"op": 12, "start": 2700.0, "end": 2850.0},
        microstop={"op": 7, "mtbf": 1200.0, "repair": 30.0},
        rework={"op": 7, "gamma": 0.97, "back_to_probs": {2: 0.5, 4: 0.5},
                "t_rework": 30.0, "kmax": 2},
    )


def test_no_rework_metrics_are_zero():
    r = run_case(CaseConfig(name="base", seed=1))
    assert r.rework_units == 0
    assert r.rework_events == 0
    assert r.rework_extra_passes == 0
    assert r.first_pass_yield == 1.0


def test_rework_metrics_match_97_percent_yield():
    r = run_case(_ae(1))
    # 241 件 x 3% 失败 ≈ 7 件返工，而不是“85 件次”
    assert 0 <= r.rework_units <= 25
    assert r.rework_events >= r.rework_units
    # 返工件会带着 rework_count 走完后续工序，记录数必然远大于返工件数
    assert r.rework_extra_passes > 5 * max(1, r.rework_events)
    assert 0.93 <= r.first_pass_yield <= 1.0
    assert len(r.scrapped) == 0


def test_gamma_zero_scraps_every_unit():
    cfg = CaseConfig(
        name="fail", seed=1,
        rework={"op": 7, "gamma": 0.0, "back_to_probs": {2: 0.5, 4: 0.5},
                "t_rework": 30.0, "kmax": 0},
    )
    r = run_case(cfg)
    assert len(r.scrapped) == 241
    assert r.throughput == 0


def test_o11_completion_time_is_reported():
    r = run_case(CaseConfig(
        name="B-EDD", include_o11=True, policy=Strategy.EDD, hard_o11=True, seed=42))
    row = result_row(r)
    assert "O11完工(s)" in row
    assert 0 < float(row["O11完工(s)"]) <= T_SIM
    assert float(row["O11迟期(s)"]) == pytest.approx(0.0)


def test_takt_window_vs_continuous_are_different():
    r = run_case(CaseConfig(name="A", seed=42))
    window_takt = T_SIM / r.throughput
    assert window_takt == pytest.approx(24.896, abs=0.01)
    # 连续生产节拍（完工间隔均值）明显小于 6000s 窗口折算
    assert r.mean_output_interval == pytest.approx(10.5225, abs=0.01)
