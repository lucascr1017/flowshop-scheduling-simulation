# -*- coding: utf-8 -*-
"""休息窗 [3600, 3900) 行为测试。

覆盖：阻塞等取件、等设备、等工人期间跨入休息窗；零新开工、零无效设备空占、
       不提前抽空缓冲区，同时保留 3600s 前已开工工件跨休息继续加工。
"""
import numpy as np
import simpy

from flowshop_core import (
    BREAK_END, BREAK_START, OPS, PROCESS_TIME, T_SIM, CaseConfig, ShopFloor,
)


def _slow_cfg(scale: float = 5.0) -> CaseConfig:
    """把加工时间放慢 5 倍，使生产跨越 3600s 休息窗。"""
    return CaseConfig(
        name="slow",
        process_time={i: v * scale for i, v in PROCESS_TIME.items()},
        seed=42,
    )


def test_break_window_no_new_start_and_continuation():
    cfg = _slow_cfg()
    env = simpy.Environment()
    shop = ShopFloor(env, cfg)
    env.process(shop.source())
    env.run(until=T_SIM)

    rec = shop.records
    starts = np.array([r["start"] for r in rec])
    gots = np.array([r["got_at"] for r in rec])
    assert not ((starts >= BREAK_START) & (starts < BREAK_END)).any(), "休息窗内出现新开工"
    assert not ((gots >= BREAK_START) & (gots < BREAK_END)).any(), "休息窗内从缓冲区取件"

    cross = [r for r in rec if r["start"] < BREAK_START < r["finish"]]
    assert len(cross) > 0, "场景应存在跨休息窗继续加工的工件"
    for r in cross:
        # 已开工工件不得被休息窗打断
        assert abs((r["finish"] - r["start"]) - cfg.process_time[r["op"]]) < 1e-6


def test_break_window_no_idle_resource_holding():
    cfg = _slow_cfg()
    env = simpy.Environment()
    shop = ShopFloor(env, cfg)
    env.process(shop.source())
    env.run(until=3799.0)   # 休息窗中段：所有 3600 前开工的工件都已结束（5x 后最长 164s）

    assert len(shop.test.users) == 0
    assert len(shop.screw.users) == 0
    assert len(shop.heat.users) == 0
    assert shop.worker_pool.level == cfg.workers


def test_break_window_buffer_not_drained():
    cfg = _slow_cfg()
    env = simpy.Environment()
    shop = ShopFloor(env, cfg)

    samples = []

    def sample():
        while env.now <= T_SIM:
            samples.append((env.now, {i: len(shop.buffers[i]) for i in OPS}))
            yield env.timeout(1.0)

    env.process(shop.source())
    env.process(sample())
    env.run(until=T_SIM)

    at_break = next(q for t, q in samples if abs(t - BREAK_START) < 1e-9)
    during = [q for t, q in samples if BREAK_START + 1 <= t < BREAK_END - 1]
    assert during
    for q in during:
        for i in OPS:
            # 休息期内不允许有任何出队：队列长度不得下降（只可能因上游完工而增加）
            assert q[i] >= at_break[i] - 1e-9, f"休息期内缓冲区被抽空: op={i}"


# ---------------- 三类“等待期间跨入休息窗”的定点测试 ----------------
def test_blocked_get_crossing_break_returns_item_and_waits():
    """阻塞等取件时跨入休息窗：取到后必须放回，3900 后才能再取并开工。"""
    cfg = CaseConfig(name="blocked_get", seed=1)
    env = simpy.Environment()
    shop = ShopFloor(env, cfg)

    def supplier():
        yield env.timeout(BREAK_START + 0.2)
        item = dict(j=999, unit_no=1, due=9999.0, p=2, queue_seq=1,
                    queue_enter=env.now, rework_count=0, op=10)
        yield from shop.buffers[10].put(item)

    env.process(supplier())
    env.run(until=4000.0)
    rec = [r for r in shop.records if r["op"] == 10 and r["order"] == 999]
    assert len(rec) == 1
    assert rec[0]["start"] >= BREAK_END - 1e-9
    assert rec[0]["got_at"] >= BREAK_END - 1e-9


def test_equipment_wait_crossing_break_releases_and_retries():
    """等设备期间跨入休息窗：到手后立刻释放，3900 再申请。"""
    env = simpy.Environment()
    shop = ShopFloor(env, CaseConfig(name="equip", seed=1))
    res = simpy.Resource(env, capacity=1)
    times = {}

    def holder():
        req = res.request()
        yield req
        yield env.timeout(BREAK_START + 100.0 - env.now)  # 3590 -> 3700
        res.release(req)

    def waiter():
        yield env.timeout(BREAK_START - 10.0)             # 3590 开始排队
        req = yield from shop._acquire_resource(res, 7)
        times["acquired"] = env.now
        res.release(req)

    env.process(holder())
    env.process(waiter())
    env.run(until=BREAK_END + 100.0)
    assert times["acquired"] == BREAK_END
    assert len(res.users) == 0


def test_worker_wait_crossing_break_releases_and_retries():
    """等工人期间跨入休息窗：到手后立刻归还，3900 再取。"""
    env = simpy.Environment()
    shop = ShopFloor(env, CaseConfig(name="worker", workers=1, seed=1))
    times = {}

    def holder():
        yield shop.worker_pool.get(1)
        yield env.timeout(BREAK_START + 100.0 - env.now)  # 3590 -> 3700
        yield shop.worker_pool.put(1)

    def waiter():
        yield env.timeout(BREAK_START - 10.0)
        yield from shop._acquire_workers(1, 10)
        times["acquired"] = env.now
        yield shop.worker_pool.put(1)

    env.process(holder())
    env.process(waiter())
    env.run(until=BREAK_END + 100.0)
    assert times["acquired"] == BREAK_END
    assert shop.worker_pool.level == 1
