# -*- coding: utf-8 -*-
"""pytest 共享配置：把 flowshop_v5_verified 加入 sys.path。"""
import sys
from pathlib import Path

V5 = Path(__file__).resolve().parents[1]
if str(V5) not in sys.path:
    sys.path.insert(0, str(V5))
