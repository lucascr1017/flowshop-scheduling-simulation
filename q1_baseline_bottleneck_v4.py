# -*- coding: utf-8 -*-
"""问题一（v5）：官方 SimPy 4.1.1 基线仿真 + 14 工序瓶颈评分。"""
from pathlib import Path

import pandas as pd
import simpy

from flowshop_core import (
    CaseConfig, Strategy, compute_bottleneck_scores, op_label, result_row,
    run_case, validate_static_model,
)

OUT = Path(__file__).resolve().parent / "outputs" / "v5"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    assert simpy.__version__.startswith("4.1"), f"需要官方 simpy 4.1.x，当前 {simpy.__version__}"
    static = validate_static_model()

    res = run_case(CaseConfig(
        name="A-基线", include_o11=False, policy=Strategy.FIFO,
        hard_o11=False, use_move_time=False, seed=42,
    ))
    scores, detail = compute_bottleneck_scores(res)
    ranking = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    core_op = ranking[0][0]

    pd.DataFrame([result_row(res, core_op)]).to_csv(
        OUT / "q1_summary.csv", index=False, encoding="utf-8-sig")
    res.orders.to_csv(OUT / "q1_orders.csv", index=False, encoding="utf-8-sig")
    bott = pd.DataFrame([
        {
            "工序": op_label(op), "op": op, "评分": round(float(score), 4),
            "平均等待_s": round(float(detail["W"][op]), 3),
            "平均利用率": round(float(detail["U"][op]), 4),
            "平均队列": round(float(detail["Q"][op]), 3),
            "有效工位节拍_s": round(float(detail["effective_cycle"][op]), 2),
        }
        for op, score in ranking
    ])
    bott.to_csv(OUT / "q1_bottleneck.csv", index=False, encoding="utf-8-sig")

    print(f"simpy={simpy.__version__}")
    print("静态校验:", static)
    print(pd.DataFrame([result_row(res, core_op)]).to_string(index=False))
    print("\n瓶颈排名（前 6）：")
    print(bott.head(6).to_string(index=False))
    return {"res": res, "scores": scores, "detail": detail, "core_op": core_op}


if __name__ == "__main__":
    main()
