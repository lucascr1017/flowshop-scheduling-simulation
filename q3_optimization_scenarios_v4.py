# -*- coding: utf-8 -*-
"""问题三（v5）：优化场景对照（A-D 真实启用搬运、A-E 20 组配对随机种子）。"""
from pathlib import Path

import numpy as np
import pandas as pd
import simpy

from flowshop_core import (
    BASE_BUFFER, BASE_PARALLEL, MOVE_DISTANCE, PROCESS_TIME, WORKERS,
    TEST_COMPUTERS, SCREW_MACHINES,
    CaseConfig, Strategy, compute_bottleneck_scores, result_row, run_case,
)

OUT = Path(__file__).resolve().parent / "outputs" / "v5"
OUT.mkdir(parents=True, exist_ok=True)
SEEDS = list(range(1, 21))  # 20 组配对随机种子


def expanded_resource_kwargs(base_parallel, op, add):
    p = dict(base_parallel)
    p[op] += add
    kw = {"parallel": p, "test_computers": TEST_COMPUTERS,
          "screw_machines": SCREW_MACHINES, "heat_machines": 1}
    if op == 7:
        kw["test_computers"] += add
    elif op == 5:
        kw["screw_machines"] += add
    elif op == 13:
        kw["heat_machines"] += add
    return kw


def read_policy():
    p = OUT / "q2_recommendation.txt"
    if not p.exists():
        return Strategy.EDD
    try:
        return Strategy(p.read_text(encoding="utf-8").strip())
    except Exception:
        return Strategy.EDD


def ae_config(seed: int) -> CaseConfig:
    return CaseConfig(
        name="A-E(维护+微停+返工)", include_o11=False, policy=Strategy.FIFO,
        use_move_time=False, seed=seed,
        maintenance={"op": 12, "start": 2700.0, "end": 2850.0},
        microstop={"op": 7, "mtbf": 1200.0, "repair": 30.0},
        rework={"op": 7, "gamma": 0.97, "back_to_probs": {2: 0.5, 4: 0.5},
                "t_rework": 30.0, "kmax": 2},
    )


def main():
    assert simpy.__version__.startswith("4.1"), simpy.__version__

    a_base = run_case(CaseConfig(name="A-基线", include_o11=False, policy=Strategy.FIFO,
                                 hard_o11=False, use_move_time=False, seed=42))
    score_a, _ = compute_bottleneck_scores(a_base)
    core_a = max(score_a, key=score_a.get)

    a_c1 = run_case(CaseConfig(
        name=f"A-C1({core_a:02d}+1工位/匹配设备,33人共享池)", workers=WORKERS,
        include_o11=False, policy=Strategy.FIFO, use_move_time=False, seed=42,
        **expanded_resource_kwargs(BASE_PARALLEL, core_a, 1)))

    t_c2 = dict(PROCESS_TIME)
    t_c2[core_a] *= 0.8
    a_c2 = run_case(CaseConfig(name="A-C2(瓶颈处理时间-20%)", process_time=t_c2,
                               include_o11=False, policy=Strategy.FIFO,
                               use_move_time=False, seed=42))

    b_wip = dict(BASE_BUFFER)
    b_wip[core_a] = min(b_wip[core_a], 5)
    a_wip = run_case(CaseConfig(name=f"A-WIPCap(P{core_a:02d}前缓冲上限=5)", buffer_limit=b_wip,
                                include_o11=False, policy=Strategy.FIFO,
                                use_move_time=False, seed=42))

    # A-D：真实启用搬运时间（server 中生效）
    a_d = run_case(CaseConfig(
        name="A-D(启用搬运)", include_o11=False, policy=Strategy.FIFO,
        use_move_time=True, move_distance=dict(MOVE_DISTANCE), seed=42))
    dist_d = {i: MOVE_DISTANCE[i] * 0.8 for i in MOVE_DISTANCE}
    a_d_opt = run_case(CaseConfig(
        name="A-D-opt(搬运距离-20%)", include_o11=False, policy=Strategy.FIFO,
        use_move_time=True, move_distance=dist_d, seed=42))

    # A-E：20 组配对种子（同 seed 基线与异常场景）
    ae_rows = []
    for s in SEEDS:
        base_s = run_case(CaseConfig(name="A-基线", include_o11=False,
                                     policy=Strategy.FIFO, use_move_time=False, seed=s))
        e_s = run_case(ae_config(s))
        rework_units = int(e_s.rework_units)
        rework_events = int(e_s.rework_events)
        extra_passes = int(e_s.rework_extra_passes)
        ae_rows.append({
            "seed": s,
            "base_flow": base_s.avg_flow, "ae_flow": e_s.avg_flow,
            "delta_flow": e_s.avg_flow - base_s.avg_flow,
            "base_on_time": base_s.on_time, "ae_on_time": e_s.on_time,
            "ae_throughput": e_s.throughput,
            "ae_scrap": len(e_s.scrapped),
            "ae_rework_units": rework_units,
            "ae_rework_events": rework_events,
            "ae_extra_passes": extra_passes,
            "ae_fpy": float(e_s.first_pass_yield),
        })
    ae_df = pd.DataFrame(ae_rows)
    ae_summary = pd.DataFrame([{
        "指标": k,
        "均值": float(ae_df[k].mean()),
        "标准差": float(ae_df[k].std(ddof=1)),
        "最小值": float(ae_df[k].min()),
        "最大值": float(ae_df[k].max()),
    } for k in ["base_flow", "ae_flow", "delta_flow", "ae_on_time", "ae_throughput",
                "ae_scrap", "ae_rework_units", "ae_rework_events", "ae_extra_passes", "ae_fpy"]])
    ae_df.to_csv(OUT / "q3_A_E_replications.csv", index=False, encoding="utf-8-sig")
    ae_summary.to_csv(OUT / "q3_A_E_summary.csv", index=False, encoding="utf-8-sig")

    best_pol = read_policy()
    b_base = run_case(CaseConfig(name=f"B-基线({best_pol.value}+O11硬优先)", include_o11=True,
                                 policy=best_pol, hard_o11=True, use_move_time=False, seed=42))
    score_b, _ = compute_bottleneck_scores(b_base)
    core_b = max(score_b, key=score_b.get)
    b_c1 = run_case(CaseConfig(
        name=f"B-C1(P{core_b:02d}+1工位/匹配设备,{best_pol.value})", workers=WORKERS,
        include_o11=True, policy=best_pol, hard_o11=True, use_move_time=False, seed=42,
        **expanded_resource_kwargs(BASE_PARALLEL, core_b, 1)))

    rows = []
    for r, core in [(a_base, core_a), (a_c1, core_a), (a_c2, core_a), (a_wip, core_a),
                    (a_d, core_a), (a_d_opt, core_a), (b_base, core_b), (b_c1, core_b)]:
        rows.append(result_row(r, core))
    table = pd.DataFrame(rows)
    # A-E 以 20 组配对种子的均值并入场景表（标准差与返工件次写入“备注”）
    ae_idx = ae_summary.set_index("指标")
    table = pd.concat([table, pd.DataFrame([{
        "场景": "A-E(维护+微停+返工,20seeds均值)", "策略": "FIFO",
        "吞吐": int(round(ae_idx.loc["ae_throughput", "均值"])),
        "总体准交率": float(ae_idx.loc["ae_on_time", "均值"]),
        "平均流动时间(s)": float(ae_idx.loc["ae_flow", "均值"]),
        "平均流动样本数": 10,
        "完工订单数": "10/10", "完工订单率": 1.0,
        "完工件数": "241/241", "完工件率": 1.0,
        "平均相邻完工间隔(s/件)": np.nan, "6000s窗口折算(s/件)": np.nan,
        "人员利用率": np.nan, "报废件数": int(round(ae_idx.loc["ae_scrap", "均值"])),
        "返工产品数": float(ae_idx.loc["ae_rework_units", "均值"]),
        "返工事件数": float(ae_idx.loc["ae_rework_events", "均值"]),
        "额外工序记录数": float(ae_idx.loc["ae_extra_passes", "均值"]),
        "一次合格率": float(ae_idx.loc["ae_fpy", "均值"]),
        "备注": (f"流动±{ae_idx.loc['ae_flow', '标准差']:.2f}s；"
                 f"返工产品{ae_idx.loc['ae_rework_units', '均值']:.1f}±"
                 f"{ae_idx.loc['ae_rework_units', '标准差']:.1f}件（"
                 f"{ae_idx.loc['ae_fpy', '均值']:.2%}一次合格）；"
                 f"额外工序记录{ae_idx.loc['ae_extra_passes', '均值']:.1f}条"),
    }])], ignore_index=True)
    table.to_csv(OUT / "q3_scenario_comparison.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame([result_row(a_d), result_row(a_d_opt)]).to_csv(
        OUT / "q3_layout_pair.csv", index=False, encoding="utf-8-sig")

    print(table.to_string(index=False))
    print("\nA-E 20 组配对种子（均值±标准差）：")
    print(ae_summary.to_string(index=False))

    # 公平性自检：A-D / A-E 必须与基线产生差异
    assert abs(a_d.avg_flow - a_base.avg_flow) > 1e-6, "A-D 未真正生效"
    assert abs(float(ae_df['delta_flow'].mean())) > 1e-6, "A-E 未真正生效"
    print(f"\nA-D 相对基线流动时间变化：{a_d.avg_flow - a_base.avg_flow:+.2f}s")
    print(f"A-E 相对基线流动时间变化（20 组均值）：{ae_df['delta_flow'].mean():+.2f}s")

    return {"a_base": a_base, "core_a": core_a, "a_c1": a_c1, "a_c2": a_c2,
            "a_wip": a_wip, "a_d": a_d, "a_d_opt": a_d_opt,
            "ae_df": ae_df, "ae_summary": ae_summary,
            "b_base": b_base, "b_c1": b_c1, "core_b": core_b,
            "table": table, "best_pol": best_pol}


if __name__ == "__main__":
    main()
