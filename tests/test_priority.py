# -*- coding: utf-8 -*-
"""动态优先级：key 必须在出队（开工）时刻用当前 env.now 重新计算。"""
import pytest
import simpy

from flowshop_core import CaseConfig, DynamicPriorityBuffer, ShopFloor, Strategy


def test_dynamic_buffer_recomputes_at_dequeue():
    env = simpy.Environment()
    buf = DynamicPriorityBuffer(
        env, 5, key_fn=lambda item, now: (abs(item["x"] - now), item["x"]))

    got = []

    def producer():
        for x in (0.0, 10.0):
            yield from buf.put({"x": x})

    def consumer():
        yield env.timeout(0.0)
        a = yield from buf.get()      # now=0 -> x=0 最近
        yield env.timeout(10.0)
        b = yield from buf.get()      # now=10 -> x=10 最近

        got.extend([a["x"], b["x"]])

    env.process(producer())
    env.process(consumer())
    env.run()
    assert got == [0.0, 10.0]


def test_slack_cr_depend_on_now_ed_too():
    env = simpy.Environment()
    item = dict(j=1, due=1000.0, p=2, queue_seq=1, queue_enter=0.0)

    slack_shop = ShopFloor(env, CaseConfig(name="s", policy=Strategy.SLACK, seed=1))
    s0 = slack_shop.priority_key(item, 5, 0.0)[0]
    s1 = slack_shop.priority_key(item, 5, 100.0)[0]
    assert s0 - s1 == pytest.approx(100.0)

    cr_shop = ShopFloor(env, CaseConfig(name="c", policy=Strategy.CR, seed=1))
    c0 = cr_shop.priority_key(item, 5, 0.0)[0]
    c1 = cr_shop.priority_key(item, 5, 100.0)[0]
    assert c1 < c0

    edd_shop = ShopFloor(env, CaseConfig(name="e", policy=Strategy.EDD, seed=1))
    assert edd_shop.priority_key(item, 5, 0.0)[0] == edd_shop.priority_key(item, 5, 100.0)[0]


def test_hard_o11_priority_is_constant_and_top():
    env = simpy.Environment()
    shop = ShopFloor(env, CaseConfig(name="o", include_o11=True, hard_o11=True,
                                     policy=Strategy.EDD, seed=1))
    o11 = dict(j=11, due=2400.0, p=4, queue_seq=99, queue_enter=0.0)
    normal = dict(j=1, due=4022.0, p=2, queue_seq=100, queue_enter=0.0)
    assert shop.priority_key(o11, 5, 1000.0)[0] < shop.priority_key(normal, 5, 1000.0)[0]
    assert shop.priority_key(o11, 5, 1000.0)[0] == shop.priority_key(o11, 5, 2000.0)[0]
