"""个性化档案与配置包的单元测试（纯标准库，无需模型 / GUI）"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from profile import (  # noqa: E402
    DEFAULT_PROFILE_NAME,
    THEME_COLORS,
    THEMES,
    ProfileStore,
    apply_mode,
    apply_replacements,
    default_settings,
    parse_replacements,
    sanitize_settings,
)


class ProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "settings.json"
        self.store = ProfileStore(self.path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_legacy_settings_migration(self) -> None:
        self.path.write_text(
            json.dumps({"transcript_dir": "D:/old", "device": 3}, ensure_ascii=False),
            encoding="utf-8",
        )
        data = self.store.load()
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["active_profile"], DEFAULT_PROFILE_NAME)
        active = self.store.active(data)
        self.assertEqual(active["transcript_dir"], "D:/old")
        self.assertEqual(active["device"], 3)
        self.assertEqual(active["font_size"], 19)

    def test_save_merges_unknown_fields(self) -> None:
        data = default_settings()
        data["custom_flag"] = "keep-me"
        self.store.save(data)
        self.assertEqual(self.store.load()["custom_flag"], "keep-me")

    def test_mode_switch_keeps_device_dir_and_replacements(self) -> None:
        data = default_settings()
        active = self.store.active(data)
        active.update(
            {
                "device": 7,
                "transcript_dir": "C:/captions",
                "replacements": [["阿司匹林", "阿司匹林肠溶片"]],
            }
        )
        elder = apply_mode(active, "elder")
        self.assertEqual(elder["mode"], "elder")
        self.assertEqual(elder["font_size"], 36)
        self.assertEqual(elder["theme"], "high_contrast")
        self.assertFalse(elder["show_partial"])
        self.assertEqual(elder["device"], 7)
        self.assertEqual(elder["transcript_dir"], "C:/captions")
        self.assertEqual(elder["replacements"], [["阿司匹林", "阿司匹林肠溶片"]])
        standard = apply_mode(elder, "standard")
        self.assertEqual(standard["font_size"], 19)
        self.assertEqual(standard["theme"], "dark")

    def test_profile_crud(self) -> None:
        data = default_settings()
        name = self.store.create(data, "妈妈/医院", {"font_size": 48})
        self.assertEqual(name, "妈妈医院")
        self.assertEqual(data["active_profile"], name)
        second = self.store.create(data, "妈妈医院")
        self.assertEqual(second, "妈妈医院2")
        self.assertEqual(data["profiles"][second]["font_size"], 19)
        self.assertTrue(self.store.switch(data, DEFAULT_PROFILE_NAME))
        self.assertFalse(self.store.switch(data, "不存在"))
        renamed = self.store.rename(data, "妈妈医院2", "爸爸·在家")
        self.assertEqual(renamed, "爸爸·在家")
        self.assertTrue(self.store.delete(data, "妈妈医院"))
        self.assertTrue(self.store.delete(data, renamed))
        self.assertFalse(self.store.delete(data, DEFAULT_PROFILE_NAME))
        self.assertNotIn(renamed, data["profiles"])

    def test_export_import_roundtrip(self) -> None:
        data = default_settings()
        active = apply_mode(self.store.active(data), "elder")
        active.update(
            {
                "device": 2,
                "transcript_dir": "C:/some/path",
                "replacements": [["青霉素", "青霉素过敏"]],
            }
        )
        data["profiles"][DEFAULT_PROFILE_NAME] = active
        dest = Path(self.tmp.name) / "mom.caption-profile.json"
        self.store.export_profile(data, DEFAULT_PROFILE_NAME, dest)
        imported = default_settings()
        name = self.store.import_profile(imported, dest)
        profile = self.store.active(imported)
        self.assertEqual(profile["mode"], "elder")
        self.assertEqual(profile["font_size"], 36)
        self.assertEqual(profile["replacements"], [["青霉素", "青霉素过敏"]])
        self.assertIsNone(profile["device"])
        self.assertEqual(profile["transcript_dir"], "")
        self.assertEqual(name, DEFAULT_PROFILE_NAME + "2")

    def test_import_rejects_invalid_file(self) -> None:
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text('{"hello": "world"}', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.store.import_profile(default_settings(), bad)

    def test_parse_and_apply_replacements(self) -> None:
        rules = parse_replacements(
            "# 注释\n阿莫西林=阿莫西林胶囊\n青霉素→青霉素过敏\n无效行\n"
        )
        self.assertEqual(rules, [["阿莫西林", "阿莫西林胶囊"], ["青霉素", "青霉素过敏"]])
        self.assertEqual(
            apply_replacements("我对青霉素过敏", rules), "我对青霉素过敏过敏"
        )
        self.assertEqual(
            apply_replacements("请开阿莫西林", rules), "请开阿莫西林胶囊"
        )

    def test_theme_colors_complete(self) -> None:
        required = set(THEME_COLORS["dark"])
        for theme in THEMES:
            self.assertEqual(set(THEME_COLORS[theme]), required)

    def test_sanitize_clamps_values(self) -> None:
        clean = sanitize_settings(
            {
                "profiles": {
                    "测试": {
                        "font_size": 999,
                        "vad_silence": -5,
                        "max_segment_seconds": 99,
                        "theme": "unknown",
                        "device": True,
                    }
                }
            }
        )
        p = clean["profiles"]["测试"]
        self.assertEqual(p["font_size"], 72)
        self.assertEqual(p["vad_silence"], 0.2)
        self.assertEqual(p["max_segment_seconds"], 15.0)
        self.assertEqual(p["theme"], "dark")
        self.assertIsNone(p["device"])


if __name__ == "__main__":
    unittest.main()
