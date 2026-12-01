# -*- coding: utf-8 -*-
"""Environment checks for the public repository.

The original project was validated with the official SimPy 4.1.1 wheel.
This repository only requires SimPy 4.x; no local compatibility shim is allowed.
"""
import sys
from pathlib import Path

import simpy

ROOT = Path(__file__).resolve().parents[1]


def test_simpy_is_official_4x():
    assert simpy.__version__.split(".")[0] == "4", simpy.__version__
    assert "simpy" in simpy.__file__, simpy.__file__


def test_no_local_simpy_shim():
    shim = list(ROOT.rglob("simpy.py")) + list(ROOT.rglob("simpy/__init__.py"))
    assert shim == [], f"local simpy shim found: {shim}"


def test_python_version():
    assert sys.version_info >= (3, 10), sys.version
