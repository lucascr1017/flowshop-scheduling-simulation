# -*- coding: utf-8 -*-
"""场景 C（测试资源调配）补充实验。

原题场景 C 要求考察测试资源调配（论文草稿记为"减少 1 名测试人员"）。
主模型不变，仅做场景实验：
  C-减员    ：33 人 -> 32 人，P07 测试工位 8 -> 7
  C-调配    ：总人数不变，P07 8 -> 7，释放的 1 个测试位置调到 P08（单键测试 3 -> 4）
分别在 A 上下文（无插单）与 B 上下文（O11 + EDD 硬优先）下对比。
"""
from pathlib import Path

import pandas as pd
import simpy

from flowshop_core import (
    BASE_PARALLEL, BASE_WORKER_NEED, LEGACY_PARALLEL, LEGACY_WORKER_NEED, WORKERS,
    CaseConfig, Strategy, compute_bottleneck_scores, op_label, result_row, run_case,
)

OUT = Path(__file__).resolve().parent / "outputs" / "v5"
OUT.mkdir(parents=True, exist_ok=True)


def run_variant(name, context, parallel=None, workers=WORKERS):
    kw = dict(name=name, include_o11=(context == "B"), policy=Strategy.FIFO if context == "A" else Strategy.EDD,
              hard_o11=(context == "B"), use_move_time=False, workers=workers, seed=42)
    if parallel is not None:
        kw["parallel"] = parallel
    return run_case(CaseConfig(**kw))


def main():
    assert simpy.__version__.startswith("4.1"), simpy.__version__
    rows = []
    for context in ("A", "B"):
        base = run_variant(f"基线-{context}", context)
        scores, _ = compute_bottleneck_scores(base)
        core = max(scores, key=scores.get)

        p_reduce = dict(BASE_PARALLEL)
        p_reduce[7] = 7
        c_reduce = run_variant(f"C-减员(P07 8->7,总人数-1)-{context}", context, p_reduce, workers=WORKERS - 1)

        p_move = dict(BASE_PARALLEL)
        p_move[7] = 7
        p_move[8] = p_move.get(8, 1) + 1
        c_move = run_variant(f"C-调配(P07-1->P08+1)-{context}", context, p_move)

        for r in (base, c_reduce, c_move):
            row = result_row(r, core if r is base else None)
            row["上下文"] = context
            row["P07利用率"] = r.op_util[7]
            row["P07平均队列"] = r.avg_queue[7]
            row["P08利用率"] = r.op_util[8]
            row["P08平均队列"] = r.avg_queue[8]
            rows.append(row)
        print(f"[{context}] 基线吞吐={base.throughput} 流动={base.avg_flow:.2f} "
              f"| 减员 流动={c_reduce.avg_flow:.2f} 准交={c_reduce.on_time:.3f} "
              f"| 调配 流动={c_move.avg_flow:.2f} 准交={c_move.on_time:.3f}")

    # 原论文口径（P07 每工位 8 人）：测试资源才是硬约束，补做同一组场景 C
    for context in ("A", "B"):
        base = run_case(CaseConfig(
            name=f"基线-论文口径-{context}", include_o11=(context == "B"),
            policy=Strategy.FIFO if context == "A" else Strategy.EDD,
            hard_o11=(context == "B"), use_move_time=False, seed=42,
            parallel=dict(LEGACY_PARALLEL), worker_need=dict(LEGACY_WORKER_NEED)))
        p_reduce = dict(LEGACY_PARALLEL); p_reduce[7] = 7
        c_reduce = run_case(CaseConfig(
            name=f"C-减员(P07 8->7,总人数-1)-论文口径-{context}", include_o11=(context == "B"),
            policy=Strategy.FIFO if context == "A" else Strategy.EDD,
            hard_o11=(context == "B"), use_move_time=False, seed=42,
            parallel=p_reduce, worker_need=dict(LEGACY_WORKER_NEED), workers=WORKERS - 1))
        for r in (base, c_reduce):
            row = result_row(r)
            row["上下文"] = context
            row["P07利用率"] = r.op_util[7]
            row["P07平均队列"] = r.avg_queue[7]
            row["P08利用率"] = r.op_util[8]
            row["P08平均队列"] = r.avg_queue[8]
            rows.append(row)
        print(f"[论文口径-{context}] 基线流动={base.avg_flow:.2f} 准交={base.on_time:.3f} "
              f"| 减员流动={c_reduce.avg_flow:.2f} 准交={c_reduce.on_time:.3f}")

    df = pd.DataFrame(rows)
    df.to_csv(OUT / "scenario_c_test_supply.csv", index=False, encoding="utf-8-sig")
    print(df[["场景", "上下文", "吞吐", "总体准交率", "平均流动时间(s)",
              "P07利用率", "P07平均队列", "P08利用率", "P08平均队列"]].to_string(index=False))
    return df


if __name__ == "__main__":
    main()
