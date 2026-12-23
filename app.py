"""离线字幕 · Windows 原型

本机离线语音转字幕：麦克风采集 -> Silero VAD 切句 -> SenseVoice 中文识别
-> 实时显示 -> 追加保存为 UTF-8 txt。运行时不联网。
"""

from __future__ import annotations

import json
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

BG = "#0b1220"
PANEL = "#111827"
CARD = "#1f2937"
TEXT = "#f8fafc"
MUTED = "#94a3b8"
ACCENT = "#22c55e"
ACCENT_DARK = "#15803d"
DANGER = "#ef4444"
WARNING = "#f59e0b"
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


def _make_vad() -> sherpa_onnx.VoiceActivityDetector:
    config = sherpa_onnx.VadModelConfig()
    config.sample_rate = SAMPLE_RATE
    config.num_threads = 1
    config.provider = "cpu"
    config.debug = False
    config.silero_vad.model = str(VAD_PATH)
    config.silero_vad.threshold = 0.5
    config.silero_vad.min_silence_duration = 0.35
    config.silero_vad.min_speech_duration = 0.25
    config.silero_vad.max_speech_duration = 8.0
    config.silero_vad.window_size = BLOCKSIZE
    if not config.validate():
        raise RuntimeError("VAD 配置无效")
    return sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=30)


class CaptionApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        self.configure(bg=BG)
        self.geometry("1120x800")
        self.minsize(920, 640)

        LOG_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=LOG_DIR / "app.log",
            level=logging.INFO,
            encoding="utf-8",
            format="%(asctime)s %(levelname)s %(message)s",
        )

        self.settings: dict = {}
        self.transcript_dir = DEFAULT_TRANSCRIPT_DIR
        self._load_settings()

        self.recognizer: sherpa_onnx.OfflineRecognizer | None = None
        self.vad: sherpa_onnx.VoiceActivityDetector | None = None
        self.model_ready = False
        self.running = False
        self._closing = False

        self.stream: sd.InputStream | None = None
        self.worker: threading.Thread | None = None
        self.audio_queue: queue.Queue = queue.Queue()
        self.event_queue: queue.Queue = queue.Queue()

        self.devices: list[tuple[int, str]] = []
        self.input_device: int | None = None
        self.session_file: Path | None = None
        self.session_file_handle = None
        self.segment_count = 0
        self.current_level = 0.0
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
        self._populate_devices()
        self._center_window()
        self.after(80, self._poll_events)
        self._load_model_async()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        header = tk.Frame(self, bg=BG)
        header.pack(fill="x", padx=26, pady=(22, 10))

        title_box = tk.Frame(header, bg=BG)
        title_box.pack(side="left")
        tk.Label(
            title_box,
            text="离线字幕",
            bg=BG,
            fg=TEXT,
            font=(FONT_UI, 27, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="本机离线 · 中文语音识别 · 不上传",
            bg=BG,
            fg=MUTED,
            font=(FONT_UI, 10),
        ).pack(anchor="w", pady=(2, 0))

        self.status_var = tk.StringVar(value="正在加载离线模型…")
        self.status_label = tk.Label(
            header,
            textvariable=self.status_var,
            bg=CARD,
            fg=WARNING,
            font=(FONT_UI, 10),
            padx=14,
            pady=7,
        )
        self.status_label.pack(side="right", anchor="e")

        toolbar = tk.Frame(self, bg=BG)
        toolbar.pack(fill="x", padx=26, pady=(2, 8))

        self.start_button = self._button(
            toolbar, "开始字幕", self._start_session, bg=ACCENT, fg="#052e16"
        )
        self.start_button.pack(side="left", padx=(0, 8))
        self.start_button.configure(state="disabled")

        self.stop_button = self._button(
            toolbar, "停止", self._stop_session, bg="#374151", fg="#fca5a5"
        )
        self.stop_button.pack(side="left", padx=(0, 8))
        self.stop_button.configure(state="disabled")

        self.clear_button = self._button(
            toolbar, "清空", self._clear_display, bg="#1f2937", fg="#e5e7eb"
        )
        self.clear_button.pack(side="left", padx=(0, 8))

        self.open_button = self._button(
            toolbar,
            "打开保存文件夹",
            self._open_folder,
            bg="#1f2937",
            fg="#e5e7eb",
        )
        self.open_button.pack(side="left", padx=(0, 16))

        tk.Label(
            toolbar, text="麦克风", bg=BG, fg=MUTED, font=(FONT_UI, 10)
        ).pack(side="left", padx=(0, 6))

        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(
            "Dark.TCombobox",
            fieldbackground=CARD,
            background=CARD,
            foreground=TEXT,
            arrowcolor=TEXT,
            bordercolor=CARD,
            lightcolor=CARD,
            darkcolor=CARD,
        )
        style.map(
            "Dark.TCombobox",
            fieldbackground=[("readonly", CARD)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", CARD)],
            selectforeground=[("readonly", TEXT)],
        )
        self.device_var = tk.StringVar()
        self.device_combobox = ttk.Combobox(
            toolbar,
            textvariable=self.device_var,
            state="readonly",
            style="Dark.TCombobox",
            width=42,
            font=(FONT_UI, 10),
        )
        self.device_combobox.pack(side="left")
        self.device_combobox.bind("<<ComboboxSelected>>", self._on_device_selected)

        text_frame = tk.Frame(self, bg=BG)
        text_frame.pack(fill="both", expand=True, padx=26, pady=(6, 4))

        self.text = tk.Text(
            text_frame,
            bg="#070d18",
            fg=TEXT,
            insertbackground=TEXT,
            wrap="char",
            font=(FONT_UI, 19),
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
        self.text.tag_configure("time", foreground="#64748b", font=(FONT_UI, 12))
        self.text.tag_configure("body", foreground=TEXT, font=(FONT_UI, 19))
        self.text.tag_configure("system", foreground="#cbd5e1", font=(FONT_UI, 14))

        style.configure(
            "Dark.Vertical.TScrollbar",
            background="#374151",
            troughcolor=BG,
            bordercolor=BG,
            arrowcolor=MUTED,
            darkcolor="#374151",
            lightcolor="#374151",
        )
        scrollbar = ttk.Scrollbar(
            text_frame,
            command=self.text.yview,
            orient="vertical",
            style="Dark.Vertical.TScrollbar",
        )
        self.text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        self.partial_var = tk.StringVar(value="")
        self.partial_label = tk.Label(
            self,
            textvariable=self.partial_var,
            bg=BG,
            fg=MUTED,
            font=(FONT_UI, 15),
            anchor="w",
            justify="left",
            wraplength=1040,
        )
        self.partial_label.pack(fill="x", padx=26, pady=(0, 2))

        bottom = tk.Frame(self, bg=BG)
        bottom.pack(fill="x", padx=26, pady=(0, 18))

        self.level_canvas = tk.Canvas(
            bottom,
            width=180,
            height=16,
            bg=CARD,
            highlightthickness=0,
            bd=0,
        )
        self.level_canvas.pack(side="left")
        self.level_bar = self.level_canvas.create_rectangle(
            0, 0, 0, 16, fill=ACCENT, width=0
        )

        self.speech_var = tk.StringVar(value="○ 待机")
        self.speech_label = tk.Label(
            bottom,
            textvariable=self.speech_var,
            bg=BG,
            fg=MUTED,
            font=(FONT_UI, 10),
        )
        self.speech_label.pack(side="left", padx=(12, 18))

        self.count_var = tk.StringVar(value="0 段")
        tk.Label(
            bottom,
            textvariable=self.count_var,
            bg=BG,
            fg=MUTED,
            font=(FONT_UI, 10),
        ).pack(side="left")

        self.file_var = tk.StringVar(value="未开始")
        tk.Label(
            bottom,
            textvariable=self.file_var,
            bg=BG,
            fg=MUTED,
            font=(FONT_UI, 10),
            anchor="e",
        ).pack(side="right")

        menu = tk.Menu(self)
        file_menu = tk.Menu(menu, tearoff=0)
        file_menu.add_command(label="选择保存文件夹…", command=self._choose_folder)
        file_menu.add_command(label="打开保存文件夹", command=self._open_folder)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self._on_close)
        menu.add_cascade(label="文件", menu=file_menu)
        help_menu = tk.Menu(menu, tearoff=0)
        help_menu.add_command(label="使用说明", command=self._show_help)
        menu.add_cascade(label="帮助", menu=help_menu)
        self.config(menu=menu)

        self._show_placeholder()

    def _button(self, parent, text, command, bg, fg):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=ACCENT_DARK if bg == ACCENT else "#334155",
            activeforeground=fg,
            disabledforeground="#6b7280",
            font=(FONT_UI, 11, "bold"),
            padx=16,
            pady=8,
            bd=0,
            relief="flat",
            highlightthickness=0,
            cursor="hand2",
        )

    def _center_window(self) -> None:
        self.update_idletasks()
        width, height = 1120, 800
        x = max(0, (self.winfo_screenwidth() - width) // 2)
        y = max(0, (self.winfo_screenheight() - height) // 2)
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

        preferred = self.settings.get("device")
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
            self.settings["device"] = self.input_device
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
    def _load_settings(self) -> None:
        try:
            if SETTINGS_PATH.exists():
                data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self.settings = data
        except Exception:
            logging.exception("Failed to load settings")
            self.settings = {}

        saved_dir = self.settings.get("transcript_dir")
        if saved_dir:
            path = Path(saved_dir)
            try:
                path.mkdir(parents=True, exist_ok=True)
                self.transcript_dir = path
            except Exception:
                logging.exception("Failed to use saved transcript dir")

    def _save_settings(self) -> None:
        try:
            data = {
                "transcript_dir": str(self.transcript_dir),
                "device": self.input_device,
            }
            SETTINGS_PATH.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            logging.exception("Failed to save settings")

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
        self.speech_active = False
        self.speech_var.set("○ 正在听")
        self.speech_label.configure(fg=ACCENT)
        self._partial_active = False
        self._last_partial_time = 0.0
        self._speech_samples = 0
        self.audio_queue = queue.Queue()

        try:
            self.vad = _make_vad()
        except Exception as exc:
            logging.exception("Failed to create VAD")
            self._close_session_file(footer="VAD 初始化失败")
            messagebox.showerror(APP_NAME, f"语音检测初始化失败：\n{exc}")
            self.session_file = None
            return

        try:
            self.stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=BLOCKSIZE,
                callback=self._audio_callback,
                device=self.input_device,
            )
            self.stream.start()
        except Exception as exc:
            logging.exception("Failed to open microphone")
            self._close_session_file(footer="麦克风打开失败")
            self.stream = None
            self.vad = None
            messagebox.showerror(
                APP_NAME,
                f"无法打开麦克风：\n{exc}\n\n请尝试在「麦克风」下拉框换一个设备。",
            )
            self.session_file = None
            return

        self.running = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.clear_button.configure(state="disabled")
        self.device_combobox.configure(state="disabled")
        self.status_var.set("正在听 · 本机离线")
        self.status_label.configure(fg=ACCENT)
        self.file_var.set(f"保存：{self.session_file.name}")

        self.worker = threading.Thread(
            target=self._worker_loop, name="caption-worker", daemon=True
        )
        self.worker.start()
        if self._stop_after is not None:
            self.after(max(200, int(self._stop_after * 1000)), self._stop_session)
        logging.info("Session started: %s", self.session_file)

    def _stop_session(self) -> None:
        if not self.running:
            return
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="disabled")
        self.status_var.set("正在结束本次字幕…")
        self.status_label.configure(fg=WARNING)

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
        mono = np.asarray(indata[:, 0], dtype=np.float32).copy()
        self.current_level = float(np.sqrt(np.mean(mono * mono)))
        self.audio_queue.put(mono)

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
                # 这里每 6 秒主动收一次，避免一句话拖到十几秒才显示。
                if speaking and self._speech_samples >= int(SAMPLE_RATE * 6.0):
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
        return _polish_text(stream.result.text, add_period=False)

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
                self._handle_event(event)
        except queue.Empty:
            pass
        except tk.TclError:
            return

        self._update_level()
        if not self._closing:
            self.after(80, self._poll_events)

    def _handle_event(self, event) -> None:
        kind = event[0]
        if kind == "model_ready":
            self.model_ready = True
            self.status_var.set("离线模型已就绪")
            self.status_label.configure(fg=ACCENT)
            self._refresh_start_state()
            if self._autostart:
                self.after(300, self._start_session)
        elif kind == "model_error":
            self.status_var.set("模型加载失败")
            self.status_label.configure(fg=DANGER)
            self.start_button.configure(state="disabled")
            messagebox.showerror(
                APP_NAME,
                f"离线模型加载失败：\n{event[1]}\n\n"
                f"请确认模型目录存在：\n{MODEL_DIR}",
            )
        elif kind == "segment":
            timestamp, text = event[1], event[2]
            if self._has_placeholder:
                self.text.configure(state="normal")
                self.text.delete("1.0", "end")
                self._has_placeholder = False
            self.text.configure(state="normal")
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
                self.speech_label.configure(fg=ACCENT)
            else:
                self.speech_var.set("○ 正在听")
                self.speech_label.configure(fg=MUTED)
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
            self.status_label.configure(fg=ACCENT)
            self.speech_var.set("○ 待机")
            self.speech_label.configure(fg=MUTED)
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
                self.level_bar, fill=ACCENT if level > 0.03 else CARD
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
            self._save_settings()
            self.status_var.set("保存文件夹已更新")
            self.status_label.configure(fg=ACCENT)

    def _open_folder(self) -> None:
        try:
            self.transcript_dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(self.transcript_dir))
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"无法打开文件夹：\n{exc}")

    def _show_help(self) -> None:
        messagebox.showinfo(
            "使用说明",
            "1. 点击「开始字幕」，对着麦克风说话。\n"
            "2. 说完一句、停顿约 0.4 秒后，句子会写入字幕区并保存到 txt。\n"
            "3. 连续说话时，下方会显示灰色的「正在识别」，最终结果会进入正文。\n"
            "4. 每次开始会新建一个 txt，保存在 transcripts 文件夹。\n\n"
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
