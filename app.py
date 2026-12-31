"""离线字幕 · Windows 原型

本机离线语音转字幕：麦克风采集 -> Silero VAD 切句 -> SenseVoice 中文识别
-> 实时显示 -> 追加保存为 UTF-8 txt。运行时不联网。

支持个性化档案：标准 / 长辈模式一键切换、字号与主题定制、多档案、
配置包离线导入导出（子女代配），均只存本机。
"""

from __future__ import annotations

import copy
import logging
import os
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import sherpa_onnx
import sounddevice as sd
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from profile import (
    FONT_PRESETS,
    MODE_PRESETS,
    THEME_COLORS,
    THEMES,
    ProfileStore,
    apply_mode,
    apply_replacements,
    default_profile,
    parse_replacements,
    sanitize_profile,
)
from stream_guard import StreamGuard


APP_NAME = "离线字幕"
if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent
else:
    ROOT = Path(__file__).resolve().parent
MODEL_DIR = (
    ROOT
    / "models"
    / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
)
MODEL_PATH = MODEL_DIR / "model.int8.onnx"
TOKENS_PATH = MODEL_DIR / "tokens.txt"
VAD_PATH = ROOT / "models" / "silero_vad.onnx"
DEFAULT_TRANSCRIPT_DIR = ROOT / "transcripts"
SETTINGS_PATH = ROOT / "settings.json"
LOG_DIR = ROOT / "logs"

SAMPLE_RATE = 16000
BLOCKSIZE = 512

FONT_UI = "Microsoft YaHei UI"

END_PUNCT = "。！？!?….,，;；:："


def _polish_text(text: str, add_period: bool = True) -> str:
    text = " ".join(text.strip().split())
    if not text:
        return ""
    if add_period and text[-1] not in END_PUNCT:
        text += "。"
    return text


def _make_recognizer() -> sherpa_onnx.OfflineRecognizer:
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(MODEL_PATH),
        tokens=str(TOKENS_PATH),
        num_threads=min(4, os.cpu_count() or 2),
        use_itn=True,
        language="zh",
    )


def _make_vad(silence: float = 0.35, max_speech: float = 8.0) -> sherpa_onnx.VoiceActivityDetector:
    config = sherpa_onnx.VadModelConfig()
    config.sample_rate = SAMPLE_RATE
    config.num_threads = 1
    config.provider = "cpu"
    config.debug = False
    config.silero_vad.model = str(VAD_PATH)
    config.silero_vad.threshold = 0.5
    config.silero_vad.min_silence_duration = silence
    config.silero_vad.min_speech_duration = 0.25
    config.silero_vad.max_speech_duration = max_speech
    config.silero_vad.window_size = BLOCKSIZE
    if not config.validate():
        raise RuntimeError("VAD 配置无效")
    return sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=30)


class CaptionApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1120x800")
        self.minsize(920, 640)

        LOG_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=LOG_DIR / "app.log",
            level=logging.INFO,
            encoding="utf-8",
            format="%(asctime)s %(levelname)s %(message)s",
        )

        self.store = ProfileStore(SETTINGS_PATH)
        self.settings: dict = self.store.load()
        self.profile: dict = self.store.active(self.settings)
        self.colors: dict = THEME_COLORS[self.profile["theme"]]
        self.font_size: int = self.profile["font_size"]
        self.transcript_dir = self._resolve_transcript_dir()
        self.configure(bg=self.colors["bg"])

        self.recognizer: sherpa_onnx.OfflineRecognizer | None = None
        self.vad: sherpa_onnx.VoiceActivityDetector | None = None
        self.model_ready = False
        self.running = False
        self._closing = False

        self.stream: sd.InputStream | None = None
        self.worker: threading.Thread | None = None
        self.watchdog: threading.Thread | None = None
        self.audio_queue: queue.Queue = queue.Queue()
        self.event_queue: queue.Queue = queue.Queue()

        self.devices: list[tuple[int, str]] = []
        self.input_device: int | None = None
        self.session_file: Path | None = None
        self.session_file_handle = None
        self.segment_count = 0
        self.current_level = 0.0
        self.last_audio_time = 0.0
        self.speech_active = False
        self._partial_active = False
        self._last_partial_time = 0.0
        self._speech_samples = 0
        self._has_placeholder = False
        self._autostart = "--autostart" in sys.argv
        self._stop_after: float | None = None
        if "--stop-after" in sys.argv:
            try:
                self._stop_after = float(
                    sys.argv[sys.argv.index("--stop-after") + 1]
                )
            except (IndexError, ValueError):
                self._stop_after = None

        self._build_ui()
        self._refresh_profile_ui()
        self._apply_profile()
        self._populate_devices()
        self._center_window()
        self.after(80, self._poll_events)
        self._load_model_async()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self._font_roles: dict[tk.Misc, str] = {}
        self._button_roles: dict[tk.Button, str] = {}
        c = self.colors

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Caption.TCombobox",
            fieldbackground=c["card"],
            background=c["card"],
            foreground=c["text"],
            arrowcolor=c["text"],
            bordercolor=c["card"],
            lightcolor=c["card"],
            darkcolor=c["card"],
        )
        style.map(
            "Caption.TCombobox",
            fieldbackground=[("readonly", c["card"])],
            foreground=[("readonly", c["text"])],
            selectbackground=[("readonly", c["card"])],
            selectforeground=[("readonly", c["text"])],
        )
        style.configure(
            "Caption.Vertical.TScrollbar",
            background=c["card"],
            troughcolor=c["bg"],
            bordercolor=c["bg"],
            arrowcolor=c["muted"],
            darkcolor=c["card"],
            lightcolor=c["card"],
        )

        header = tk.Frame(self, bg=c["bg"])
        header.pack(fill="x", padx=26, pady=(18, 10))

        title_box = tk.Frame(header, bg=c["bg"])
        title_box.pack(side="left")
        self._register(
            tk.Label(title_box, text="离线字幕", bg=c["bg"], fg=c["text"]), "title"
        ).pack(anchor="w")
        self._register(
            tk.Label(
                title_box,
                text="本机离线 · 中文语音识别 · 不上传",
                bg=c["bg"],
                fg=c["muted"],
            ),
            "small",
        ).pack(anchor="w", pady=(2, 0))

        self.status_var = tk.StringVar(value="正在加载离线模型…")
        self.status_label = self._register(
            tk.Label(
                header,
                textvariable=self.status_var,
                bg=c["card"],
                fg=c["warning"],
                padx=14,
                pady=7,
            ),
            "small",
        )
        self.status_label.pack(side="right", anchor="e", padx=(8, 0))

        self.mode_button = self._button(
            header, "长辈模式", self._toggle_mode, role="normal"
        )
        self.mode_button.pack(side="right", padx=(8, 0))
        self.settings_button = self._button(
            header, "个性化设置", self._open_settings, role="normal"
        )
        self.settings_button.pack(side="right", padx=(8, 0))

        toolbar = tk.Frame(self, bg=c["bg"])
        toolbar.pack(fill="x", padx=26, pady=(2, 8))

        self.start_button = self._button(
            toolbar, "开始字幕", self._start_session, role="start"
        )
        self.start_button.pack(side="left", padx=(0, 8))
        self.start_button.configure(state="disabled")

        self.stop_button = self._button(
            toolbar, "停止", self._stop_session, role="stop"
        )
        self.stop_button.pack(side="left", padx=(0, 8))
        self.stop_button.configure(state="disabled")

        self.extra_tools = tk.Frame(toolbar, bg=c["bg"])
        self.extra_tools.pack(side="left", fill="x", expand=True)

        self.clear_button = self._button(
            self.extra_tools, "清空", self._clear_display, role="normal"
        )
        self.clear_button.pack(side="left", padx=(8, 0))

        self.open_button = self._button(
            self.extra_tools, "打开保存文件夹", self._open_folder, role="normal"
        )
        self.open_button.pack(side="left", padx=(8, 12))

        self.device_label = self._register(
            tk.Label(self.extra_tools, text="麦克风", bg=c["bg"], fg=c["muted"]),
            "small",
        )
        self.device_label.pack(side="left", padx=(0, 6))

        self.device_var = tk.StringVar()
        self.device_combobox = ttk.Combobox(
            self.extra_tools,
            textvariable=self.device_var,
            state="readonly",
            style="Caption.TCombobox",
            width=32,
        )
        self.device_combobox.pack(side="left")
        self.device_combobox.bind("<<ComboboxSelected>>", self._on_device_selected)

        self.profile_label = self._register(
            tk.Label(self.extra_tools, text="档案", bg=c["bg"], fg=c["muted"]),
            "small",
        )
        self.profile_label.pack(side="left", padx=(12, 6))
        self.profile_var = tk.StringVar()
        self.profile_combobox = ttk.Combobox(
            self.extra_tools,
            textvariable=self.profile_var,
            state="readonly",
            style="Caption.TCombobox",
            width=14,
        )
        self.profile_combobox.pack(side="left")
        self.profile_combobox.bind("<<ComboboxSelected>>", self._on_profile_selected)

        text_frame = tk.Frame(self, bg=c["bg"])
        text_frame.pack(fill="both", expand=True, padx=26, pady=(6, 4))

        self.text = tk.Text(
            text_frame,
            bg=c["text_box"],
            fg=c["text"],
            insertbackground=c["text"],
            wrap="char",
            padx=22,
            pady=18,
            spacing1=4,
            spacing3=9,
            relief="flat",
            bd=0,
            highlightthickness=0,
            state="disabled",
            height=10,
            width=80,
        )
        scrollbar = ttk.Scrollbar(
            text_frame,
            command=self.text.yview,
            orient="vertical",
            style="Caption.Vertical.TScrollbar",
        )
        self.text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        self.partial_var = tk.StringVar(value="")
        self.partial_label = self._register(
            tk.Label(
                self,
                textvariable=self.partial_var,
                bg=c["bg"],
                fg=c["muted"],
                anchor="w",
                justify="left",
                wraplength=1040,
            ),
            "partial",
        )
        self.partial_label.pack(fill="x", padx=26, pady=(0, 2))

        bottom = tk.Frame(self, bg=c["bg"])
        bottom.pack(fill="x", padx=26, pady=(0, 18))

        self.level_canvas = tk.Canvas(
            bottom,
            width=180,
            height=16,
            bg=c["card"],
            highlightthickness=0,
            bd=0,
        )
        self.level_canvas.pack(side="left")
        self.level_bar = self.level_canvas.create_rectangle(
            0, 0, 0, 16, fill=c["accent"], width=0
        )

        self.speech_var = tk.StringVar(value="○ 待机")
        self.speech_label = self._register(
            tk.Label(bottom, textvariable=self.speech_var, bg=c["bg"], fg=c["muted"]),
            "small",
        )
        self.speech_label.pack(side="left", padx=(12, 18))

        self.count_var = tk.StringVar(value="0 段")
        self._register(
            tk.Label(bottom, textvariable=self.count_var, bg=c["bg"], fg=c["muted"]),
            "small",
        ).pack(side="left")

        self.file_var = tk.StringVar(value="未开始")
        self._register(
            tk.Label(
                bottom,
                textvariable=self.file_var,
                bg=c["bg"],
                fg=c["muted"],
                anchor="e",
            ),
            "small",
        ).pack(side="right")

        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=0)
        file_menu.add_command(label="选择保存文件夹…", command=self._choose_folder)
        file_menu.add_command(label="打开保存文件夹", command=self._open_folder)
        file_menu.add_separator()
        file_menu.add_command(label="导出当前档案…", command=self._export_profile)
        file_menu.add_command(label="导入配置包…", command=self._import_profile)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self._on_close)
        menu.add_cascade(label="文件", menu=file_menu)

        profile_menu = tk.Menu(menu, tearoff=0)
        profile_menu.add_command(label="个性化设置…", command=self._open_settings)
        profile_menu.add_command(label="切换标准 / 长辈模式", command=self._toggle_mode)
        menu.add_cascade(label="个性化", menu=profile_menu)

        help_menu = tk.Menu(menu, tearoff=0)
        help_menu.add_command(label="使用说明", command=self._show_help)
        menu.add_cascade(label="帮助", menu=help_menu)
        self.config(menu=menu)

        self._apply_theme()
        self._show_placeholder()

    def _register(self, widget: tk.Misc, role: str) -> tk.Misc:
        self._font_roles[widget] = role
        return widget

    def _button(self, parent, text, command, role: str = "normal"):
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            disabledforeground="#6b7280",
            padx=16,
            pady=8,
            bd=0,
            relief="flat",
            highlightthickness=0,
            cursor="hand2",
        )
        self._button_roles[btn] = role
        self._font_roles[btn] = "ui"
        return btn

    def _font_sizes(self) -> dict[str, int]:
        base = self.font_size
        return {
            "title": max(18, int(base * 0.75)),
            "body": base,
            "partial": max(13, int(base * 0.72)),
            "ui": max(11, int(base * 0.46)),
            "time": max(11, int(base * 0.55)),
            "system": max(13, int(base * 0.72)),
            "small": max(10, int(base * 0.42)),
        }

    def _apply_theme(self) -> None:
        """把当前档案的主题与字号应用到全部控件。"""
        c = self.colors
        sizes = self._font_sizes()
        self.configure(bg=c["bg"])
        self.text.configure(
            bg=c["text_box"],
            fg=c["text"],
            insertbackground=c["text"],
            highlightbackground=c["bg"],
        )
        self.text.tag_configure("time", foreground=c["time"], font=(FONT_UI, sizes["time"]))
        self.text.tag_configure("body", foreground=c["text"], font=(FONT_UI, sizes["body"]))
        self.text.tag_configure(
            "system", foreground=c["system"], font=(FONT_UI, sizes["system"])
        )

        style = ttk.Style(self)
        style.configure(
            "Caption.TCombobox",
            fieldbackground=c["card"],
            background=c["card"],
            foreground=c["text"],
            arrowcolor=c["text"],
            bordercolor=c["card"],
            lightcolor=c["card"],
            darkcolor=c["card"],
        )
        style.map(
            "Caption.TCombobox",
            fieldbackground=[("readonly", c["card"])],
            foreground=[("readonly", c["text"])],
            selectbackground=[("readonly", c["card"])],
            selectforeground=[("readonly", c["text"])],
        )
        style.configure(
            "Caption.Vertical.TScrollbar",
            background=c["card"],
            troughcolor=c["bg"],
            bordercolor=c["bg"],
            arrowcolor=c["muted"],
            darkcolor=c["card"],
            lightcolor=c["card"],
        )
        for widget in self._iter_widgets(self):
            cls = widget.winfo_class()
            role = self._font_roles.get(widget)
            if role:
                weight = "bold" if role in ("title", "ui") else "normal"
                try:
                    widget.configure(font=(FONT_UI, sizes[role], weight))
                except tk.TclError:
                    pass
            if cls == "Frame":
                widget.configure(bg=c["bg"])
            elif cls == "Label":
                widget.configure(bg=c["card"] if widget is self.status_label else c["bg"])
                if widget is not self.status_label:
                    widget.configure(fg=c["muted"])
            elif cls == "TCombobox":
                widget.configure(font=(FONT_UI, sizes["ui"]))
            elif cls == "Button":
                btn_role = self._button_roles.get(widget, "normal")
                if btn_role == "start":
                    bg, fg, active = c["accent"], c["accent_text"], c["accent_dark"]
                elif btn_role == "stop":
                    bg, fg, active = c["button"], c["stop_text"], c["card"]
                else:
                    bg, fg, active = c["button"], c["button_text"], c["card"]
                widget.configure(bg=bg, fg=fg, activebackground=active, activeforeground=fg)
            elif cls == "Canvas":
                widget.configure(bg=c["card"])
                self.level_canvas.itemconfigure(self.level_bar, fill=c["accent"])

    @staticmethod
    def _iter_widgets(parent: tk.Misc):
        for child in parent.winfo_children():
            yield child
            if not isinstance(child, tk.Toplevel):
                yield from CaptionApp._iter_widgets(child)

    def _center_window(self) -> None:
        self.update_idletasks()
        elder = self.profile["mode"] == "elder"
        width, height = (1280, 860) if elder else (1120, 800)
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        width, height = min(width, screen_w), min(height, screen_h)
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _show_placeholder(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert(
            "end",
            "点击「开始字幕」，对着麦克风说话。\n"
            "识别结果会实时显示在这里，并自动保存为 txt。\n\n"
            "小提示：把电脑麦克风靠近说话人；会议时建议外接桌面麦。\n"
            "本程序不联网，模型和识别都在本机。",
            "system",
        )
        self.text.configure(state="disabled")
        self._has_placeholder = True
        self.partial_var.set("")

    def _clear_display(self, show_placeholder: bool = True) -> None:
        if self.running:
            return
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if show_placeholder:
            self._show_placeholder()
        else:
            self.text.configure(state="disabled")
            self._has_placeholder = False
            self.partial_var.set("")

    # -------------------------------------------------------------- devices
    def _populate_devices(self) -> None:
        self.devices = []
        try:
            hostapis = sd.query_hostapis()
            all_devices = []
            for index, device in enumerate(sd.query_devices()):
                if device.get("max_input_channels", 0) <= 0:
                    continue
                name = device.get("name", f"设备 {index}")
                hostapi_name = ""
                try:
                    hostapi_name = hostapis[device.get("hostapi", 0)]["name"]
                except Exception:
                    pass
                label = f"{index}: {name}"
                if hostapi_name:
                    label += f"  ({hostapi_name})"
                all_devices.append((index, label))
            if len(all_devices) > 1:
                filtered = [
                    item
                    for item in all_devices
                    if "Sound Mapper" not in item[1]
                    and "声音映射器" not in item[1]
                ]
                if filtered:
                    all_devices = filtered
            self.devices = all_devices
        except Exception:
            logging.exception("Failed to enumerate audio devices")

        labels = [label for _, label in self.devices]
        self.device_combobox.configure(values=labels)
        if not labels:
            self.device_var.set("未检测到麦克风")
            self.input_device = None
            self.start_button.configure(state="disabled")
            return

        preferred = self.profile.get("device")
        selected = next(
            (label for index, label in self.devices if index == preferred), None
        )
        if selected is None:
            default_input = None
            try:
                default = sd.default.device
                try:
                    default_input = default[0]
                except (TypeError, IndexError):
                    default_input = default
            except Exception:
                pass
            selected = next(
                (label for index, label in self.devices if index == default_input),
                labels[0],
            )
        self.device_var.set(selected)
        self._on_device_selected()

    def _on_device_selected(self, _event=None) -> None:
        label = self.device_var.get()
        self.input_device = next(
            (index for index, item in self.devices if item == label), None
        )
        if self.input_device is not None:
            self.profile["device"] = self.input_device
            self._save_settings()
        self._refresh_start_state()

    def _refresh_start_state(self) -> None:
        if self.running:
            self.start_button.configure(state="disabled")
        elif self.model_ready and self.input_device is not None:
            self.start_button.configure(state="normal")
        else:
            self.start_button.configure(state="disabled")

    # ------------------------------------------------------------- settings
    def _resolve_transcript_dir(self) -> Path:
        saved = self.profile.get("transcript_dir", "")
        path = Path(saved) if saved else DEFAULT_TRANSCRIPT_DIR
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except Exception:
            logging.exception("Failed to use saved transcript dir")
            return DEFAULT_TRANSCRIPT_DIR

    def _save_settings(self) -> None:
        try:
            self.store.save(self.settings)
        except Exception:
            logging.exception("Failed to save settings")

    def _apply_profile(self) -> None:
        """把当前档案的模式、字号、主题、置顶与保存目录应用到界面。"""
        self.profile = self.store.active(self.settings)
        self.colors = THEME_COLORS[self.profile["theme"]]
        self.font_size = self.profile["font_size"]
        self.transcript_dir = self._resolve_transcript_dir()
        self.profile["transcript_dir"] = str(self.transcript_dir)
        self.attributes("-topmost", bool(self.profile["always_on_top"]))

        elder = self.profile["mode"] == "elder"
        if elder:
            self.extra_tools.pack_forget()
            self.mode_button.configure(text="标准模式")
        else:
            self.extra_tools.pack(side="left", fill="x", expand=True)
            self.mode_button.configure(text="长辈模式")
        if self.profile["show_partial"]:
            self.partial_label.pack(fill="x", padx=26, pady=(0, 2))
        else:
            self.partial_label.pack_forget()
            self.partial_var.set("")
        self._apply_theme()
        self.status_label.configure(
            fg=self.colors["accent"] if self.model_ready else self.colors["warning"]
        )
        self._save_settings()

    def _refresh_profile_ui(self) -> None:
        names = list(self.settings["profiles"].keys())
        self.profile_var.configure(values=names)
        self.profile_var.set(self.settings["active_profile"])

    def _on_profile_selected(self, _event=None) -> None:
        name = self.profile_var.get()
        if name == self.settings["active_profile"]:
            return
        if self.running:
            messagebox.showinfo(APP_NAME, "请先停止字幕，再切换档案。")
            self.profile_var.set(self.settings["active_profile"])
            return
        if not self.store.switch(self.settings, name):
            return
        self._save_settings()
        self._apply_profile()
        self._populate_devices()
        self._center_window()
        logging.info("Profile switched to %s", name)

    def _toggle_mode(self) -> None:
        if self.running:
            messagebox.showinfo(APP_NAME, "请先停止字幕，再切换模式。")
            return
        target = "standard" if self.profile["mode"] == "elder" else "elder"
        self.profile = apply_mode(self.profile, target)
        self.settings["profiles"][self.settings["active_profile"]] = self.profile
        self._apply_profile()
        self._center_window()
        logging.info("Mode switched to %s", target)

    # ---------------------------------------------------------------- model
    def _load_model_async(self) -> None:
        threading.Thread(
            target=self._load_model, name="model-loader", daemon=True
        ).start()

    def _load_model(self) -> None:
        try:
            missing = [
                str(path)
                for path in (MODEL_PATH, TOKENS_PATH, VAD_PATH)
                if not path.exists()
            ]
            if missing:
                raise FileNotFoundError("缺少模型文件：\n" + "\n".join(missing))
            started = time.perf_counter()
            recognizer = _make_recognizer()
            logging.info("SenseVoice loaded in %.2fs", time.perf_counter() - started)
            self.recognizer = recognizer
            self.event_queue.put(("model_ready", None))
        except Exception as exc:
            logging.exception("Failed to load model")
            self.event_queue.put(("model_error", str(exc)))

    # --------------------------------------------------------------- session
    def _start_session(self) -> None:
        if self.running or not self.model_ready:
            return
        if self.recognizer is None:
            return
        if self.input_device is None:
            messagebox.showwarning(APP_NAME, "没有检测到可用的麦克风。")
            return

        try:
            self.transcript_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.session_file = self.transcript_dir / f"字幕_{stamp}.txt"
            self.session_file_handle = self.session_file.open(
                "w", encoding="utf-8", newline="\n"
            )
            self.session_file_handle.write(
                f"# 离线字幕 · {datetime.now():%Y-%m-%d %H:%M:%S}\n\n"
            )
            self.session_file_handle.flush()
        except Exception as exc:
            logging.exception("Failed to create transcript file")
            messagebox.showerror(APP_NAME, f"无法创建 txt 文件：\n{exc}")
            self.session_file = None
            self.session_file_handle = None
            return

        self._clear_display(show_placeholder=False)
        self.partial_var.set("")
        self.segment_count = 0
        self.count_var.set("0 段")
        self.current_level = 0.0
        self.last_audio_time = 0.0
        self.speech_active = False
        self.speech_var.set("○ 正在听")
        self.speech_label.configure(fg=self.colors["accent"])
        self._partial_active = False
        self._last_partial_time = 0.0
        self._speech_samples = 0
        self.audio_queue = queue.Queue()

        try:
            self.vad = _make_vad(
                self.profile["vad_silence"],
                max(8.0, self.profile["max_segment_seconds"] + 2.0),
            )
        except Exception as exc:
            logging.exception("Failed to create VAD")
            self._close_session_file(footer="VAD 初始化失败")
            messagebox.showerror(APP_NAME, f"语音检测初始化失败：\n{exc}")
            self.session_file = None
            return

        error = self._open_stream()
        if error is not None:
            logging.error("Failed to open microphone: %s", error)
            self._close_session_file(footer="麦克风打开失败")
            self.stream = None
            self.vad = None
            messagebox.showerror(
                APP_NAME,
                f"无法打开麦克风：\n{error}\n\n"
                "如果微信等程序正在使用麦克风，请先退出它的语音/通话功能，\n"
                "或在「个性化设置」中换一个麦克风。",
            )
            self.session_file = None
            return

        self.running = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.clear_button.configure(state="disabled")
        self.device_combobox.configure(state="disabled")
        self.status_var.set("正在听 · 切换窗口也会继续")
        self.status_label.configure(fg=self.colors["accent"])
        self.file_var.set(f"保存：{self.session_file.name}")

        self.worker = threading.Thread(
            target=self._worker_loop, name="caption-worker", daemon=True
        )
        self.worker.start()
        self.watchdog = threading.Thread(
            target=self._stream_watchdog, name="stream-watchdog", daemon=True
        )
        self.watchdog.start()
        if self._stop_after is not None:
            self.after(max(200, int(self._stop_after * 1000)), self._stop_session)
        logging.info("Session started: %s", self.session_file)

    def _open_stream(self) -> str | None:
        """打开麦克风输入流；成功返回 None，失败返回错误描述。"""
        try:
            if self.stream is not None and getattr(self.stream, "active", False):
                return None
            if self.stream is not None:
                try:
                    self.stream.close()
                except Exception:
                    pass
                self.stream = None
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=BLOCKSIZE,
                callback=self._audio_callback,
                device=self.input_device,
            )
            stream.start()
            self.stream = stream
            self.last_audio_time = time.monotonic()
            return None
        except Exception as exc:
            self.stream = None
            return f"{type(exc).__name__}: {exc}"

    def _stream_watchdog(self) -> None:
        """后台守护：窗口切换/应用占用导致音频流中断时自动重连，不结束字幕会话。"""
        guard = StreamGuard(
            # 流 inactive 或连续 5 秒收不到音频数据（系统假死）都算中断
            is_active=lambda: self.stream is not None
            and bool(getattr(self.stream, "active", False))
            and time.monotonic() - self.last_audio_time < 5.0,
            reopen=self._open_stream,
            max_failures=30,
        )
        while self.running:
            time.sleep(1.0)
            if not self.running:
                break
            state = guard.step()
            if state == "recovered":
                logging.info("Microphone stream recovered")
                self.event_queue.put(("stream_recovered", None))
            elif state == "interrupted":
                logging.warning(
                    "Microphone stream interrupted (attempt %s)", guard.failures
                )
                self.event_queue.put(("stream_interrupted", guard.failures))
            elif state == "failed":
                self.event_queue.put(
                    (
                        "error",
                        "麦克风中断超过 30 秒仍未恢复。\n"
                        "请关闭占用麦克风的程序（如微信语音、会议软件），\n"
                        "或在 Windows 声音设置中关闭麦克风「独占模式」，再重新开始字幕。",
                    )
                )
                self._stop_session()
                return

    def _stop_session(self) -> None:
        if not self.running:
            return
        self.running = False  # 立即置位，防止 watchdog 在停止过程中重开音频流
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="disabled")
        self.status_var.set("正在结束本次字幕…")
        self.status_label.configure(fg=self.colors["warning"])

        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                logging.exception("Failed to close microphone")
            self.stream = None

        try:
            self.audio_queue.put(None)
        except Exception:
            logging.exception("Failed to send stop sentinel")

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        if status:
            logging.debug("audio status: %s", status)
        try:
            mono = np.asarray(indata[:, 0], dtype=np.float32).copy()
            self.current_level = float(np.sqrt(np.mean(mono * mono)))
            self.last_audio_time = time.monotonic()
            self.audio_queue.put(mono)
        except Exception:
            logging.exception("Audio callback failed")

    def _worker_loop(self) -> None:
        try:
            while True:
                chunk = self.audio_queue.get()
                if chunk is None:
                    break
                self.vad.accept_waveform(chunk)
                while not self.vad.empty():
                    segment = self.vad.front
                    self._emit_segment(segment.samples)
                    self.vad.pop()

                speaking = self.vad.is_speech_detected()
                if speaking != self.speech_active:
                    self.speech_active = speaking
                    self.event_queue.put(("speech", speaking))

                if speaking:
                    self._speech_samples += len(chunk)
                else:
                    self._speech_samples = 0
                # Silero VAD 的 max_speech_duration 在连续说话时不一定硬性切分；
                # 按档案设定的间隔主动收一次，避免一句话拖太久才显示。
                max_segment = self.profile["max_segment_seconds"]
                if speaking and self._speech_samples >= int(SAMPLE_RATE * max_segment):
                    self.vad.flush()
                    while not self.vad.empty():
                        segment = self.vad.front
                        self._emit_segment(segment.samples)
                        self.vad.pop()
                    self._speech_samples = 0
                    speaking = self.vad.is_speech_detected()

                now = time.monotonic()
                if speaking:
                    current = self.vad.current_segment
                    if (
                        current is not None
                        and len(current.samples) >= int(SAMPLE_RATE * 0.6)
                        and now - self._last_partial_time >= 0.8
                    ):
                        partial_samples = current.samples.copy()
                        text = self._transcribe(partial_samples)
                        self._last_partial_time = now
                        if text:
                            self._partial_active = True
                            self.event_queue.put(("partial", text))
                        elif self._partial_active:
                            self._partial_active = False
                            self.event_queue.put(("partial", ""))
                elif self._partial_active:
                    self._partial_active = False
                    self.event_queue.put(("partial", ""))

            self.vad.flush()
            while not self.vad.empty():
                segment = self.vad.front
                self._emit_segment(segment.samples)
                self.vad.pop()

            if self._partial_active:
                self._partial_active = False
                self.event_queue.put(("partial", ""))
            self._close_session_file(footer="结束")
            self.event_queue.put(
                (
                    "worker_done",
                    str(self.session_file) if self.session_file else "",
                    self.segment_count,
                )
            )
        except Exception as exc:
            logging.exception("Caption worker failed")
            self.event_queue.put(("error", f"{type(exc).__name__}: {exc}"))
            self._close_session_file(footer=f"错误：{exc}")
            self.event_queue.put(
                (
                    "worker_done",
                    str(self.session_file) if self.session_file else "",
                    self.segment_count,
                )
            )

    def _transcribe(self, samples: np.ndarray) -> str:
        if self.recognizer is None or len(samples) < int(SAMPLE_RATE * 0.2):
            return ""
        audio = np.asarray(samples, dtype=np.float32)
        # 去掉直流偏移；避免异常静音段被当成语音。
        audio = audio - float(np.mean(audio))
        stream = self.recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, audio)
        self.recognizer.decode_stream(stream)
        text = _polish_text(stream.result.text, add_period=False)
        return apply_replacements(text, self.profile["replacements"])

    def _emit_segment(self, samples: np.ndarray) -> None:
        samples = np.asarray(samples, dtype=np.float32)
        text = self._transcribe(samples)
        if not text:
            return
        text = _polish_text(text, add_period=True)
        timestamp = datetime.now().strftime("%H:%M:%S")
        logging.info(
            "segment duration=%.2fs rms=%.4f",
            len(samples) / SAMPLE_RATE,
            float(np.sqrt(np.mean(samples * samples))),
        )
        line = f"[{timestamp}] {text}\n"
        if self.session_file_handle is not None:
            self.session_file_handle.write(line)
            self.session_file_handle.flush()
        self.segment_count += 1
        self.event_queue.put(("segment", timestamp, text))
        self.event_queue.put(("count", self.segment_count))
        if self._partial_active:
            self._partial_active = False
            self.event_queue.put(("partial", ""))

    def _close_session_file(self, footer: str = "结束") -> None:
        handle = self.session_file_handle
        self.session_file_handle = None
        if handle is None:
            return
        try:
            handle.write(f"# {footer} · {datetime.now():%Y-%m-%d %H:%M:%S}\n")
            handle.flush()
            handle.close()
        except Exception:
            logging.exception("Failed to close transcript file")

    # --------------------------------------------------------------- events
    def _poll_events(self) -> None:
        try:
            while True:
                event = self.event_queue.get_nowait()
                try:
                    self._handle_event(event)
                except Exception:
                    logging.exception("Failed to handle UI event")
        except queue.Empty:
            pass
        except tk.TclError:
            return

        try:
            self._update_level()
        except Exception:
            logging.exception("Failed to update level")
        if not self._closing:
            self.after(80, self._poll_events)

    def _handle_event(self, event) -> None:
        kind = event[0]
        if kind == "model_ready":
            self.model_ready = True
            self.status_var.set("离线模型已就绪")
            self.status_label.configure(fg=self.colors["accent"])
            self._refresh_start_state()
            if self._autostart:
                self.after(300, self._start_session)
        elif kind == "model_error":
            self.status_var.set("模型加载失败")
            self.status_label.configure(fg=self.colors["danger"])
            self.start_button.configure(state="disabled")
            messagebox.showerror(
                APP_NAME,
                f"离线模型加载失败：\n{event[1]}\n\n"
                f"请确认模型目录存在：\n{MODEL_DIR}",
            )
        elif kind == "stream_interrupted":
            self.status_var.set("麦克风短暂中断，正在自动恢复…")
            self.status_label.configure(fg=self.colors["warning"])
        elif kind == "stream_recovered":
            self.status_var.set("正在听 · 切换窗口也会继续")
            self.status_label.configure(fg=self.colors["accent"])
        elif kind == "segment":
            timestamp, text = event[1], event[2]
            if self._has_placeholder:
                self.text.configure(state="normal")
                self.text.delete("1.0", "end")
                self._has_placeholder = False
            self.text.configure(state="normal")
            if self.profile["show_timestamp"]:
                self.text.insert("end", f"[{timestamp}] ", "time")
            self.text.insert("end", text + "\n", "body")
            self.text.see("end")
            self.text.configure(state="disabled")
        elif kind == "partial":
            text = event[1]
            self.partial_var.set(f"正在识别：{text}" if text else "")
        elif kind == "speech":
            self.speech_active = bool(event[1])
            if self.speech_active:
                self.speech_var.set("● 正在说话")
                self.speech_label.configure(fg=self.colors["accent"])
            else:
                self.speech_var.set("○ 正在听")
                self.speech_label.configure(fg=self.colors["muted"])
        elif kind == "count":
            self.count_var.set(f"{event[1]} 段")
        elif kind == "worker_done":
            path, count = event[1], event[2]
            self.running = False
            self.worker = None
            self.vad = None
            self.segment_count = count
            self.start_button.configure(
                state="normal" if (self.model_ready and self.input_device is not None) else "disabled"
            )
            self.stop_button.configure(state="disabled")
            self.clear_button.configure(state="normal")
            self.device_combobox.configure(state="readonly")
            self.status_var.set("已停止 · 本次字幕已保存")
            self.status_label.configure(fg=self.colors["accent"])
            self.speech_var.set("○ 待机")
            self.speech_label.configure(fg=self.colors["muted"])
            self.partial_var.set("")
            if path:
                self.file_var.set(f"已保存：{Path(path).name}")
            logging.info("Session stopped: %s segments=%s", path, count)
            if self._closing:
                self.after(50, self.destroy)
        elif kind == "error":
            logging.error("UI error: %s", event[1])
            messagebox.showerror(APP_NAME, f"识别过程出错：\n{event[1]}")

    def _update_level(self) -> None:
        try:
            level = min(1.0, max(0.0, self.current_level * 8.0))
            self.level_canvas.coords(self.level_bar, 0, 0, int(180 * level), 16)
            self.level_canvas.itemconfigure(
                self.level_bar,
                fill=self.colors["accent"] if level > 0.03 else self.colors["card"],
            )
        except tk.TclError:
            pass

    # --------------------------------------------------------------- actions
    def _choose_folder(self) -> None:
        chosen = filedialog.askdirectory(
            title="选择 txt 保存文件夹",
            initialdir=str(self.transcript_dir),
        )
        if chosen:
            self.transcript_dir = Path(chosen)
            self.transcript_dir.mkdir(parents=True, exist_ok=True)
            self.profile["transcript_dir"] = str(self.transcript_dir)
            self._save_settings()
            self.status_var.set("保存文件夹已更新")
            self.status_label.configure(fg=self.colors["accent"])

    def _open_folder(self) -> None:
        try:
            self.transcript_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(self.transcript_dir))
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"无法打开文件夹：\n{exc}")

    # --------------------------------------------------------- personalization
    def _open_settings(self) -> None:
        """个性化设置窗口：编辑当前档案，支持新建/重命名/删除与配置包导入导出。"""
        if self.running:
            messagebox.showinfo(APP_NAME, "请先停止字幕，再修改个性化设置。")
            return

        c = self.colors
        win = tk.Toplevel(self)
        win.title("个性化设置")
        win.transient(self)
        win.grab_set()
        win.configure(bg=c["bg"])
        height = min(760, max(560, self.winfo_screenheight() - 80))
        win.geometry(f"700x{height}")
        win.minsize(640, 520)

        canvas = tk.Canvas(win, bg=c["bg"], highlightthickness=0)
        scroll = ttk.Scrollbar(win, orient="vertical", command=canvas.yview, style="Caption.Vertical.TScrollbar")
        body = tk.Frame(canvas, bg=c["bg"])
        body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=body, anchor="nw")
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def section(title: str) -> tk.Frame:
            frame = tk.Frame(body, bg=c["bg"])
            frame.pack(fill="x", padx=20, pady=(14, 4))
            tk.Label(
                frame,
                text=title,
                bg=c["bg"],
                fg=c["accent"],
                font=(FONT_UI, 13, "bold"),
            ).pack(anchor="w")
            return frame

        def btn(parent, text, command, role="normal"):
            bg, fg = (c["accent"], c["accent_text"]) if role == "start" else (
                c["button"],
                c["button_text"],
            )
            return tk.Button(
                parent,
                text=text,
                command=command,
                bg=bg,
                fg=fg,
                activebackground=c["card"],
                disabledforeground="#6b7280",
                font=(FONT_UI, 11, "bold"),
                padx=14,
                pady=6,
                bd=0,
                relief="flat",
                cursor="hand2",
            )

        # 档案
        f = section("使用档案（一人一档，词库与保存目录各自独立）")
        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(6, 0))
        name_var = tk.StringVar(value=self.settings["active_profile"])
        name_entry = tk.Entry(
            row,
            textvariable=name_var,
            bg=c["card"],
            fg=c["text"],
            insertbackground=c["text"],
            relief="flat",
            font=(FONT_UI, 11),
            width=22,
        )
        name_entry.pack(side="left", padx=(0, 8))
        tk.Label(row, text="当前档案", bg=c["bg"], fg=c["muted"]).pack(side="left", padx=(0, 8))
        btn(row, "新建", lambda: _new_profile(), role="normal").pack(side="left", padx=(0, 6))
        btn(row, "重命名", lambda: _rename_profile(), role="normal").pack(side="left", padx=(0, 6))
        btn(row, "删除", lambda: _delete_profile(), role="normal").pack(side="left")

        # 模式与字号
        f = section("显示模式与字号")
        mode_var = tk.StringVar(value=self.profile["mode"])
        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(6, 0))
        for label, value in (("标准模式（信息完整）", "standard"), ("长辈模式（大字极简）", "elder")):
            tk.Radiobutton(
                row,
                text=label,
                variable=mode_var,
                value=value,
                bg=c["bg"],
                fg=c["text"],
                selectcolor=c["card"],
                activebackground=c["bg"],
                font=(FONT_UI, 11),
                command=lambda: _on_mode_change(),
            ).pack(side="left", padx=(0, 18))

        font_var = tk.IntVar(value=self.profile["font_size"])
        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(8, 0))
        tk.Label(row, text="正文字号", bg=c["bg"], fg=c["muted"]).pack(side="left", padx=(0, 10))
        for size in FONT_PRESETS:
            tk.Radiobutton(
                row,
                text=f"{size} 号",
                variable=font_var,
                value=size,
                bg=c["bg"],
                fg=c["text"],
                selectcolor=c["card"],
                activebackground=c["bg"],
                font=(FONT_UI, 11),
            ).pack(side="left", padx=(0, 12))

        theme_var = tk.StringVar(value=self.profile["theme"])
        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(8, 0))
        tk.Label(row, text="配色主题", bg=c["bg"], fg=c["muted"]).pack(side="left", padx=(0, 10))
        for label, value in (("深色", "dark"), ("高对比黑白", "high_contrast"), ("暖色护眼", "warm")):
            tk.Radiobutton(
                row,
                text=label,
                variable=theme_var,
                value=value,
                bg=c["bg"],
                fg=c["text"],
                selectcolor=c["card"],
                activebackground=c["bg"],
                font=(FONT_UI, 11),
            ).pack(side="left", padx=(0, 12))

        show_time_var = tk.BooleanVar(value=self.profile["show_timestamp"])
        show_partial_var = tk.BooleanVar(value=self.profile["show_partial"])
        topmost_var = tk.BooleanVar(value=self.profile["always_on_top"])
        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(8, 0))
        for text, var in (
            ("界面显示时间戳（txt 始终保留）", show_time_var),
            ("显示实时预览", show_partial_var),
            ("窗口总在最前", topmost_var),
        ):
            tk.Checkbutton(
                row,
                text=text,
                variable=var,
                bg=c["bg"],
                fg=c["text"],
                selectcolor=c["card"],
                activebackground=c["bg"],
                font=(FONT_UI, 11),
            ).pack(side="left", padx=(0, 16))

        # 识别与保存
        f = section("切句与保存（长辈说话慢可适当调大静音收句）")
        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(6, 0))
        tk.Label(row, text="静音收句(秒)", bg=c["bg"], fg=c["muted"]).pack(side="left", padx=(0, 6))
        silence_var = tk.StringVar(value=str(self.profile["vad_silence"]))
        tk.Entry(row, textvariable=silence_var, bg=c["card"], fg=c["text"], width=6, relief="flat").pack(side="left", padx=(0, 16))
        tk.Label(row, text="最长切段(秒)", bg=c["bg"], fg=c["muted"]).pack(side="left", padx=(0, 6))
        max_seg_var = tk.StringVar(value=str(self.profile["max_segment_seconds"]))
        tk.Entry(row, textvariable=max_seg_var, bg=c["card"], fg=c["text"], width=6, relief="flat").pack(side="left")

        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(10, 0))
        tk.Label(row, text="麦克风", bg=c["bg"], fg=c["muted"]).pack(side="left", padx=(0, 8))
        device_var = tk.StringVar(value=self.device_var.get())
        device_box = ttk.Combobox(
            row,
            textvariable=device_var,
            state="readonly",
            style="Caption.TCombobox",
            values=[label for _, label in self.devices] or ["未检测到麦克风"],
            width=38,
        )
        device_box.pack(side="left")

        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(10, 0))
        tk.Label(row, text="保存目录", bg=c["bg"], fg=c["muted"]).pack(side="left", padx=(0, 8))
        dir_var = tk.StringVar(value=str(self.transcript_dir))
        tk.Entry(row, textvariable=dir_var, bg=c["card"], fg=c["text"], relief="flat", width=42).pack(side="left", padx=(0, 6))
        btn(row, "选择…", lambda: _choose_dir(), role="normal").pack(side="left")

        # 纠正词库
        f = section("纠正词库（每行「原词=目标词」，如人名、药名、方言常错词）")
        words = tk.Text(
            f,
            bg=c["text_box"],
            fg=c["text"],
            insertbackground=c["text"],
            relief="flat",
            height=5,
            font=(FONT_UI, 11),
        )
        words.pack(fill="x", pady=(6, 0))
        for src, dst in self.profile["replacements"]:
            words.insert("end", f"{src}={dst}\n")

        # 配置包
        f = section("配置包（子女可先在自己电脑配好，导出文件发给父母导入；全程离线）")
        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(6, 0))
        btn(row, "导出当前档案…", self._export_profile, role="normal").pack(side="left", padx=(0, 8))
        btn(row, "导入配置包…", self._import_profile, role="normal").pack(side="left")

        # 底部按钮
        footer = tk.Frame(body, bg=c["bg"])
        footer.pack(fill="x", padx=20, pady=(18, 24))
        btn(footer, "保存并应用", lambda: _save(), role="start").pack(side="left", padx=(0, 10))
        btn(footer, "取消", win.destroy, role="normal").pack(side="left")

        def _on_mode_change() -> None:
            preset = MODE_PRESETS[mode_var.get()]
            font_var.set(preset["font_size"])
            theme_var.set(preset["theme"])
            show_partial_var.set(preset["show_partial"])

        def _load_form() -> None:
            p = self.profile
            mode_var.set(p["mode"])
            font_var.set(p["font_size"])
            theme_var.set(p["theme"])
            show_time_var.set(p["show_timestamp"])
            show_partial_var.set(p["show_partial"])
            topmost_var.set(p["always_on_top"])
            silence_var.set(str(p["vad_silence"]))
            max_seg_var.set(str(p["max_segment_seconds"]))
            dir_var.set(str(self.transcript_dir))
            device_var.set(self.device_var.get())
            words.delete("1.0", "end")
            for src, dst in p["replacements"]:
                words.insert("end", f"{src}={dst}\n")
            name_var.set(self.settings["active_profile"])

        def _collect() -> dict:
            return sanitize_profile(
                {
                    "mode": mode_var.get(),
                    "font_size": font_var.get(),
                    "theme": theme_var.get(),
                    "show_timestamp": show_time_var.get(),
                    "show_partial": show_partial_var.get(),
                    "always_on_top": topmost_var.get(),
                    "vad_silence": silence_var.get(),
                    "max_segment_seconds": max_seg_var.get(),
                    "transcript_dir": dir_var.get().strip(),
                    "device": next(
                        (idx for idx, label in self.devices if label == device_var.get()),
                        None,
                    ),
                    "replacements": parse_replacements(words.get("1.0", "end")),
                }
            )

        def _new_profile() -> None:
            base = _collect()
            name = ProfileStore.create(self.settings, name_var.get() + " 副本", base)
            self._save_settings()
            self._apply_profile()
            self._populate_devices()
            self._refresh_profile_ui()
            _load_form()
            logging.info("Profile created: %s", name)

        def _rename_profile() -> None:
            new_name = ProfileStore.rename(
                self.settings, self.settings["active_profile"], name_var.get()
            )
            if not new_name:
                messagebox.showwarning(APP_NAME, "请输入不同的档案名。", parent=win)
                return
            self.settings["profiles"][new_name] = _collect()
            self._save_settings()
            self._apply_profile()
            self._refresh_profile_ui()
            _load_form()

        def _delete_profile() -> None:
            if len(self.settings["profiles"]) <= 1:
                messagebox.showwarning(APP_NAME, "至少要保留一个档案。", parent=win)
                return
            current = self.settings["active_profile"]
            if not messagebox.askyesno(APP_NAME, f"确定删除档案「{current}」吗？", parent=win):
                return
            if not ProfileStore.delete(self.settings, current):
                return
            self._save_settings()
            self._apply_profile()
            self._populate_devices()
            self._refresh_profile_ui()
            _load_form()

        def _choose_dir() -> None:
            chosen = filedialog.askdirectory(
                title="选择 txt 保存文件夹",
                initialdir=dir_var.get() or str(self.transcript_dir),
                parent=win,
            )
            if chosen:
                dir_var.set(chosen)

        def _save() -> None:
            self.settings["profiles"][self.settings["active_profile"]] = _collect()
            self._save_settings()
            self._apply_profile()
            self._populate_devices()
            self._center_window()
            self._refresh_profile_ui()
            win.destroy()

    def _export_profile(self) -> None:
        dest = filedialog.asksaveasfilename(
            title="导出当前档案配置包",
            defaultextension=".json",
            initialfile=f"{self.settings['active_profile']}.caption-profile.json",
            filetypes=[("配置包 JSON", "*.json")],
        )
        if not dest:
            return
        try:
            path = ProfileStore.export_profile(
                self.settings, self.settings["active_profile"], Path(dest)
            )
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"导出失败：\n{exc}")
            return
        messagebox.showinfo(
            APP_NAME,
            f"已导出配置包：\n{path}\n\n"
            "此文件包含个人配置与纠正词库，请仅交给可信任的家人，不要随意转发。",
        )

    def _import_profile(self) -> None:
        src = filedialog.askopenfilename(
            title="导入配置包",
            filetypes=[("配置包 JSON", "*.json")],
        )
        if not src:
            return
        try:
            name = ProfileStore.import_profile(self.settings, Path(src))
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"导入失败：\n{exc}")
            return
        self._save_settings()
        self._refresh_profile_ui()
        if self.running:
            messagebox.showinfo(
                APP_NAME, f"已导入档案「{name}」，停止字幕后即可切换使用。"
            )
            return
        self.store.switch(self.settings, name)
        self._save_settings()
        self._apply_profile()
        self._populate_devices()
        self._center_window()
        self._refresh_profile_ui()
        messagebox.showinfo(
            APP_NAME,
            f"已导入并切换到档案「{name}」。\n请确认麦克风选择是否正确。",
        )

    def _show_help(self) -> None:
        messagebox.showinfo(
            "使用说明",
            "1. 点击「开始字幕」，对着麦克风说话。\n"
            "2. 说完一句、停顿约 0.4 秒后，句子会写入字幕区并保存到 txt。\n"
            "3. 连续说话时，下方会显示灰色的「正在识别」，最终结果会进入正文。\n"
            "4. 每次开始会新建一个 txt，保存在当前档案的保存目录。\n\n"
            "后台运行：\n"
            "• 开始字幕后，切到微信、最小化窗口都不会停止，字幕和 txt 会继续。\n"
            "• 若微信等程序短暂占用麦克风，会自动重连；超过 30 秒仍无法恢复才停止并提示。\n\n"
            "个性化：\n"
            "• 点右上角「长辈模式 / 标准模式」一键切换大字极简界面。\n"
            "• 点「个性化设置」可调字号、主题、切句灵敏度、纠正词库，\n"
            "  还能新建多个档案并导出/导入配置包给家人离线代配。\n\n"
            "建议：\n"
            "• 面对面 1~2 米，把麦克风靠近说话人。\n"
            "• 会议多人时，优先用外接桌面麦或领夹麦。\n"
            "• 本程序完全离线，不联网；识别错误请以现场原话为准。",
        )

    def _on_close(self) -> None:
        if self.running:
            if not messagebox.askyesno(
                APP_NAME, "字幕还在进行，确定停止并退出吗？"
            ):
                return
            self._closing = True
            self._stop_session()
            self.after(1500, self.destroy)
        else:
            self.destroy()


def main() -> int:
    if not MODEL_PATH.exists() or not TOKENS_PATH.exists() or not VAD_PATH.exists():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            APP_NAME,
            "缺少离线模型文件。\n\n"
            f"模型目录：\n{MODEL_DIR}\n\n"
            f"VAD：\n{VAD_PATH}",
        )
        root.destroy()
        return 1
    app = CaptionApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
