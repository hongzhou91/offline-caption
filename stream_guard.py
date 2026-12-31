"""音频流守护：切换应用/窗口失焦导致麦克风流短暂中断时自动重连。

字幕会话的生命周期由 worker 线程和本守护器维护，与窗口焦点、最小化无关。
只有当麦克风持续中断超过阈值（默认 30 秒）才放弃并提示用户。
"""

from __future__ import annotations


class StreamGuard:
    def __init__(self, is_active, reopen, max_failures: int = 30) -> None:
        self.is_active = is_active
        self.reopen = reopen
        self.max_failures = max_failures
        self.failures = 0
        self.recovering = False

    def step(self) -> str:
        """检查一次音频流状态，返回 'ok' | 'interrupted' | 'recovered' | 'failed'。"""
        if self.is_active():
            if self.recovering:
                self.recovering = False
                self.failures = 0
                return "recovered"
            self.failures = 0
            return "ok"

        self.recovering = True
        self.failures += 1
        if self.failures > self.max_failures:
            return "failed"
        try:
            self.reopen()
        except Exception:
            pass
        return "interrupted"

    def reset(self) -> None:
        self.failures = 0
        self.recovering = False
