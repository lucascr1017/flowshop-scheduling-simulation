# -*- coding: utf-8 -*-
"""统计口径与命名测试：部分完工、样本口径、P07/P10 命名。"""
import numpy as np

from flowshop_core import (
    BASE_PARALLEL, PROCESS_TIME, CaseConfig, op_label, run_case, summarize_orders,
)


def test_partial_order_is_not_delivered():
    orders = [dict(j=1, n=5, a=0, due=1000.0, p=2)]
    df = summarize_orders({1: [100.0, 200.0, 300.0]}, orders, t_sim=6000.0)
    row = df.iloc[0]
    assert int(row["finished_units"]) == 3
    assert bool(row["complete"]) is False
    assert np.isnan(row["c_j"])
    assert bool(row["on_time"]) is False
    assert row["tardiness"] == 6000.0 - 1000.0


def test_complete_order_is_delivered():
    orders = [dict(j=2, n=2, a=0, due=1000.0, p=2)]
    df = summarize_orders({2: [100.0, 900.0]}, orders, t_sim=6000.0)
    row = df.iloc[0]
    assert bool(row["complete"]) is True
    assert row["c_j"] == 900.0
    assert bool(row["on_time"]) is True
    assert row["tardiness"] == 0.0


def test_run_stats_have_completion_rates():
    r = run_case(CaseConfig(name="A-基线", seed=42))
    assert r.throughput == 241
    assert (r.finished_orders, r.total_orders) == (10, 10)
    assert (r.finished_units, r.total_units) == (241, 241)
    assert r.avg_flow_n == 10
    assert abs(r.on_time - 0.9) < 1e-9
    assert abs(r.avg_flow - 307.62) < 1e-6


def test_truncated_run_keeps_unfinished_orders_out_of_flow_stats():
    slow = {i: v * 20.0 for i, v in PROCESS_TIME.items()}
    r = run_case(CaseConfig(name="slow", process_time=slow, seed=42))
    assert r.finished_orders < r.total_orders
    assert r.avg_flow_n == r.finished_orders
    unfinished = r.orders[~r.orders["complete"]]
    assert len(unfinished) > 0
    assert unfinished["c_j"].isna().all()
    assert (~unfinished["on_time"]).all()


def test_op_naming_is_consistent():
    assert op_label(7) == "P07(电性能测试)"
    assert op_label(10) == "P10(外观检验)"
    assert PROCESS_TIME[7] == 32.8
    assert BASE_PARALLEL[7] == 8
    assert PROCESS_TIME[10] == 15.3
