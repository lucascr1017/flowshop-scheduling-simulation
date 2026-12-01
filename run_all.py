# -*- coding: utf-8 -*-
"""一键运行 v5 全量实验：Q1 / Q2 / Q3 / 场景 C / 资源语义敏感性，并写出 run_meta.json。

所有产物仅写入 ``outputs/v5/``；``results/`` 下已提交的实验结果不会被触碰。
"""
from __future__ import annotations

import json
import platform
import sys
import time
from pathlib import Path

import simpy

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import q1_baseline_bottleneck_v4 as q1
import q2_dynamic_scheduling_v4 as q2
import q3_optimization_scenarios_v4 as q3
import scenario_c_test_supply as sc
import semantics_sensitivity_v5 as sem

OUT = HERE / "outputs" / "v5"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    assert simpy.__version__.startswith("4.1"), f"需要官方 simpy 4.1.x，当前 {simpy.__version__}"
    assert "site-packages" in simpy.__file__, f"simpy 不是官方安装包: {simpy.__file__}"

    durations = {}
    t0 = time.time()
    r1 = q1.main()
    durations["q1"] = time.time() - t0

    t0 = time.time()
    r2 = q2.main()
    durations["q2"] = time.time() - t0

    t0 = time.time()
    r3 = q3.main()
    durations["q3"] = time.time() - t0

    t0 = time.time()
    sc.main()
    durations["scenario_c"] = time.time() - t0

    t0 = time.time()
    sem_df = sem.main()
    durations["semantics"] = time.time() - t0

    # semantics_sensitivity_v5.main() 返回 DataFrame（列：对照项 / 核心瓶颈 /
    # 平均流动时间(s) / 核心瓶颈队列），这里直接据此生成摘要字段。
    sensitivity_rows = {
        str(row["对照项"]): {
            "核心瓶颈": str(row["核心瓶颈"]),
            "平均流动时间(s)": float(row["平均流动时间(s)"]),
            "核心瓶颈队列": float(row["核心瓶颈队列"]),
        }
        for _, row in sem_df.iterrows()
    }

    meta = {
        "simpy_version": simpy.__version__,
        "simpy_file": simpy.__file__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "durations_s": durations,
        "q1_core_op": r1["core_op"],
        "q1_core_score": float(r1["scores"][r1["core_op"]]),
        "q1_throughput": int(r1["res"].throughput),
        "q1_on_time": float(r1["res"].on_time),
        "q1_avg_flow": float(r1["res"].avg_flow),
        "q2_best_policy": r2["best"].config.policy.value,
        "q3_core_a": int(r3["core_a"]),
        "q3_core_b": int(r3["core_b"]),
        "q3_ae_flow_mean": float(r3["ae_summary"].loc[r3["ae_summary"]["指标"] == "ae_flow", "均值"].iloc[0]),
        "q3_ae_flow_std": float(r3["ae_summary"].loc[r3["ae_summary"]["指标"] == "ae_flow", "标准差"].iloc[0]),
        "q3_ae_delta_flow_mean": float(r3["ae_summary"].loc[r3["ae_summary"]["指标"] == "delta_flow", "均值"].iloc[0]),
        "sensitivity_rows": sensitivity_rows,
    }
    (OUT / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== 运行汇总 ===")
    print(json.dumps({k: meta[k] for k in ["simpy_version", "q1_core_op", "q2_best_policy",
                                           "q3_core_a", "q3_core_b"]}, ensure_ascii=False))
    print("耗时:", {k: round(v, 2) for k, v in durations.items()})
    return meta


if __name__ == "__main__":
    main()
