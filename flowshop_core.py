# -*- coding: utf-8 -*-
"""Corrected discrete-event simulation core for the remote-control flow shop.

v5 (verified) = v4.1 + 定点修复：
1. 休息窗 [3600, 3900) 严禁新开工、严禁提前抽空缓冲区、严禁持设备空等；
   3600s 前已开工的工件允许跨休息窗连续加工完成（不再在 3600 处暂停）。
2. 排队等待时间计入 waiting（以 queue_enter 计时），并额外记录 service_wait。
3. 统计口径：完工订单率 / 完工件率 / on_time 分母为全部订单 /
   avg_flow 仅统计全部件数完工的订单并给出样本数。
4. 命名统一：P07 = 电性能测试（32.8 s, 8 并行位）；P10 = 外观检验（15.3 s）。

原始问题数据、资源语义（赛题工位口径）与 v4.1 保持一致；唯一一处资源语义的
"原论文口径"对照放在 resource_semantics_sensitivity 中单独输出。
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
import simpy

OPS = list(range(1, 15))
PROCESS_TIME = {
    1: 7.0, 2: 10.2, 3: 3.6, 4: 10.4, 5: 7.4, 6: 6.7, 7: 32.8,
    8: 9.8, 9: 4.7, 10: 15.3, 11: 4.2, 12: 3.1, 13: 6.6, 14: 3.3,
}
# The statement's "人力" column sums exactly to 33. The reference thesis'
# equipment-state table shows the number of actual parallel work positions.
# Most positions are staffed by 1 worker; electric testing uses 4 positions with
# 2 workers each (8 workers total). This avoids the recovered appendix's
# accidental double-counting of 8 electric-test servers x 8 workers/server.
STAFFING = {
    1: 2, 2: 2, 3: 1, 4: 4, 5: 2, 6: 2, 7: 8,
    8: 3, 9: 2, 10: 3, 11: 1, 12: 1, 13: 1, 14: 1,
}
MOVE_DISTANCE = {
    1: 1, 2: 1, 3: 1, 4: 2, 5: 1, 6: 1, 7: 5,
    8: 2, 9: 1, 10: 2, 11: 2, 12: 2, 13: 2, 14: 2,
}

# Resource semantics used in v3 (contest/raw-production interpretation).
#
# The statement's 人力 column sums exactly to 33 direct workers. The cited
# master's thesis reports multiple separate Activity positions for operations
# with 人力>1 (e.g. 2 main-board positions, 4 PCB positions), and explicitly
# says electric testing originally had many positions; it simplified that stage
# by halving both the position count and the processing time. Therefore v3
# treats 人力 as the number of parallel staffed positions, not as a crew size
# simultaneously required by one item. Each active position consumes 1 worker.
#
# For the contest data itself, electric testing keeps the raw 8 workers / 8
# computers / 32.8 s configuration rather than the thesis' simplified 4-position
# representation.
CONTEST_PARALLEL = dict(STAFFING)
CONTEST_WORKER_NEED = {i: 1 for i in OPS}

# Profiles retained only for sensitivity / historical comparison.
LEGACY_PARALLEL = {i: 1 for i in OPS}
LEGACY_PARALLEL[5] = 2
LEGACY_PARALLEL[7] = 8
LEGACY_WORKER_NEED = dict(STAFFING)

THESIS_PARALLEL = {
    1: 2, 2: 2, 3: 1, 4: 4, 5: 2, 6: 2, 7: 4,
    8: 3, 9: 2, 10: 3, 11: 1, 12: 1, 13: 1, 14: 1,
}
THESIS_WORKER_NEED = {i: 1 for i in OPS}
THESIS_WORKER_NEED[7] = 2

BASE_PARALLEL = dict(CONTEST_PARALLEL)
BASE_WORKER_NEED = dict(CONTEST_WORKER_NEED)
BASE_BUFFER = {i: 15 for i in OPS}
WORKERS = 33
TEST_COMPUTERS = 8
SCREW_MACHINES = 2
TARGET_TAKT = 3.5
T_SIM = 6000.0
DT_SAMPLE = 1.0
BREAK_START = 3600.0
BREAK_END = 3900.0
CONVEYOR_SPEED = 0.025  # 1.5 m/min = 0.025 m/s

ORDERS = [
    dict(j=1, n=28, a=0, due=4022, p=2),
    dict(j=2, n=16, a=300, due=2297, p=2),
    dict(j=3, n=35, a=0, due=5027, p=2),
    dict(j=4, n=22, a=600, due=3160, p=2),
    dict(j=5, n=19, a=900, due=2729, p=2),
    dict(j=6, n=32, a=1200, due=4597, p=2),
    dict(j=7, n=25, a=1500, due=3591, p=3),
    dict(j=8, n=13, a=1800, due=1868, p=1),
    dict(j=9, n=31, a=2100, due=4452, p=2),
    dict(j=10, n=20, a=2400, due=2873, p=2),
]
ORDER_O11 = dict(j=11, n=12, a=1800, due=2400, p=4)
ORDER_LOOKUP = {o["j"]: o for o in ORDERS + [ORDER_O11]}
PRIO_MAP = {1: 3.0, 2: 2.0, 3: 1.0, 4: 0.0}

# v5：统一工序命名，避免报告里把 P07（电性能测试）与 P10（外观检验）混读。
OP_NAME = {7: "电性能测试", 10: "外观检验"}


def op_label(op: int) -> str:
    """P07(电性能测试) / P10(外观检验) / P13 等统一标签。"""
    name = OP_NAME.get(op)
    return f"P{op:02d}({name})" if name else f"P{op:02d}"


class Strategy(Enum):
    FIFO = "FIFO"
    EDD = "EDD"
    SLACK = "SLACK"
    CR = "CR"
    PR_CR = "PR_CR"


def build_base_release_schedule(
    orders: Iterable[dict] = ORDERS,
    cycle_time: float = TARGET_TAKT,
) -> List[dict]:
    """Build the corrected base-order release schedule.

    Every item is separated by at least ``cycle_time``. If the system waits for
    a later order arrival, the global release clock is reset forward rather than
    left behind (the bug in the recovered appendix).
    """
    schedule: List[dict] = []
    last_release: Optional[float] = None
    for o in sorted(orders, key=lambda x: (x["a"], x["j"])):
        for u in range(1, o["n"] + 1):
            earliest_by_cycle = o["a"] if last_release is None else last_release + cycle_time
            release = max(float(o["a"]), float(earliest_by_cycle))
            schedule.append(
                dict(
                    time=release,
                    j=o["j"], unit_no=u, due=o["due"], p=o["p"],
                )
            )
            last_release = release
    return schedule


def build_o11_release_schedule(interval: float = 0.1) -> List[dict]:
    return [
        dict(
            time=float(ORDER_O11["a"] + (u - 1) * interval),
            j=11, unit_no=u, due=ORDER_O11["due"], p=ORDER_O11["p"],
        )
        for u in range(1, ORDER_O11["n"] + 1)
    ]


def validate_static_model() -> dict:
    base = build_base_release_schedule()
    gaps = np.diff([x["time"] for x in base]) if len(base) > 1 else np.array([])
    return {
        "staffing_sum": sum(STAFFING.values()),
        "contest_parallel_positions": sum(CONTEST_PARALLEL.values()),
        "contest_max_worker_demand": sum(
            CONTEST_PARALLEL[i] * CONTEST_WORKER_NEED[i] for i in OPS
        ),
        "legacy_max_worker_demand": sum(
            LEGACY_PARALLEL[i] * LEGACY_WORKER_NEED[i] for i in OPS
        ),
        "workers": WORKERS,
        "p07_positions": CONTEST_PARALLEL[7],
        "test_computers": TEST_COMPUTERS,
        "heat_machine_count": 1,
        "heat_machine_ops": (13,),
        "p12_fixture_mode": "dedicated_workstation_fixture",
        "min_release_gap": float(gaps.min()) if len(gaps) else np.nan,
        "all_release_gaps_ok": bool(np.all(gaps >= TARGET_TAKT - 1e-9)),
        "base_piece_count": len(base),
    }


@dataclass
class CaseConfig:
    name: str
    include_o11: bool = False
    policy: Strategy = Strategy.FIFO
    hard_o11: bool = False
    process_time: Dict[int, float] = field(default_factory=lambda: dict(PROCESS_TIME))
    parallel: Dict[int, int] = field(default_factory=lambda: dict(BASE_PARALLEL))
    worker_need: Dict[int, int] = field(default_factory=lambda: dict(BASE_WORKER_NEED))
    buffer_limit: Dict[int, int] = field(default_factory=lambda: dict(BASE_BUFFER))
    workers: int = WORKERS
    test_computers: int = TEST_COMPUTERS
    screw_machines: int = SCREW_MACHINES
    heat_machines: int = 1
    heat_resource_ops: Tuple[int, ...] = (13,)
    use_move_time: bool = False
    move_distance: Dict[int, float] = field(default_factory=lambda: dict(MOVE_DISTANCE))
    conveyor_speed: float = CONVEYOR_SPEED
    o11_release_interval: float = 0.1
    maintenance: Optional[dict] = None
    microstop: Optional[dict] = None
    rework: Optional[dict] = None
    seed: int = 42


@dataclass
class SimResult:
    config: CaseConfig
    records: pd.DataFrame
    completed: pd.DataFrame
    scrapped: pd.DataFrame
    orders: pd.DataFrame
    throughput: int
    on_time: float
    avg_flow: float
    mean_output_interval: float
    window_sec_per_output: float
    worker_util: float
    op_util: Dict[int, float]
    avg_queue: Dict[int, float]
    avg_wait: Dict[int, float]
    samples: pd.DataFrame
    # v5 统计口径
    finished_orders: int = 0
    total_orders: int = 0
    finished_units: int = 0
    total_units: int = 0
    avg_flow_n: int = 0
    # 返工口径（v5.1）：区分“返工产品数 / 返工事件数 / 额外工序记录数”
    rework_units: int = 0
    rework_events: int = 0
    rework_extra_passes: int = 0
    first_pass_yield: float = float("nan")


class DynamicPriorityBuffer:
    """Capacity-limited queue whose priority is recomputed when service starts."""

    def __init__(self, env, capacity: int, key_fn):
        self.env = env
        self.capacity = int(capacity)
        self.key_fn = key_fn
        self.items: List[dict] = []
        self._slots = simpy.Container(env, capacity=self.capacity, init=self.capacity)
        self._count = simpy.Container(env, capacity=self.capacity, init=0)

    def put(self, item):
        yield self._slots.get(1)
        self.items.append(item)
        yield self._count.put(1)

    def get(self):
        yield self._count.get(1)
        idx = min(
            range(len(self.items)),
            key=lambda k: self.key_fn(self.items[k], self.env.now),
        )
        item = self.items.pop(idx)
        yield self._slots.put(1)
        return item

    def __len__(self):
        return len(self.items)


class TimeSeriesSampler:
    def __init__(self, env, dt: float = DT_SAMPLE):
        self.env = env
        self.dt = dt
        self.rows: List[dict] = []

    def run(self, shop, until_time: float):
        while self.env.now <= until_time + 1e-9:
            row = {"time": self.env.now, "workers_active": shop.workers_active}
            for i in OPS:
                row[f"Q{i}"] = len(shop.buffers[i])
                row[f"busy{i}"] = shop.busy[i]
            self.rows.append(row)
            yield self.env.timeout(self.dt)


class ShopFloor:
    def __init__(self, env, cfg: CaseConfig):
        self.env = env
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.seq = 0

        self.worker_pool = simpy.Container(
            env, capacity=cfg.workers, init=cfg.workers
        )
        # Equipment counts from the statement. If a scenario expands op 5/7,
        # the matching device capacity is expanded with the processing position.
        self.test = simpy.Resource(env, capacity=cfg.test_computers)
        self.screw = simpy.Resource(env, capacity=cfg.screw_machines)
        self.heat = simpy.Resource(env, capacity=cfg.heat_machines)

        self.buffers = {
            i: DynamicPriorityBuffer(
                env,
                cfg.buffer_limit[i],
                key_fn=lambda item, now, op=i: self.priority_key(item, op, now),
            )
            for i in OPS
        }

        self.records: List[dict] = []
        self.completed: List[dict] = []
        self.scrapped: List[dict] = []
        self.order_finish_times = defaultdict(list)
        self.waiting = {i: [] for i in OPS}
        self.busy = {i: 0 for i in OPS}
        self.workers_active = 0
        self.micro_intervals = self._build_microstop_intervals()

        for i in OPS:
            for sid in range(cfg.parallel[i]):
                env.process(self.server(i, sid))

    def remaining_work(self, op: int) -> float:
        rem = sum(self.cfg.process_time[k] for k in range(op, 15))
        if self.cfg.use_move_time and self.cfg.conveyor_speed > 0:
            rem += sum(
                self.cfg.move_distance[k] / self.cfg.conveyor_speed
                for k in range(op, 14)
            )
        return max(rem, 1e-9)

    def priority_key(self, item: dict, op: int, now: float):
        # Non-preemptive hard priority: O11 jumps ahead of every *waiting* item,
        # but does not interrupt a job that has already begun processing.
        if self.cfg.include_o11 and self.cfg.hard_o11 and item["j"] == 11:
            return (-1e18, item["queue_seq"])

        if self.cfg.policy == Strategy.FIFO:
            return (item["queue_seq"], item["queue_seq"])

        due = float(item["due"])
        rem = self.remaining_work(op)
        slack = due - now - rem
        cr = (due - now) / rem
        pr = PRIO_MAP.get(item.get("p", 2), 2.0)

        if self.cfg.policy == Strategy.EDD:
            return (due, item["queue_seq"])
        if self.cfg.policy == Strategy.SLACK:
            return (slack, item["queue_seq"])
        if self.cfg.policy == Strategy.CR:
            return (cr, item["queue_seq"])
        if self.cfg.policy == Strategy.PR_CR:
            return (0.6 * pr + 0.4 * cr, item["queue_seq"])
        return (item["queue_seq"], item["queue_seq"])

    def _build_microstop_intervals(self) -> List[Tuple[float, float]]:
        cfg = self.cfg.microstop
        if not cfg:
            return []
        mtbf = float(cfg.get("mtbf", 1200.0))
        repair = float(cfg.get("repair", 30.0))
        t = float(self.rng.exponential(mtbf))
        out = []
        while t < T_SIM:
            out.append((t, min(T_SIM, t + repair)))
            t += repair + float(self.rng.exponential(mtbf))
        return out

    def _pause_end(self, op: int) -> Optional[float]:
        """若当前处于禁止【新开工】的窗口，返回窗口结束时刻，否则 None。

        包含：班组休息 [3600, 3900)、设备维护、设备微停。
        休息窗只禁止新开工，不打断已开工工件（见 _process_with_pauses）。
        """
        now = self.env.now
        end: Optional[float] = None
        if BREAK_START <= now < BREAK_END:
            end = BREAK_END
        m = self.cfg.maintenance
        if m and op == m.get("op") and float(m["start"]) <= now < float(m["end"]):
            end = max(end or 0.0, float(m["end"]))
        ms = self.cfg.microstop
        if ms and op == ms.get("op"):
            for a, b in self.micro_intervals:
                if a <= now < b:
                    end = max(end or 0.0, b)
                    break
        return end

    def _next_downtime(self, op: int, now: float) -> Optional[Tuple[float, float, str]]:
        """加工过程中会打断作业的停机（维护/微停）；休息窗不打断在制工件。"""
        pauses: List[Tuple[float, float, str]] = []
        m = self.cfg.maintenance
        if m and op == m.get("op"):
            pauses.append((float(m["start"]), float(m["end"]), "maintenance"))
        ms = self.cfg.microstop
        if ms and op == ms.get("op"):
            pauses.extend((a, b, "microstop") for a, b in self.micro_intervals)

        candidates = [(a, b, tag) for a, b, tag in pauses if b > now + 1e-12]
        if not candidates:
            return None
        return min(candidates, key=lambda x: x[0] if x[0] >= now else now)

    def _wait_until_startable(self, op: int):
        """取件 / 占资源 / 开工前调用：处于禁开窗口时等到窗口结束。"""
        while True:
            end = self._pause_end(op)
            if end is None:
                return
            yield self.env.timeout(end - self.env.now)

    def _process_with_pauses(self, op: int, work_time: float):
        """加工过程：只被维护/微停打断；班组休息不打断已开工工件（跨休息继续）。"""
        remaining = float(work_time)
        while remaining > 1e-9:
            now = self.env.now
            nxt = self._next_downtime(op, now)
            if nxt is None:
                self.busy[op] += 1
                self.workers_active += self.cfg.worker_need[op]
                yield self.env.timeout(remaining)
                self.busy[op] -= 1
                self.workers_active -= self.cfg.worker_need[op]
                return

            a, b, _ = nxt
            if a <= now < b:
                yield self.env.timeout(b - now)
                continue

            available = max(0.0, a - now)
            if remaining <= available + 1e-12:
                self.busy[op] += 1
                self.workers_active += self.cfg.worker_need[op]
                yield self.env.timeout(remaining)
                self.busy[op] -= 1
                self.workers_active -= self.cfg.worker_need[op]
                return

            if available > 0:
                self.busy[op] += 1
                self.workers_active += self.cfg.worker_need[op]
                yield self.env.timeout(available)
                self.busy[op] -= 1
                self.workers_active -= self.cfg.worker_need[op]
                remaining -= available
            yield self.env.timeout(b - self.env.now)

    def _put_to_op(self, item: dict, op: int):
        self.seq += 1
        item = dict(item)
        item["op"] = op
        item["queue_seq"] = self.seq
        item["queue_enter"] = self.env.now
        yield self.env.process(self.buffers[op].put(item))

    def _route_after(self, item: dict, op: int):
        if op == 7 and self.cfg.rework:
            rw = self.cfg.rework
            pass_prob = float(rw.get("gamma", 0.97))
            if self.rng.random() > pass_prob:
                count = int(item.get("rework_count", 0))
                kmax = int(rw.get("kmax", 2))
                if count >= kmax:
                    self.scrapped.append(
                        dict(time=self.env.now, order=item["j"], unit=item["unit_no"], op=op)
                    )
                    return
                yield self.env.timeout(float(rw.get("t_rework", 30.0)))
                probs = rw.get("back_to_probs")
                if probs:
                    ops = np.array(list(probs.keys()), dtype=int)
                    ps = np.array(list(probs.values()), dtype=float)
                    ps = ps / ps.sum()
                    back_to = int(self.rng.choice(ops, p=ps))
                else:
                    back_to = int(rw.get("back_to", 2))
                nxt = dict(item)
                nxt["rework_count"] = count + 1
                yield self.env.process(self._put_to_op(nxt, back_to))
                return

        if op < 14:
            if self.cfg.use_move_time and self.cfg.conveyor_speed > 0:
                # Use the row's movement distance as the transfer after that operation.
                move_t = self.cfg.move_distance[op] / self.cfg.conveyor_speed
                if move_t > 0:
                    yield self.env.timeout(move_t)
            yield self.env.process(self._put_to_op(item, op + 1))
        else:
            finish = self.env.now
            self.completed.append(
                dict(time=finish, order=item["j"], unit=item["unit_no"])
            )
            self.order_finish_times[item["j"]].append(finish)

    # ---------------- v5：休息窗安全取件与资源获取 ----------------
    def _take_item(self, op: int):
        item = yield self.env.process(self.buffers[op].get())
        item["_got_at"] = float(self.env.now)
        return item

    def _put_back(self, op: int, item: dict):
        yield self.env.process(self.buffers[op].put(item))

    def _acquire_resource(self, resource, op: int):
        """申请设备：若等待期间跨入禁开窗口，立即释放并等到窗口结束再重试。"""
        while True:
            req = resource.request()
            yield req
            if self._pause_end(op) is None:
                return req
            resource.release(req)
            yield from self._wait_until_startable(op)

    def _acquire_workers(self, need: int, op: int):
        if need <= 0:
            return
        while True:
            yield self.worker_pool.get(need)
            if self._pause_end(op) is None:
                return
            yield self.worker_pool.put(need)
            yield from self._wait_until_startable(op)

    def _release_equipment(self, op: int, equip_req, heat_req) -> None:
        if equip_req is not None:
            if op == 7:
                self.test.release(equip_req)
            elif op == 5:
                self.screw.release(equip_req)
        if heat_req is not None:
            self.heat.release(heat_req)

    def server(self, op: int, sid: int):
        while True:
            # 1) 取件前先过休息窗：休息期内不从缓冲区抽件
            yield from self._wait_until_startable(op)
            item = yield from self._take_item(op)

            while True:
                # 2) 等取件期间跨入休息窗 → 放回缓冲区，窗口结束后再取
                if self._pause_end(op) is not None:
                    yield from self._put_back(op, item)
                    yield from self._wait_until_startable(op)
                    item = yield from self._take_item(op)
                    continue

                # 3) 申请设备（等待期内跨窗则释放并重试）
                heat_req = None
                equip_req = None
                if op in self.cfg.heat_resource_ops:
                    heat_req = yield from self._acquire_resource(self.heat, op)
                if op == 7:
                    equip_req = yield from self._acquire_resource(self.test, op)
                elif op == 5:
                    equip_req = yield from self._acquire_resource(self.screw, op)

                # 4) 申请共享工人（同样跨窗释放重试）
                need = int(self.cfg.worker_need[op])
                yield from self._acquire_workers(need, op)

                # 5) 开工前二次校验：任何资源到手后发现进入禁开窗口，全部退回重来
                if self._pause_end(op) is None:
                    break
                if need > 0:
                    yield self.worker_pool.put(need)
                self._release_equipment(op, equip_req, heat_req)
                yield from self._put_back(op, item)
                yield from self._wait_until_startable(op)
                item = yield from self._take_item(op)

            start = self.env.now
            arrive = float(item["queue_enter"])
            got_at = float(item.get("_got_at", start))
            self.waiting[op].append(start - arrive)          # 含缓冲区排队时间
            rec_idx = len(self.records)
            self.records.append(
                dict(
                    order=item["j"], unit=item["unit_no"], op=op, server=sid,
                    start=start, finish=None, queue_enter=arrive, got_at=got_at,
                    queue_wait=start - arrive, service_wait=start - got_at,
                    rework_count=item.get("rework_count", 0),
                )
            )

            yield from self._process_with_pauses(op, self.cfg.process_time[op])
            finish = self.env.now
            self.records[rec_idx]["finish"] = finish

            if need > 0:
                yield self.worker_pool.put(need)
            self._release_equipment(op, equip_req, heat_req)

            # Preserve the submitted model's blocking-after-service behavior when
            # transport time is outside the clock: a full downstream buffer blocks
            # the upstream server. When explicit conveyor travel is enabled (D
            # layout experiment), travel occurs outside the processing station.
            if self.cfg.use_move_time:
                self.env.process(self._route_after(item, op))
            else:
                yield self.env.process(self._route_after(item, op))

    def _release_schedule(self, schedule: List[dict]):
        for rec in schedule:
            if self.env.now < rec["time"]:
                yield self.env.timeout(rec["time"] - self.env.now)
            item = dict(rec)
            item["created"] = self.env.now
            item["rework_count"] = 0
            yield self.env.process(self._put_to_op(item, 1))

    def source(self):
        self.env.process(self._release_schedule(build_base_release_schedule()))
        if self.cfg.include_o11:
            self.env.process(
                self._release_schedule(
                    build_o11_release_schedule(self.cfg.o11_release_interval)
                )
            )
        yield self.env.timeout(0)


def summarize_orders(order_finish_times, orders: List[dict], t_sim: float = T_SIM) -> pd.DataFrame:
    """订单级汇总（v5 纯函数，便于单测）。

    - 只有 finished_units >= n 才算 complete，c_j 才是交付时间；
    - 未完工订单 c_j = NaN、on_time = False，tardiness 记为 t_sim - due（保守计迟到）。
    """
    rows = []
    for o in orders:
        finishes = sorted(order_finish_times.get(o["j"], []))
        complete_all = len(finishes) >= o["n"]
        c_j = max(finishes) if complete_all else np.nan
        on_time = bool(complete_all and c_j <= o["due"] + 1e-9)
        tard = max(0.0, c_j - o["due"]) if complete_all else max(0.0, t_sim - o["due"])
        rows.append({**o, "finished_units": len(finishes), "complete": complete_all,
                     "c_j": c_j, "tardiness": tard, "on_time": on_time})
    return pd.DataFrame(rows)


def run_case(cfg: CaseConfig) -> SimResult:
    env = simpy.Environment()
    shop = ShopFloor(env, cfg)
    env.process(shop.source())
    sampler = TimeSeriesSampler(env)
    env.process(sampler.run(shop, T_SIM))
    env.run(until=T_SIM)

    rec_df = pd.DataFrame(shop.records)
    done_df = pd.DataFrame(shop.completed)
    scrap_df = pd.DataFrame(shop.scrapped)
    if not done_df.empty:
        done_df = done_df.sort_values("time").reset_index(drop=True)

    orders = list(ORDERS) + ([ORDER_O11] if cfg.include_o11 else [])
    orders_df = summarize_orders(shop.order_finish_times, orders, T_SIM)

    throughput = len(done_df)
    # v5 统计口径：准交率分母固定为全部订单；未完工订单的 tardiness 记为 T_SIM - due（计迟到）
    on_time_rate = float(orders_df["on_time"].mean()) if len(orders_df) else np.nan
    finished_orders = int(orders_df["complete"].sum())
    total_orders = int(len(orders_df))
    finished_units = int(orders_df["finished_units"].sum())
    total_units = int(sum(o["n"] for o in orders))
    completed_orders = orders_df[orders_df["complete"] & orders_df["c_j"].notna()]
    if len(completed_orders):
        created_map = {o["j"]: o["a"] for o in orders}
        avg_flow = float(np.mean([
            row.c_j - created_map[int(row.j)] for row in completed_orders.itertuples()
        ]))
    else:
        avg_flow = np.nan

    if throughput >= 2:
        times = done_df["time"].to_numpy(dtype=float)
        mean_gap = float(np.mean(np.diff(times)))
    else:
        mean_gap = np.nan
    window_interval = float(T_SIM / throughput) if throughput else np.nan

    # v5.1 返工口径：只有真正回退的“产品数/事件数”才与 97% 一次合格率可比；
    # 记录级 rework_count>0 是“被返工影响的工序记录数”，不能当作件次。
    if cfg.rework and len(rec_df):
        p07 = rec_df[rec_df["op"] == 7]
        g = p07.groupby(["order", "unit"])["rework_count"].max() if len(p07) else pd.Series(dtype=float)
        rework_units = int((g > 0).sum())
        rework_events = int(g.sum())
        rework_extra = int((rec_df["rework_count"] > 0).sum())
        units_entered_p07 = int(g.shape[0]) if len(g) else 0
        first_pass_yield = (1.0 - rework_units / units_entered_p07) if units_entered_p07 else float("nan")
    else:
        rework_units = rework_events = rework_extra = 0
        first_pass_yield = float("nan") if cfg.rework else 1.0

    samples = pd.DataFrame(sampler.rows)
    worker_util = float(samples["workers_active"].mean() / cfg.workers) if len(samples) else 0.0
    op_util = {
        i: float(samples[f"busy{i}"].mean() / max(1, cfg.parallel[i])) if len(samples) else 0.0
        for i in OPS
    }
    avg_queue = {
        i: float(samples[f"Q{i}"].mean()) if len(samples) else 0.0
        for i in OPS
    }
    avg_wait = {
        i: float(np.mean(shop.waiting[i])) if shop.waiting[i] else 0.0
        for i in OPS
    }

    return SimResult(
        config=cfg, records=rec_df, completed=done_df, scrapped=scrap_df,
        orders=orders_df, throughput=throughput, on_time=on_time_rate,
        avg_flow=avg_flow, mean_output_interval=mean_gap,
        window_sec_per_output=window_interval, worker_util=worker_util,
        op_util=op_util, avg_queue=avg_queue, avg_wait=avg_wait, samples=samples,
        finished_orders=finished_orders, total_orders=total_orders,
        finished_units=finished_units, total_units=total_units,
        avg_flow_n=int(len(completed_orders)),
        rework_units=rework_units, rework_events=rework_events,
        rework_extra_passes=rework_extra, first_pass_yield=first_pass_yield,
    )


WEIGHTS = dict(W=0.40, Q=0.35, U=0.25)


def _norm_by_max(d: Dict[int, float]):
    vmax = max(d.values()) if d else 1.0
    vmax = vmax if vmax > 0 else 1.0
    return {k: v / vmax for k, v in d.items()}


def compute_bottleneck_scores(res: SimResult):
    """Observed-congestion bottleneck score.

    v2 inherited processing time and manpower terms from the submitted paper.
    Under the corrected station semantics those configuration terms can
    double-count a stage (long processing time is already reflected through
    queue/wait/utilization) and can falsely favor stages merely because they
    have more installed positions. v3 therefore uses only simulation outputs:
    average wait, average queue and position utilization.
    """
    W = res.avg_wait
    U = res.op_util
    Q = res.avg_queue
    Wn, Qn, Un = map(_norm_by_max, (W, Q, U))
    scores = {
        i: WEIGHTS["W"] * Wn[i] + WEIGHTS["Q"] * Qn[i] + WEIGHTS["U"] * Un[i]
        for i in OPS
    }
    effective_cycle = {
        i: res.config.process_time[i] / max(1, res.config.parallel[i]) for i in OPS
    }
    return scores, dict(W=W, U=U, Q=Q, Wn=Wn, Un=Un, Qn=Qn, effective_cycle=effective_cycle)


def result_row(res: SimResult, core_op: Optional[int] = None) -> dict:
    row = {
        "场景": res.config.name,
        "策略": res.config.policy.value,
        "吞吐": res.throughput,
        "总体准交率": res.on_time,
        "平均流动时间(s)": res.avg_flow,
        "平均流动样本数": res.avg_flow_n,
        "完工订单数": f"{res.finished_orders}/{res.total_orders}",
        "完工订单率": res.finished_orders / max(1, res.total_orders),
        "完工件数": f"{res.finished_units}/{res.total_units}",
        "完工件率": res.finished_units / max(1, res.total_units),
        "平均相邻完工间隔(s/件)": res.mean_output_interval,
        "6000s窗口折算(s/件)": res.window_sec_per_output,
        "人员利用率": res.worker_util,
        "报废件数": len(res.scrapped),
        "返工产品数": res.rework_units,
        "返工事件数": res.rework_events,
        "额外工序记录数": res.rework_extra_passes,
        "一次合格率": res.first_pass_yield,
    }
    if core_op is not None:
        row[f"{op_label(core_op)}利用率"] = res.op_util[core_op]
        row[f"{op_label(core_op)}平均队列"] = res.avg_queue[core_op]
    o11 = res.orders[res.orders["j"] == 11]
    if len(o11):
        row["O11准交"] = bool(o11.iloc[0]["on_time"])
        row["O11完工(s)"] = float(o11.iloc[0]["c_j"]) if pd.notna(o11.iloc[0]["c_j"]) else np.nan
        row["O11迟期(s)"] = float(o11.iloc[0]["tardiness"])
    else:
        row["O11准交"] = np.nan
        row["O11迟期(s)"] = np.nan
    return row
