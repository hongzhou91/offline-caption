"""音频流守护单元测试（纯标准库，无需麦克风 / GUI）"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stream_guard import StreamGuard  # noqa: E402


class StreamGuardTests(unittest.TestCase):
    def test_healthy_stream(self) -> None:
        opens = []
        guard = StreamGuard(is_active=lambda: True, reopen=lambda: opens.append(1))
        self.assertEqual(guard.step(), "ok")
        self.assertEqual(guard.step(), "ok")
        self.assertEqual(opens, [])

    def test_transient_interruption_recovers(self) -> None:
        active = {"value": True}
        opens = []

        def reopen() -> None:
            opens.append(1)
            active["value"] = True  # 重连成功

        guard = StreamGuard(is_active=lambda: active["value"], reopen=reopen)
        active["value"] = False
        self.assertEqual(guard.step(), "interrupted")
        self.assertEqual(len(opens), 1)
        self.assertEqual(guard.step(), "recovered")
        self.assertEqual(guard.failures, 0)
        self.assertEqual(guard.step(), "ok")

    def test_persistent_failure_gives_up_after_threshold(self) -> None:
        guard = StreamGuard(is_active=lambda: False, reopen=lambda: None, max_failures=3)
        self.assertEqual(guard.step(), "interrupted")
        self.assertEqual(guard.step(), "interrupted")
        self.assertEqual(guard.step(), "interrupted")
        self.assertEqual(guard.step(), "failed")

    def test_reopen_exception_does_not_crash_watchdog(self) -> None:
        def boom() -> None:
            raise RuntimeError("device busy")

        guard = StreamGuard(is_active=lambda: False, reopen=boom, max_failures=2)
        self.assertEqual(guard.step(), "interrupted")
        self.assertEqual(guard.step(), "interrupted")
        self.assertEqual(guard.step(), "failed")


if __name__ == "__main__":
    unittest.main()
