# -*- coding: utf-8 -*-
"""排队等待：buffer 排队时间必须计入 waiting。"""
import numpy as np

from flowshop_core import OPS, CaseConfig, run_case


def test_queue_enter_is_recorded_and_counted():
    r = run_case(CaseConfig(name="A-基线", seed=42))
    rec = r.records
    for col in ("queue_enter", "got_at", "queue_wait", "service_wait"):
        assert col in rec.columns
    assert np.allclose(rec["queue_wait"], rec["start"] - rec["queue_enter"])
    assert np.allclose(rec["service_wait"], rec["start"] - rec["got_at"])
    assert (rec["service_wait"] <= rec["queue_wait"] + 1e-9).all()

    # 缓冲区排队必须真实存在（否则等待统计仍然失真）
    assert rec["queue_wait"].max() > 10.0

    # 旧口径（出队后才开始计时）会显著低估等待
    new_mean = float((rec["start"] - rec["queue_enter"]).mean())
    old_mean = float((rec["start"] - rec["got_at"]).mean())
    assert new_mean > old_mean + 1.0

    # avg_wait 与逐条 queue_wait 的均值一致
    for op in OPS:
        sub = rec[rec["op"] == op]
        if len(sub):
            assert abs(r.avg_wait[op] - float(sub["queue_wait"].mean())) < 1e-6
