"""离线字幕 · 个性化档案与配置包管理（纯标准库，严格离线）

设计目标：
- 一个档案对应一个人/一个场景（如「妈妈·医院」「爸爸·在家」），保存字号、
  主题、麦克风、保存目录、切句参数与纠正词库。
- 「标准模式 / 长辈模式」属于档案的显示偏好，一键切换，互不干扰。
- 配置包可导出/导入为本地 JSON 文件，供子女离线代配，不经过任何服务器。
- 兼容旧版 settings.json（仅 transcript_dir / device 两个字段）。
"""

from __future__ import annotations

import copy
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

SETTINGS_VERSION = 1
PROFILE_FORMAT = "offline-caption-profile"
DEFAULT_PROFILE_NAME = "默认"

THEMES = ("dark", "high_contrast", "warm")
FONT_PRESETS = (19, 28, 36, 48)
MODE_PRESETS = {
    "standard": {"font_size": 19, "theme": "dark", "show_partial": True},
    "elder": {"font_size": 36, "theme": "high_contrast", "show_partial": False},
}

# 主题配色：深色（原版）、高对比黑白（长辈）、暖色护眼
THEME_COLORS = {
    "dark": {
        "bg": "#0b1220",
        "panel": "#111827",
        "card": "#1f2937",
        "text_box": "#070d18",
        "text": "#f8fafc",
        "muted": "#94a3b8",
        "accent": "#22c55e",
        "accent_dark": "#15803d",
        "accent_text": "#052e16",
        "button": "#1f2937",
        "button_text": "#e5e7eb",
        "stop_text": "#fca5a5",
        "danger": "#ef4444",
        "warning": "#f59e0b",
        "time": "#64748b",
        "system": "#cbd5e1",
    },
    "high_contrast": {
        "bg": "#000000",
        "panel": "#000000",
        "card": "#111111",
        "text_box": "#000000",
        "text": "#ffffff",
        "muted": "#e6e6e6",
        "accent": "#ffe600",
        "accent_dark": "#ccb800",
        "accent_text": "#000000",
        "button": "#1a1a1a",
        "button_text": "#ffffff",
        "stop_text": "#ff8a8a",
        "danger": "#ff4d4d",
        "warning": "#ffe600",
        "time": "#d9d9d9",
        "system": "#ffffff",
    },
    "warm": {
        "bg": "#f5efe3",
        "panel": "#ede4d3",
        "card": "#fffaf0",
        "text_box": "#fffdf7",
        "text": "#1c1917",
        "muted": "#57534e",
        "accent": "#15803d",
        "accent_dark": "#166534",
        "accent_text": "#ffffff",
        "button": "#e7ddc9",
        "button_text": "#1c1917",
        "stop_text": "#b91c1c",
        "danger": "#b91c1c",
        "warning": "#b45309",
        "time": "#78716c",
        "system": "#292524",
    },
}


def default_profile() -> dict[str, Any]:
    return {
        "mode": "standard",
        "font_size": 19,
        "theme": "dark",
        "show_timestamp": False,  # 界面默认不显示逐句时间戳；txt 始终保留
        "show_partial": True,
        "always_on_top": False,
        "vad_silence": 0.35,
        "max_segment_seconds": 6.0,
        "transcript_dir": "",
        "device": None,
        "replacements": [],
    }


def default_settings() -> dict[str, Any]:
    return {
        "version": SETTINGS_VERSION,
        "active_profile": DEFAULT_PROFILE_NAME,
        "profiles": {DEFAULT_PROFILE_NAME: default_profile()},
    }


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def clean_profile_name(name: str) -> str:
    """清洗档案名，禁止路径分隔符和控制字符。"""
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "", str(name)).strip()
    return name[:40]


def sanitize_profile(raw: Any) -> dict[str, Any]:
    """把任意字典清洗成合法的档案配置，缺省项用默认值补齐。"""
    profile = default_profile()
    if not isinstance(raw, dict):
        return profile

    mode = raw.get("mode")
    if mode in MODE_PRESETS:
        profile["mode"] = mode

    try:
        profile["font_size"] = int(_clamp(int(raw.get("font_size", 19)), 16, 72))
    except (TypeError, ValueError):
        pass

    theme = raw.get("theme")
    if theme in THEMES:
        profile["theme"] = theme

    for key in ("show_timestamp", "show_partial", "always_on_top"):
        if key in raw:
            profile[key] = bool(raw[key])

    for key, low, high in (
        ("vad_silence", 0.2, 1.2),
        ("max_segment_seconds", 3.0, 15.0),
    ):
        if key in raw:
            try:
                profile[key] = round(_clamp(float(raw[key]), low, high), 2)
            except (TypeError, ValueError):
                pass

    transcript_dir = raw.get("transcript_dir")
    if isinstance(transcript_dir, str):
        profile["transcript_dir"] = transcript_dir.strip()

    device = raw.get("device")
    if isinstance(device, int) and not isinstance(device, bool) and device >= 0:
        profile["device"] = device

    replacements = raw.get("replacements")
    if isinstance(replacements, list):
        cleaned: list[list[str]] = []
        for item in replacements:
            if (
                isinstance(item, (list, tuple))
                and len(item) == 2
                and isinstance(item[0], str)
                and isinstance(item[1], str)
                and item[0].strip()
            ):
                cleaned.append([item[0].strip()[:40], item[1].strip()[:80]])
        profile["replacements"] = cleaned[:200]

    return profile


def sanitize_settings(raw: Any) -> dict[str, Any]:
    """兼容旧版两字段设置，并保留未知字段不被覆盖丢失。"""
    settings = default_settings()
    if not isinstance(raw, dict):
        return settings

    extra = {
        key: copy.deepcopy(value)
        for key, value in raw.items()
        if key not in ("version", "active_profile", "profiles", "transcript_dir", "device")
    }
    settings.update(extra)
    settings["version"] = SETTINGS_VERSION

    raw_profiles = raw.get("profiles")
    if isinstance(raw_profiles, dict) and raw_profiles:
        for name, value in raw_profiles.items():
            clean_name = clean_profile_name(name)
            if clean_name:
                settings["profiles"][clean_name] = sanitize_profile(value)
        # 旧版字段迁移到第一个档案（通常就是「默认」）
        legacy = {
            key: raw[key]
            for key in ("transcript_dir", "device")
            if key in raw
        }
        if legacy:
            first = next(iter(settings["profiles"]))
            settings["profiles"][first].update(sanitize_profile(legacy))
    else:
        legacy = {
            key: raw[key]
            for key in ("transcript_dir", "device")
            if key in raw
        }
        settings["profiles"][DEFAULT_PROFILE_NAME] = sanitize_profile(legacy)

    active = clean_profile_name(str(raw.get("active_profile", "")))
    if active not in settings["profiles"]:
        active = next(iter(settings["profiles"]))
    settings["active_profile"] = active
    return settings


def apply_mode(profile: dict[str, Any], mode: str) -> dict[str, Any]:
    """一键切换标准 / 长辈模式，只改显示偏好，不动词库与设备/目录。"""
    if mode not in MODE_PRESETS:
        raise ValueError(f"未知模式：{mode}")
    updated = copy.deepcopy(profile)
    updated["mode"] = mode
    updated.update(MODE_PRESETS[mode])
    return sanitize_profile(updated)


def parse_replacements(text: str) -> list[list[str]]:
    """解析「原词=目标词」或「原词→目标词」格式的本地纠正词库。"""
    items: list[list[str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        separator = "=" if "=" in line else ("→" if "→" in line else "")
        if not separator:
            continue
        src, dst = line.split(separator, 1)
        if src.strip() and dst.strip():
            items.append([src.strip()[:40], dst.strip()[:80]])
    return items[:200]


def apply_replacements(text: str, replacements: list[list[str]]) -> str:
    """按档案词库做本地文本纠正（区分大小写，长词优先）。"""
    if not text or not replacements:
        return text
    result = text
    for src, dst in sorted(replacements, key=lambda item: len(item[0]), reverse=True):
        if src:
            result = result.replace(src, dst)
    return result


class ProfileStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        try:
            if self.path.exists():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                return sanitize_settings(data)
        except (OSError, json.JSONDecodeError):
            pass
        return default_settings()

    def save(self, settings: dict[str, Any]) -> None:
        """原子写入，避免断电/退出时把 settings.json 写坏。"""
        clean = sanitize_settings(settings)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(clean, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, self.path)

    @staticmethod
    def active(settings: dict[str, Any]) -> dict[str, Any]:
        name = settings.get("active_profile", DEFAULT_PROFILE_NAME)
        return settings.get("profiles", {}).get(name, default_profile())

    @staticmethod
    def switch(settings: dict[str, Any], name: str) -> bool:
        if name not in settings.get("profiles", {}):
            return False
        settings["active_profile"] = name
        return True

    @staticmethod
    def create(settings: dict[str, Any], name: str, base: dict[str, Any] | None = None) -> str:
        clean_name = clean_profile_name(name)
        if not clean_name:
            clean_name = "新档案"
        profiles = settings.setdefault("profiles", {})
        unique = clean_name
        index = 2
        while unique in profiles:
            unique = f"{clean_name}{index}"
            index += 1
        profiles[unique] = sanitize_profile(base or default_profile())
        settings["active_profile"] = unique
        return unique

    @staticmethod
    def rename(settings: dict[str, Any], old: str, new: str) -> str | None:
        profiles = settings.get("profiles", {})
        if old not in profiles:
            return None
        clean_new = clean_profile_name(new)
        if not clean_new or clean_new == old:
            return None
        unique = clean_new
        index = 2
        while unique in profiles:
            unique = f"{clean_new}{index}"
            index += 1
        profiles[unique] = profiles.pop(old)
        if settings.get("active_profile") == old:
            settings["active_profile"] = unique
        return unique

    @staticmethod
    def delete(settings: dict[str, Any], name: str) -> bool:
        profiles = settings.get("profiles", {})
        if name not in profiles or len(profiles) <= 1:
            return False
        profiles.pop(name)
        if settings.get("active_profile") == name:
            settings["active_profile"] = next(iter(profiles))
        return True

    @staticmethod
    def export_profile(settings: dict[str, Any], name: str, dest: Path) -> Path:
        profiles = settings.get("profiles", {})
        if name not in profiles:
            raise KeyError(name)
        # 设备编号是本机相关的，导出时剔除，导入方需自行选择麦克风。
        profile = sanitize_profile(profiles[name])
        profile["device"] = None
        payload = {
            "format": PROFILE_FORMAT,
            "version": SETTINGS_VERSION,
            "profile_name": name,
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "profile": profile,
        }
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return dest

    @staticmethod
    def import_profile(settings: dict[str, Any], src: Path) -> str:
        data = json.loads(Path(src).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("format") != PROFILE_FORMAT:
            raise ValueError("不是有效的离线字幕配置包")
        profile = sanitize_profile(data.get("profile"))
        # 导入到新电脑后重新选麦克风、使用默认保存目录，避免旧机路径失效
        profile["device"] = None
        profile["transcript_dir"] = ""
        name = clean_profile_name(data.get("profile_name", "")) or "导入的档案"
        return ProfileStore.create(settings, name, profile)
