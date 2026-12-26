"""スマートフォンの指の操作を、PC のブラウザに合うマウスの操作へ直す。

Windows 版のブラウザは、タッチの無い PC として動く。そこへタッチを送ると、
サイトによっては(人の確認のチェックボックスなど)受け付けない。
"""
from __future__ import annotations

import time
from typing import Any

HELD_MAX = 0.3   # 押していた長さの上限(秒)
TAP = 10   # これより動かなければ、タップとみなす(CSS px。操作画面の判定と同じ)


class TouchToMouse:
    """1 本の指の動きを追う。タップはクリック、動かしたらホイールにする。"""

    def __init__(self) -> None:
        self._start: tuple[float, float] | None = None
        self._last = (0.0, 0.0)
        self._moved = False
        self._since = 0.0

    def convert(self, m: dict[str, Any]) -> list[dict[str, Any]]:
        """touch の入力 1 件を、mouse・wheel の入力の列へ直す。"""
        phase, points = m.get("phase"), m.get("points") or []
        if phase == "start" and points:
            self._start = self._last = _position(points[0])
            self._moved = len(points) > 1
            self._since = time.monotonic()
            return []
        if self._start is None:
            return []
        if phase == "move" and points:
            if len(points) > 1:   # 2 本の指の操作は、対応するものが無い
                self._moved = True
                self._last = _position(points[0])
                return []
            return self._move(*_position(points[0]))
        start, tapped = self._start, phase == "end" and not self._moved
        self._start = None
        if not tapped:
            return []
        at = {"type": "mouse", "x": start[0], "y": start[1]}
        # 指を離すまでタップか分からないため、離した後に、押していた長さのまま送る
        held = min(time.monotonic() - self._since, HELD_MAX)
        return [{**at, "phase": "move"}, {**at, "phase": "down"},
                {"type": "wait", "seconds": held}, {**at, "phase": "up"}]

    def _move(self, x: float, y: float) -> list[dict[str, Any]]:
        assert self._start is not None  # noqa: S101
        sx, sy = self._start
        if not self._moved and max(abs(x - sx), abs(y - sy)) <= TAP:
            return []
        self._moved = True
        dx, dy = self._last[0] - x, self._last[1] - y
        self._last = (x, y)
        # 指を置いた場所の下にあるものを動かす
        return [{"type": "wheel", "x": sx, "y": sy, "dx": dx, "dy": dy}]


def _position(point: dict[str, Any]) -> tuple[float, float]:
    return float(point["x"]), float(point["y"])
