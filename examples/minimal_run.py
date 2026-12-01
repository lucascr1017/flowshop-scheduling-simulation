# -*- coding: utf-8 -*-
"""Minimal runnable example: simulate the baseline case and print KPIs.

No files are written; committed results under ``results/`` are left untouched.

    python examples/minimal_run.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flowshop_core import (  # noqa: E402
    CaseConfig, compute_bottleneck_scores, op_label, result_row, run_case,
)


def main() -> None:
    res = run_case(CaseConfig(name="A-baseline", seed=42))
    scores, detail = compute_bottleneck_scores(res)
    core = max(scores, key=scores.get)

    print(f"pieces completed : {res.throughput}")
    print(f"on-time rate      : {res.on_time:.3f}")
    print(f"mean flow time    : {res.avg_flow:.2f} s")
    print(f"inter-completion  : {res.mean_output_interval:.2f} s/piece")
    print(f"core bottleneck   : {op_label(core)} (score {scores[core]:.3f}, "
          f"queue {detail['Q'][core]:.2f})")


if __name__ == "__main__":
    main()
