# -*- coding: utf-8 -*-
"""资源语义敏感性（v5.1）：主模型不变，只对原题存在歧义的点做对照实验。

S1 P04：4 名员工 = 4 个独立工位（主模型） vs 1 个工位协同 4 人
S2 P10：3 个工位 x 1 人（主模型） vs 原论文口径 1 个工位 x 3 人
S3 P12/P13：热风机只给 P13（主模型） vs P12+P13 共享 1 台热风机
S4 P14：正文 3.3s（主模型） vs 表 1 的 3.1s
"""
from pathlib import Path

import pandas as pd
import simpy

from flowshop_core import (
    BASE_PARALLEL, BASE_WORKER_NEED, PROCESS_TIME,
    CaseConfig, Strategy, compute_bottleneck_scores, op_label, result_row, run_case,
)

OUT = Path(__file__).resolve().parent / "outputs" / "v5"
OUT.mkdir(parents=True, exist_ok=True)


def _parallel(override: dict):
    p = dict(BASE_PARALLEL)
    p.update(override)
    return p


def run(name, *, parallel=None, worker_need=None, process_time=None, heat_ops=None):
    cfg = CaseConfig(
        name=name, include_o11=False, policy=Strategy.FIFO, hard_o11=False,
        use_move_time=False, seed=42,
    )
    if parallel is not None:
        cfg.parallel = dict(parallel)
    if worker_need is not None:
        cfg.worker_need = dict(worker_need)
    if process_time is not None:
        cfg.process_time = dict(process_time)
    if heat_ops is not None:
        cfg.heat_resource_ops = tuple(heat_ops)
    return run_case(cfg)


def main():
    assert simpy.__version__.startswith("4.1"), simpy.__version__
    rows = []

    def add(tag, note, res):
        scores, detail = compute_bottleneck_scores(res)
        core = max(scores, key=scores.get)
        row = result_row(res, core)
        row.update({"对照项": tag, "说明": note, "核心瓶颈": op_label(core),
                    "核心瓶颈队列": round(float(detail["Q"][core]), 3)})
        rows.append(row)
        print(f"{tag:22} 吞吐={res.throughput} 准交={res.on_time:.3f} 流动={res.avg_flow:.2f} "
              f"瓶颈={op_label(core)}")

    add("S0 主模型", "赛题工位口径（33 工位）", run("S0-主模型"))
    add("S1 P04 协同", "P04 改为 1 工位 x 4 人",
        run("S1-P04协同", parallel=_parallel({4: 1}),
            worker_need={**BASE_WORKER_NEED, 4: 4}))
    add("S2 P10 原论文", "P10 改为 1 工位 x 3 人",
        run("S2-P10原论文", parallel=_parallel({10: 1}), worker_need={**BASE_WORKER_NEED, 10: 3}))
    add("S3 热风机共享", "P12+P13 共享 1 台热风机",
        run("S3-热风机共享", heat_ops=(12, 13)))
    t31 = dict(PROCESS_TIME)
    t31[14] = 3.1
    add("S4 P14=3.1", "P14 处理时间取表 1 的 3.1s", run("S4-P14=3.1", process_time=t31))

    df = pd.DataFrame(rows)
    df.to_csv(OUT / "semantics_sensitivity_v5.csv", index=False, encoding="utf-8-sig")
    print("\n" + df[["对照项", "吞吐", "总体准交率", "平均流动时间(s)", "核心瓶颈",
                     "核心瓶颈队列", "平均相邻完工间隔(s/件)"]].to_string(index=False))
    return df


if __name__ == "__main__":
    main()
