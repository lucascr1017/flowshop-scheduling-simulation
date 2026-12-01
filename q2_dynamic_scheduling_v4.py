# -*- coding: utf-8 -*-
"""问题二（v5）：A(FIFO+插单，无硬优先) vs B(EDD/SLACK/CR/PR_CR，O11 硬优先)。"""
from pathlib import Path

import pandas as pd
import simpy

from flowshop_core import CaseConfig, Strategy, result_row, run_case

OUT = Path(__file__).resolve().parent / "outputs" / "v5"
OUT.mkdir(parents=True, exist_ok=True)


def rank_key(res):
    o11 = res.orders[res.orders["j"] == 11].iloc[0]
    return (
        0 if bool(o11["on_time"]) else 1,
        float(o11["tardiness"]),
        -float(res.on_time),
        float(res.avg_flow),
    )


def main():
    assert simpy.__version__.startswith("4.1"), simpy.__version__
    runs = [run_case(CaseConfig(
        name="A-FIFO+插单(无硬优先)", include_o11=True,
        policy=Strategy.FIFO, hard_o11=False, use_move_time=False, seed=42,
    ))]
    for pol in [Strategy.EDD, Strategy.SLACK, Strategy.CR, Strategy.PR_CR]:
        runs.append(run_case(CaseConfig(
            name=f"B-{pol.value}", include_o11=True,
            policy=pol, hard_o11=True, use_move_time=False, seed=42,
        )))

    table = pd.DataFrame([result_row(r) for r in runs])
    table.to_csv(OUT / "q2_strategy_comparison.csv", index=False, encoding="utf-8-sig")
    print(table.to_string(index=False))

    best = sorted(runs[1:], key=rank_key)[0]
    (OUT / "q2_recommendation.txt").write_text(best.config.policy.value + "\n", encoding="utf-8")
    print(f"\n推荐策略：{best.config.policy.value}")
    print("说明：本题所有产品工艺路线与剩余加工量相同，EDD/SLACK/CR 在同一工序上")
    print("      的排序等价；若各工序队列很短，PR_CR 也可能与它们重合。这不是代码错误。")
    return {"runs": runs, "best": best, "table": table}


if __name__ == "__main__":
    main()
