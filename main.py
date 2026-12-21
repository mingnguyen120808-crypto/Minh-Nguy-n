"""
Vietsub Studio - Ứng dụng Desktop đầy đủ tính năng (PySide6 + FFmpeg + RapidOCR + Faster-Whisper + Gemini/OpenAI + Edge-TTS)
Chạy: run_app.bat  hoặc  .venv\Scripts\python.exe main.py
"""

from __future__ import annotations

import importlib
import shutil
import sys
from pathlib import Path
from typing import Optional

import psutil
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

# Import core.config first so WinGet / FFmpeg / Git / VS Code PATH is loaded immediately
from core.config import (
    PROVIDER_DEFAULTS,
    ensure_windows_path,
    get_api_key,
    load_settings,
    safe_filename,
    save_settings,
    which_ffmpeg,
    which_ffprobe,
)
from core.media import (
    concat_videos,
    download_video,
    format_duration,
    probe_video,
    read_frame_at,
    split_video_segment,
)
from core.ocr_whisper import (
    detect_subtitle_region,
    merge_whisper_and_ocr,
    ocr_video_to_srt,
    whisper_video_to_srt,
)
from core.pipeline import AutoPipelineWorker, FuncWorker
from core.render import render_video, supports_qsv
from core.translate import (
    SrtItem,
    format_srt,
    parse_srt_text,
    read_srt,
    test_api_connection,
    translate_srt_items,
    write_srt,
)
from core.tts import VI_VOICES, build_voice_track, synthesize_line
from widgets.pipeline_dialog import PipelineProgressDialog
from widgets.region_canvas import RegionCanvas

ensure_windows_path()

APP_STYLE = """
QMainWindow, QWidget#root {
    background-color: #100c19;
    color: #efeaf8;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    color: #efeaf8;
    border: none;
    background: transparent;
}
QWidget#sidebar {
    background-color: #141020;
    border-right: 1px solid #2b2340;
}
QLabel#brandTitle {
    color: #f4d378;
    font-size: 18px;
    font-weight: 700;
}
QLabel#sectionLabel {
    color: #8f84ab;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.8px;
    padding: 10px 8px 4px 8px;
}
QPushButton#navBtn {
    background: transparent;
    color: #cbc3dd;
    text-align: left;
    padding: 10px 12px;
    border-radius: 10px;
    border: 1px solid transparent;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#navBtn:hover {
    background-color: #1f1930;
    color: #ffffff;
}
QPushButton#navBtn:checked {
    background-color: #2b2144;
    border: 1px solid #9f83e6;
    color: #ffffff;
    font-weight: 600;
}
QFrame#card, QFrame#headerCard, QFrame#logBar {
    background-color: #181326;
    border: 1px solid #2f2647;
    border-radius: 12px;
}
QFrame#headerCard {
    border: 1px solid #5a468a;
    background-color: #1c162c;
}
QLabel#pageKicker {
    color: #b7a2f0;
    font-size: 11px;
    font-weight: 700;
}
QLabel#pageTitle {
    color: #ffffff;
    font-size: 22px;
    font-weight: 700;
}
QLabel#muted {
    color: #a99ec4;
    font-size: 12px;
}
QLabel#cardTitle {
    color: #ffffff;
    font-size: 15px;
    font-weight: 700;
}
QLabel#badge {
    background-color: #231c36;
    border: 1px solid #3c315a;
    border-radius: 8px;
    padding: 5px 10px;
    color: #e6dff5;
    font-size: 12px;
}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QTextEdit, QListWidget {
    background-color: #110d1b;
    border: 1px solid #352b50;
    border-radius: 8px;
    padding: 6px 10px;
    color: #efeaf8;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QTextEdit:focus {
    border: 1px solid #9f83e6;
}
QComboBox QAbstractItemView {
    background-color: #181326;
    color: #efeaf8;
    selection-background-color: #3c2f5e;
}
QPushButton#primaryBtn {
    background-color: #b59cf7;
    color: #140f22;
    border: none;
    border-radius: 8px;
    padding: 8px 16px;
    font-weight: 700;
}
QPushButton#primaryBtn:hover {
    background-color: #c7b4fa;
}
QPushButton#primaryBtn:disabled {
    background-color: #463a66;
    color: #9e93b8;
}
QPushButton#secondaryBtn {
    background-color: #251e38;
    color: #efeaf8;
    border: 1px solid #3f335d;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}
QPushButton#secondaryBtn:hover {
    background-color: #31274a;
    border-color: #6a559f;
}
QTabWidget::pane {
    border: 1px solid #2f2647;
    border-radius: 10px;
    background: #151022;
    top: -1px;
}
QTabBar::tab {
    background: #1d172e;
    color: #bfb5d6;
    padding: 8px 16px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 4px;
    border: 1px solid #2f2647;
}
QTabBar::tab:selected {
    background: #2f244c;
    color: #ffffff;
    border-color: #9f83e6;
    font-weight: 600;
}
QTableWidget {
    background-color: #120e1d;
    border: 1px solid #2e2545;
    border-radius: 8px;
    gridline-color: #241c38;
    color: #efeaf8;
}
QHeaderView::section {
    background-color: #221b35;
    color: #cfc6e4;
    padding: 7px;
    border: none;
    border-bottom: 1px solid #352b50;
    font-weight: 600;
}
QCheckBox {
    spacing: 8px;
    color: #efeaf8;
}
QDialog {
    background-color: #120e1c;
    color: #efeaf8;
}
"""


def make_card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(8)
    if title:
        lbl = QLabel(title)
        lbl.setObjectName("cardTitle")
        layout.addWidget(lbl)
    return card, layout


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Vietsub Studio · Phụ đề, lồng tiếng và video")
        self.resize(1280, 790)
        self.setMinimumSize(1040, 680)

        self.settings = load_settings()
        self.current_video: Optional[str] = None
        self.current_video_duration: float = 0.0
        self.current_src_srt_items: list[SrtItem] = []
        self.current_vi_srt_items: list[SrtItem] = []
        self.current_voice_track: Optional[str] = None
        self.queue_sources: list[str] = []
        self._queue_idx = -1
        self._active_worker: Optional[FuncWorker] = None
        self._auto_worker: Optional[AutoPipelineWorker] = None
        self._progress_dialog: Optional[PipelineProgressDialog] = None

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        main_layout.addWidget(self._build_sidebar())

        content_wrap = QWidget()
        content_layout = QVBoxLayout(content_wrap)
        content_layout.setContentsMargins(16, 12, 16, 10)
        content_layout.setSpacing(10)
        content_layout.addWidget(self._build_header())

        self.pages = QStackedWidget()
        self.page_meta = [
            ("TỰ ĐỘNG / Dự án mới", "Tự động toàn bộ", "Thêm video hoặc link Douyin/Bilibili/YouTube để chạy trọn bộ 7 bước."),
            ("DỰ ÁN / Bước 01", "Video nguồn", "Chọn video trên máy, tải từ URL, nối nhiều clip hoặc cắt đoạn."),
            ("DỰ ÁN / Bước 02", "Phụ đề & dịch", "Trích chữ cứng (RapidOCR), nghe lời thoại (Whisper) và dịch SRT bằng AI."),
            ("DỰ ÁN / Bước 03", "Giọng đọc", "Tạo giọng tiếng Việt (Edge-TTS), cắt khoảng lặng & đồng bộ SRT."),
            ("DỰ ÁN / Bước 04", "Xuất video", "Kéo-thả khoanh vùng che phụ đề gốc, che logo, burn-in sub Việt & render MP4."),
            ("HỆ THỐNG / Cài đặt", "Kiểm tra môi trường", "Kiểm tra FFmpeg, Git, VS Code, Intel QSV và các thư viện AI."),
            ("QUẢN LÝ / API", "Cấu hình dịch thuật", "Cấu hình Google Gemini, OpenAI, OpenRouter hoặc Grok."),
        ]
        self.pages.addWidget(self._build_auto_page())
        self.pages.addWidget(self._build_source_page())
        self.pages.addWidget(self._build_subtitle_page())
        self.pages.addWidget(self._build_voice_page())
        self.pages.addWidget(self._build_export_page())
        self.pages.addWidget(self._build_env_page())
        self.pages.addWidget(self._build_api_page())
        content_layout.addWidget(self.pages, 1)
        content_layout.addWidget(self._build_log_bar())
        main_layout.addWidget(content_wrap, 1)

        self.sys_timer = QTimer(self)
        self.sys_timer.timeout.connect(self._update_sys_stats)
        self.sys_timer.start(1500)
        self._update_sys_stats()

        self.nav_group.button(0).setChecked(True)
        self._switch_page(0)
        self._update_summary_card()
        self.log("INFO: Vietsub Studio đã sẵn sàng đầy đủ chức năng.")

    # ==================== CHROME ====================
    def _build_sidebar(self) -> QWidget:
        sb = QWidget()
        sb.setObjectName("sidebar")
        sb.setFixedWidth(220)
        layout = QVBoxLayout(sb)
        layout.setContentsMargins(12, 14, 12, 14)
        layout.setSpacing(4)

        brand = QLabel("🎬  Vietsub Studio")
        brand.setObjectName("brandTitle")
        brand.setContentsMargins(6, 0, 0, 8)
        layout.addWidget(brand)

        sections = [
            ("XỬ LÝ HÀNG LOẠT", [(0, "⚡  Tự động toàn bộ")]),
            (
                "LÀM TỪNG BƯỚC",
                [
                    (1, "01  Video nguồn"),
                    (2, "02  Phụ đề & dịch"),
                    (3, "03  Giọng đọc"),
                    (4, "04  Xuất video"),
                ],
            ),
            (
                "CÀI ĐẶT",
                [
                    (5, "🛠  Kiểm tra môi trường"),
                    (6, "🔑  Cấu hình dịch thuật"),
                ],
            ),
        ]
        for sec_title, items in sections:
            lbl = QLabel(sec_title)
            lbl.setObjectName("sectionLabel")
            layout.addWidget(lbl)
            for idx, text in items:
                btn = QPushButton(text)
                btn.setObjectName("navBtn")
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                self.nav_group.addButton(btn, idx)
                btn.clicked.connect(lambda _=False, i=idx: self._switch_page(i))
                layout.addWidget(btn)

        layout.addStretch(1)
        self.lbl_active_video_sb = QLabel("Chưa chọn video")
        self.lbl_active_video_sb.setObjectName("muted")
        self.lbl_active_video_sb.setWordWrap(True)
        self.lbl_active_video_sb.setContentsMargins(8, 0, 8, 0)
        layout.addWidget(self.lbl_active_video_sb)
        return sb

    def _build_header(self) -> QFrame:
        card = QFrame()
        card.setObjectName("headerCard")
        row = QHBoxLayout(card)
        row.setContentsMargins(18, 10, 18, 10)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.lbl_kicker = QLabel()
        self.lbl_kicker.setObjectName("pageKicker")
        self.lbl_title = QLabel()
        self.lbl_title.setObjectName("pageTitle")
        self.lbl_sub = QLabel()
        self.lbl_sub.setObjectName("muted")
        col.addWidget(self.lbl_kicker)
        col.addWidget(self.lbl_title)
        col.addWidget(self.lbl_sub)
        row.addLayout(col, 1)

        self.lbl_sys = QLabel("CPU --%   RAM --%")
        self.lbl_sys.setObjectName("badge")
        row.addWidget(self.lbl_sys)

        ffmpeg_ok = which_ffmpeg() is not None
        self.lbl_ffmpeg = QLabel("FFmpeg: OK" if ffmpeg_ok else "FFmpeg: Chưa có")
        self.lbl_ffmpeg.setObjectName("badge")
        self.lbl_ffmpeg.setStyleSheet(
            "color: #6ee7b7; border-color: #2f7a5c;" if ffmpeg_ok else "color: #fca5a5; border-color: #7f3232;"
        )
        row.addWidget(self.lbl_ffmpeg)
        return card

    def _build_log_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("logBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(14, 7, 14, 7)
        self.lbl_log = QLabel("INFO: Khởi động...")
        self.lbl_log.setObjectName("muted")
        row.addWidget(self.lbl_log, 1)
        return bar

    def _switch_page(self, idx: int) -> None:
        self.pages.setCurrentIndex(idx)
        kicker, title, sub = self.page_meta[idx]
        self.lbl_kicker.setText(kicker)
        self.lbl_title.setText(title)
        self.lbl_sub.setText(sub)
        if idx == 5:
            self._refresh_env_table()
        elif idx == 0:
            self._update_summary_card()

    def _update_sys_stats(self) -> None:
        cpu = int(psutil.cpu_percent(interval=None))
        ram = int(psutil.virtual_memory().percent)
        self.lbl_sys.setText(f"CPU {cpu}%   RAM {ram}%")

    def log(self, msg: str) -> None:
        self.lbl_log.setText(msg[:180])

    def _set_active_video(self, path: str) -> None:
        if not path or not Path(path).exists():
            return
        try:
            info = probe_video(path)
        except Exception as exc:
            QMessageBox.warning(self, "Lỗi đọc video", str(exc))
            return
        self.current_video = str(Path(path).resolve())
        self.current_video_duration = info.duration
        name = Path(path).name
        self.lbl_active_video_sb.setText(f"Video đang chọn:\n{name}")
        self.lbl_src_info.setText(
            f"<b>{name}</b> · {info.width}×{info.height} · {info.fps} FPS · {format_duration(info.duration)}"
        )
        self.inp_ocr_video.setText(self.current_video)
        self.inp_whisper_video.setText(self.current_video)
        self.sp_split_end.setMaximum(max(1.0, info.duration))
        self.sp_split_end.setValue(min(15.0, info.duration))
        self.sl_frame.setMaximum(max(0, int(info.duration * 10)))
        self._load_preview_frame(min(1.0, info.duration * 0.1))
        self.log(f"INFO: Đã chọn video nguồn: {name} ({info.width}×{info.height}, {info.duration:.1f}s)")

    def _run_bg(self, fn, on_done=None, on_fail=None, on_progress=None) -> None:
        if self._active_worker is not None and self._active_worker.isRunning():
            QMessageBox.information(self, "Đang bận", "Đang có một tác vụ khác chạy nền, vui lòng chờ hoàn tất.")
            return
        w = FuncWorker(fn, self)
        self._active_worker = w
        w.log.connect(self.log)
        if on_progress:
            w.progress.connect(on_progress)
        if on_done:
            w.done.connect(on_done)

        def _err(msg: str) -> None:
            if on_fail:
                on_fail(msg)
            else:
                QMessageBox.warning(self, "Lỗi tác vụ", msg)

        w.failed.connect(_err)
        w.start()

    # ==================== PAGE 0: AUTO ====================
    def _build_auto_page(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        in_card, in_l = make_card("Video đầu vào")
        btn_row = QHBoxLayout()
        btn_add_file = QPushButton("Thêm video trên máy")
        btn_add_file.setObjectName("secondaryBtn")
        btn_add_file.clicked.connect(self._add_local_video)
        btn_clear_q = QPushButton("Xóa hàng đợi")
        btn_clear_q.setObjectName("secondaryBtn")
        btn_clear_q.clicked.connect(self._clear_queue)
        btn_row.addWidget(btn_add_file)
        btn_row.addWidget(btn_clear_q)
        btn_row.addStretch(1)
        in_l.addLayout(btn_row)

        link_row = QHBoxLayout()
        self.input_link = QLineEdit()
        self.input_link.setPlaceholderText("Dán link video Douyin, Bilibili hoặc YouTube...")
        btn_add_link = QPushButton("Thêm")
        btn_add_link.setObjectName("secondaryBtn")
        btn_add_link.clicked.connect(self._add_link_video)
        link_row.addWidget(self.input_link, 1)
        link_row.addWidget(btn_add_link)
        in_l.addLayout(link_row)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Lưu MP4 tại:"))
        self.input_outdir = QLineEdit(str(self.settings.get("output_dir", "")))
        btn_browse = QPushButton("Chọn thư mục")
        btn_browse.setObjectName("secondaryBtn")
        btn_browse.clicked.connect(self._pick_output_dir)
        btn_open = QPushButton("Mở")
        btn_open.setObjectName("secondaryBtn")
        btn_open.clicked.connect(self._open_output_dir)
        out_row.addWidget(self.input_outdir, 1)
        out_row.addWidget(btn_browse)
        out_row.addWidget(btn_open)
        in_l.addLayout(out_row)

        run_row = QHBoxLayout()
        self.cb_auto_mode = QComboBox()
        self.cb_auto_mode.addItem("OCR · đọc phụ đề có sẵn", "ocr")
        self.cb_auto_mode.addItem("Whisper · nghe lời thoại (CPU)", "whisper")
        self.cb_auto_mode.addItem("Whisper + OCR kết hợp", "whisper_ocr")
        run_row.addWidget(QLabel("Chế độ:"))
        run_row.addWidget(self.cb_auto_mode, 1)
        self.btn_start_auto = QPushButton("⚡  Bắt đầu xử lý tự động")
        self.btn_start_auto.setObjectName("primaryBtn")
        self.btn_start_auto.clicked.connect(self._start_auto_queue)
        run_row.addWidget(self.btn_start_auto)
        self.btn_show_prog = QPushButton("Theo dõi tiến độ")
        self.btn_show_prog.setObjectName("secondaryBtn")
        self.btn_show_prog.clicked.connect(self._show_progress_dialog)
        run_row.addWidget(self.btn_show_prog)
        in_l.addLayout(run_row)
        top_row.addWidget(in_card, 3)

        cfg_card, cfg_l = make_card("Thiết lập hiện tại")
        self.lbl_sum_sub = QLabel()
        self.lbl_sum_api = QLabel()
        self.lbl_sum_tts = QLabel()
        self.lbl_sum_enc = QLabel()
        for lb in (self.lbl_sum_sub, self.lbl_sum_api, self.lbl_sum_tts, self.lbl_sum_enc):
            lb.setWordWrap(True)
            cfg_l.addWidget(lb)
        cfg_l.addStretch(1)
        top_row.addWidget(cfg_card, 1)
        layout.addLayout(top_row)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)
        self.kpi_total = self._make_kpi("Video trong hàng đợi", "0", "#c4b5fd")
        self.kpi_running = self._make_kpi("Đang xử lý", "0", "#7dd3fc")
        self.kpi_done = self._make_kpi("Đã hoàn tất", "0", "#6ee7b7")
        self.kpi_err = self._make_kpi("Cần xử lý lỗi", "0", "#fca5a5")
        for c, _ in (self.kpi_total, self.kpi_running, self.kpi_done, self.kpi_err):
            kpi_row.addWidget(c)
        layout.addLayout(kpi_row)

        q_card, q_l = make_card("Hàng đợi xử lý")
        self.queue_table = QTableWidget(0, 4)
        self.queue_table.setHorizontalHeaderLabels(["Video / Link", "Bước xử lý", "Tiến độ", "Trạng thái"])
        self.queue_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.queue_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.queue_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.queue_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.queue_table.verticalHeader().setVisible(False)
        q_l.addWidget(self.queue_table)
        layout.addWidget(q_card, 1)
        return w

    def _make_kpi(self, label: str, val: str, color: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 10, 16, 10)
        num = QLabel(val)
        num.setStyleSheet(f"color: {color}; font-size: 24px; font-weight: 700; border: none;")
        txt = QLabel(label)
        txt.setObjectName("muted")
        lay.addWidget(num)
        lay.addWidget(txt)
        return card, num

    def _update_summary_card(self) -> None:
        tr = self.settings.get("translation", {})
        prov = tr.get("provider", "Google Gemini")
        model = tr.get("model", "")
        has_key = bool(get_api_key(self.settings, prov))
        mode = self.cb_auto_mode.currentData() if hasattr(self, "cb_auto_mode") else self.settings.get("ocr_mode", "ocr")
        self.lbl_sum_sub.setText(f"Phụ đề: {mode.upper()}")
        self.lbl_sum_api.setText(f"Dịch: {prov} ({model}) · {'Có key' if has_key else 'Chưa có key'}")
        self.lbl_sum_tts.setText(f"Giọng đọc: {self.settings.get('tts_voice', 'vi-VN-HoaiMyNeural')}")
        self.lbl_sum_enc.setText(
            f"Render: {'Intel QSV + CPU' if self.settings.get('prefer_qsv', True) and supports_qsv() else 'CPU libx264'}"
        )

    def _add_local_video(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, "Chọn video nguồn", "", "Video Files (*.mp4 *.mkv *.mov *.avi *.webm)"
        )
        for f in files:
            self._append_queue(f)
            if not self.current_video:
                self._set_active_video(f)

    def _add_link_video(self) -> None:
        url = self.input_link.text().strip()
        if not url:
            return
        self._append_queue(url)
        self.input_link.clear()

    def _append_queue(self, src: str) -> None:
        self.queue_sources.append(src)
        row = self.queue_table.rowCount()
        self.queue_table.insertRow(row)
        display = src if src.startswith("http") else Path(src).name
        self.queue_table.setItem(row, 0, QTableWidgetItem(display))
        self.queue_table.setItem(row, 1, QTableWidgetItem("Chờ bắt đầu"))
        self.queue_table.setItem(row, 2, QTableWidgetItem("0%"))
        self.queue_table.setItem(row, 3, QTableWidgetItem("Đang chờ"))
        self._update_kpis()

    def _clear_queue(self) -> None:
        if self._auto_worker and self._auto_worker.isRunning():
            return
        self.queue_sources.clear()
        self.queue_table.setRowCount(0)
        self._update_kpis()

    def _update_kpis(self) -> None:
        total = len(self.queue_sources)
        running = done = err = 0
        for r in range(self.queue_table.rowCount()):
            st = (self.queue_table.item(r, 3).text() if self.queue_table.item(r, 3) else "")
            if st == "Đang chạy":
                running += 1
            elif st == "Hoàn tất":
                done += 1
            elif st == "Lỗi":
                err += 1
        self.kpi_total[1].setText(str(total))
        self.kpi_running[1].setText(str(running))
        self.kpi_done[1].setText(str(done))
        self.kpi_err[1].setText(str(err))

    def _pick_output_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu MP4", self.input_outdir.text())
        if folder:
            self.input_outdir.setText(folder)
            self.settings["output_dir"] = folder
            save_settings(self.settings)

    def _open_output_dir(self) -> None:
        p = Path(self.input_outdir.text().strip() or self.settings.get("output_dir", ""))
        p.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def _start_auto_queue(self) -> None:
        if not self.queue_sources:
            QMessageBox.information(self, "Hàng đợi trống", "Hãy thêm ít nhất 1 video hoặc link trước.")
            return
        if self._auto_worker and self._auto_worker.isRunning():
            QMessageBox.information(self, "Đang chạy", "Quy trình tự động đang chạy.")
            return
        self.settings["output_dir"] = self.input_outdir.text().strip()
        self.settings["ocr_mode"] = self.cb_auto_mode.currentData()
        save_settings(self.settings)
        self._queue_idx = 0
        self._run_next_in_queue()

    def _run_next_in_queue(self) -> None:
        while self._queue_idx < len(self.queue_sources):
            st_item = self.queue_table.item(self._queue_idx, 3)
            if st_item and st_item.text() == "Hoàn tất":
                self._queue_idx += 1
                continue
            break
        if self._queue_idx >= len(self.queue_sources):
            self.btn_start_auto.setEnabled(True)
            self._update_kpis()
            self.log("INFO: Đã hoàn tất toàn bộ hàng đợi!")
            return

        row = self._queue_idx
        src = self.queue_sources[row]
        self.btn_start_auto.setEnabled(False)
        self.queue_table.setItem(row, 3, QTableWidgetItem("Đang chạy"))
        self._update_kpis()

        worker = AutoPipelineWorker(src, dict(self.settings), self)
        self._auto_worker = worker

        title = src if src.startswith("http") else Path(src).name
        dlg = PipelineProgressDialog(
            title_text=f"Video {row + 1}/{len(self.queue_sources)} · {title}",
            out_dir=self.settings["output_dir"],
            on_cancel=worker.cancel,
            parent=self,
        )
        self._progress_dialog = dlg

        worker.step_updated.connect(dlg.update_step)
        worker.overall_updated.connect(
            lambda txt, pct, r=row: (
                dlg.update_overall(txt, pct),
                self.queue_table.setItem(r, 1, QTableWidgetItem(txt)),
                self.queue_table.setItem(r, 2, QTableWidgetItem(f"{pct:.0f}%")),
            )
        )
        worker.log_emitted.connect(lambda m: (dlg.append_log(m), self.log(m)))
        worker.video_ready.connect(lambda p, reg: (self._set_active_video(p), setattr(self.canvas, "sub_region", reg)))

        def _on_ok(out_mp4: str, r=row) -> None:
            self.queue_table.setItem(r, 1, QTableWidgetItem("Hoàn tất"))
            self.queue_table.setItem(r, 2, QTableWidgetItem("100%"))
            self.queue_table.setItem(r, 3, QTableWidgetItem("Hoàn tất"))
            dlg.mark_finished(out_mp4)
            self._queue_idx += 1
            self._run_next_in_queue()

        def _on_fail(err: str, r=row) -> None:
            self.queue_table.setItem(r, 1, QTableWidgetItem("Lỗi"))
            self.queue_table.setItem(r, 3, QTableWidgetItem("Lỗi"))
            dlg.mark_failed(err)
            self.btn_start_auto.setEnabled(True)
            self._update_kpis()

        worker.finished_ok.connect(_on_ok)
        worker.failed.connect(_on_fail)
        dlg.show()
        worker.start()

    def _show_progress_dialog(self) -> None:
        if self._progress_dialog is not None:
            self._progress_dialog.show()
            self._progress_dialog.raise_()
        else:
            QMessageBox.information(self, "Chưa chạy", "Chưa có tác vụ tự động nào đang chạy.")

    # ==================== PAGE 1: VIDEO SOURCE ====================
    def _build_source_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        c1, l1 = make_card("Chọn video đang dùng")
        r1 = QHBoxLayout()
        self.lbl_src_info = QLabel("Chưa chọn video nguồn")
        btn_pick = QPushButton("Chọn video trên máy")
        btn_pick.setObjectName("primaryBtn")
        btn_pick.clicked.connect(self._pick_active_video)
        r1.addWidget(self.lbl_src_info, 1)
        r1.addWidget(btn_pick)
        l1.addLayout(r1)
        lay.addWidget(c1)

        c2, l2 = make_card("Tải video từ Douyin / Bilibili / YouTube (yt-dlp)")
        r2 = QHBoxLayout()
        self.inp_dl_url = QLineEdit()
        self.inp_dl_url.setPlaceholderText("https://...")
        btn_dl = QPushButton("Tải video MP4")
        btn_dl.setObjectName("secondaryBtn")
        btn_dl.clicked.connect(self._download_source_url)
        r2.addWidget(self.inp_dl_url, 1)
        r2.addWidget(btn_dl)
        l2.addLayout(r2)
        lay.addWidget(c2)

        row_mid = QHBoxLayout()
        c3, l3 = make_card("Nối nhiều clip MP4")
        self.lst_clips = QListWidget()
        self.lst_clips.setMaximumHeight(150)
        l3.addWidget(self.lst_clips)
        r3 = QHBoxLayout()
        btn_add_clip = QPushButton("Thêm clip")
        btn_add_clip.setObjectName("secondaryBtn")
        btn_add_clip.clicked.connect(self._add_concat_clips)
        btn_clear_clip = QPushButton("Xóa hết")
        btn_clear_clip.setObjectName("secondaryBtn")
        btn_clear_clip.clicked.connect(self.lst_clips.clear)
        btn_concat = QPushButton("Nối & lưu MP4")
        btn_concat.setObjectName("primaryBtn")
        btn_concat.clicked.connect(self._do_concat)
        r3.addWidget(btn_add_clip)
        r3.addWidget(btn_clear_clip)
        r3.addStretch(1)
        r3.addWidget(btn_concat)
        l3.addLayout(r3)
        row_mid.addWidget(c3, 3)

        c4, l4 = make_card("Cắt 1 đoạn clip")
        r4 = QHBoxLayout()
        r4.addWidget(QLabel("Từ (giây):"))
        self.sp_split_start = QDoubleSpinBox()
        self.sp_split_start.setRange(0.0, 86400.0)
        self.sp_split_start.setValue(0.0)
        r4.addWidget(self.sp_split_start)
        r4.addWidget(QLabel("Đến (giây):"))
        self.sp_split_end = QDoubleSpinBox()
        self.sp_split_end.setRange(1.0, 86400.0)
        self.sp_split_end.setValue(15.0)
        r4.addWidget(self.sp_split_end)
        l4.addLayout(r4)
        btn_split = QPushButton("Cắt đoạn & lưu MP4")
        btn_split.setObjectName("secondaryBtn")
        btn_split.clicked.connect(self._do_split)
        l4.addWidget(btn_split)
        l4.addStretch(1)
        row_mid.addWidget(c4, 2)
        lay.addLayout(row_mid)
        lay.addStretch(1)
        return w

    def _pick_active_video(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, "Chọn video nguồn", "", "Video Files (*.mp4 *.mkv *.mov *.avi *.webm)")
        if fp:
            self._set_active_video(fp)

    def _download_source_url(self) -> None:
        url = self.inp_dl_url.text().strip()
        if not url:
            return
        out_dir = Path(self.settings.get("work_dir", "")) / "downloads"
        self.log("INFO: Bắt đầu tải video...")
        self._run_bg(
            lambda prog, log, cancel: download_video(url, out_dir, prog, log, cancel),
            on_done=lambda p: (self._set_active_video(str(p)), QMessageBox.information(self, "Xong", f"Đã tải: {p}")),
        )

    def _add_concat_clips(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Chọn các clip để nối", "", "Video Files (*.mp4 *.mkv *.mov)")
        for f in files:
            self.lst_clips.addItem(f)

    def _do_concat(self) -> None:
        paths = [self.lst_clips.item(i).text() for i in range(self.lst_clips.count())]
        if len(paths) < 2:
            QMessageBox.information(self, "Cần ít nhất 2 clip", "Hãy thêm từ 2 clip trở lên để nối.")
            return
        out_fp, _ = QFileDialog.getSaveFileName(self, "Lưu video đã nối", "noi_clip.mp4", "MP4 (*.mp4)")
        if not out_fp:
            return
        self._run_bg(
            lambda _p, log, _c: concat_videos(paths, out_fp, log),
            on_done=lambda p: (self._set_active_video(str(p)), QMessageBox.information(self, "Hoàn tất", f"Đã nối xong: {p}")),
        )

    def _do_split(self) -> None:
        if not self.current_video:
            QMessageBox.information(self, "Chưa có video", "Hãy chọn video nguồn trước.")
            return
        out_fp, _ = QFileDialog.getSaveFileName(self, "Lưu đoạn đã cắt", "clip_cat.mp4", "MP4 (*.mp4)")
        if not out_fp:
            return
        s, e = self.sp_split_start.value(), self.sp_split_end.value()
        src = self.current_video
        self._run_bg(
            lambda _p, log, _c: split_video_segment(src, out_fp, s, e, log),
            on_done=lambda p: QMessageBox.information(self, "Hoàn tất", f"Đã cắt xong: {p}"),
        )

    # ==================== PAGE 2: SUBTITLE & TRANSLATE ====================
    def _build_subtitle_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        tabs = QTabWidget()

        # Tab 1: OCR
        t_ocr = QWidget()
        lo = QVBoxLayout(t_ocr)
        lo.setContentsMargins(14, 14, 14, 14)
        ro1 = QHBoxLayout()
        self.inp_ocr_video = QLineEdit()
        self.inp_ocr_video.setPlaceholderText("Đường dẫn video có phụ đề cứng...")
        btn_ocr_pick = QPushButton("Chọn video")
        btn_ocr_pick.setObjectName("secondaryBtn")
        btn_ocr_pick.clicked.connect(self._pick_active_video)
        ro1.addWidget(self.inp_ocr_video, 1)
        ro1.addWidget(btn_ocr_pick)
        lo.addLayout(ro1)

        ro2 = QHBoxLayout()
        ro2.addWidget(QLabel("Tốc độ quét (FPS):"))
        self.sp_ocr_fps = QDoubleSpinBox()
        self.sp_ocr_fps.setRange(0.25, 3.0)
        self.sp_ocr_fps.setSingleStep(0.25)
        self.sp_ocr_fps.setValue(float(self.settings.get("ocr_fps", 1.0)))
        ro2.addWidget(self.sp_ocr_fps)
        btn_auto_reg = QPushButton("Tự tìm vùng chữ")
        btn_auto_reg.setObjectName("secondaryBtn")
        btn_auto_reg.clicked.connect(self._auto_detect_region)
        btn_go_canvas = QPushButton("Mở khung chỉnh vùng (04)")
        btn_go_canvas.setObjectName("secondaryBtn")
        btn_go_canvas.clicked.connect(lambda: self._switch_page(4))
        btn_run_ocr = QPushButton("Trích phụ đề cứng ra SRT")
        btn_run_ocr.setObjectName("primaryBtn")
        btn_run_ocr.clicked.connect(self._run_ocr_only)
        ro2.addWidget(btn_auto_reg)
        ro2.addWidget(btn_go_canvas)
        ro2.addStretch(1)
        ro2.addWidget(btn_run_ocr)
        lo.addLayout(ro2)

        self.txt_src_srt = QTextEdit()
        self.txt_src_srt.setPlaceholderText("Kết quả phụ đề SRT gốc sẽ hiện tại đây...")
        lo.addWidget(self.txt_src_srt, 1)

        ro3 = QHBoxLayout()
        btn_save_src_srt = QPushButton("Lưu SRT gốc")
        btn_save_src_srt.setObjectName("secondaryBtn")
        btn_save_src_srt.clicked.connect(lambda: self._save_srt_text(self.txt_src_srt.toPlainText(), "source.srt"))
        btn_send_to_tr = QPushButton("Chuyển sang tab Dịch SRT →")
        btn_send_to_tr.setObjectName("primaryBtn")
        btn_send_to_tr.clicked.connect(lambda: (self.txt_tr_src.setPlainText(self.txt_src_srt.toPlainText()), tabs.setCurrentIndex(2)))
        ro3.addWidget(btn_save_src_srt)
        ro3.addStretch(1)
        ro3.addWidget(btn_send_to_tr)
        lo.addLayout(ro3)
        tabs.addTab(t_ocr, "Chữ trên video (OCR)")

        # Tab 2: Whisper
        t_wh = QWidget()
        lw = QVBoxLayout(t_wh)
        lw.setContentsMargins(14, 14, 14, 14)
        rw1 = QHBoxLayout()
        self.inp_whisper_video = QLineEdit()
        self.inp_whisper_video.setPlaceholderText("Đường dẫn video/audio có lời thoại...")
        btn_wh_pick = QPushButton("Chọn file")
        btn_wh_pick.setObjectName("secondaryBtn")
        btn_wh_pick.clicked.connect(self._pick_active_video)
        rw1.addWidget(self.inp_whisper_video, 1)
        rw1.addWidget(btn_wh_pick)
        lw.addLayout(rw1)

        rw2 = QHBoxLayout()
        rw2.addWidget(QLabel("Ngôn ngữ:"))
        self.cb_wh_lang = QComboBox()
        self.cb_wh_lang.addItem("Tự động nhận diện", "auto")
        self.cb_wh_lang.addItem("Tiếng Trung (zh)", "zh")
        self.cb_wh_lang.addItem("Tiếng Anh (en)", "en")
        self.cb_wh_lang.addItem("Tiếng Nhật (ja)", "ja")
        self.cb_wh_lang.addItem("Tiếng Hàn (ko)", "ko")
        rw2.addWidget(self.cb_wh_lang)
        rw2.addWidget(QLabel("Model CPU:"))
        self.cb_wh_model = QComboBox()
        self.cb_wh_model.addItems(["tiny", "base", "small", "medium"])
        self.cb_wh_model.setCurrentText(str(self.settings.get("whisper_model", "base")))
        rw2.addWidget(self.cb_wh_model)
        btn_run_wh = QPushButton("Nhận diện lời thoại (Whisper)")
        btn_run_wh.setObjectName("primaryBtn")
        btn_run_wh.clicked.connect(self._run_whisper_only)
        rw2.addStretch(1)
        rw2.addWidget(btn_run_wh)
        lw.addLayout(rw2)

        lw.addWidget(QLabel("Chạy bằng Faster-Whisper CPU int8 (không cần GPU NVIDIA). Lần đầu chạy sẽ tải model."))
        lw.addStretch(1)
        tabs.addTab(t_wh, "Lời thoại (Whisper)")

        # Tab 3: Translate SRT
        t_tr = QWidget()
        lt = QVBoxLayout(t_tr)
        lt.setContentsMargins(14, 14, 14, 14)
        rt1 = QHBoxLayout()
        btn_load_srt = QPushButton("Nạp file SRT")
        btn_load_srt.setObjectName("secondaryBtn")
        btn_load_srt.clicked.connect(self._load_srt_for_translate)
        btn_open_api = QPushButton("Cấu hình API dịch")
        btn_open_api.setObjectName("secondaryBtn")
        btn_open_api.clicked.connect(lambda: self._switch_page(6))
        btn_do_tr = QPushButton("✨  Dịch sang Tiếng Việt")
        btn_do_tr.setObjectName("primaryBtn")
        btn_do_tr.clicked.connect(self._run_translate_srt)
        btn_save_vi = QPushButton("Lưu SRT tiếng Việt")
        btn_save_vi.setObjectName("secondaryBtn")
        btn_save_vi.clicked.connect(lambda: self._save_srt_text(self.txt_tr_out.toPlainText(), "vi.srt"))
        rt1.addWidget(btn_load_srt)
        rt1.addWidget(btn_open_api)
        rt1.addStretch(1)
        rt1.addWidget(btn_do_tr)
        rt1.addWidget(btn_save_vi)
        lt.addLayout(rt1)

        split = QHBoxLayout()
        c_left = QVBoxLayout()
        c_left.addWidget(QLabel("<b>SRT gốc</b>"))
        self.txt_tr_src = QTextEdit()
        self.txt_tr_src.setPlaceholderText("Dán hoặc nạp nội dung file SRT gốc vào đây...")
        c_left.addWidget(self.txt_tr_src, 1)
        c_right = QVBoxLayout()
        c_right.addWidget(QLabel("<b>SRT tiếng Việt</b>"))
        self.txt_tr_out = QTextEdit()
        self.txt_tr_out.setPlaceholderText("Bản dịch tiếng Việt sẽ hiện ở đây...")
        c_right.addWidget(self.txt_tr_out, 1)
        split.addLayout(c_left, 1)
        split.addLayout(c_right, 1)
        lt.addLayout(split, 1)
        tabs.addTab(t_tr, "Dịch SRT")

        lay.addWidget(tabs, 1)
        return w

    def _auto_detect_region(self) -> None:
        vid = self.inp_ocr_video.text().strip() or self.current_video
        if not vid or not Path(vid).exists():
            QMessageBox.information(self, "Chưa chọn video", "Hãy chọn video trước.")
            return
        self._run_bg(
            lambda prog, log, _c: detect_subtitle_region(vid, sample_count=10, progress_cb=prog, log_cb=log),
            on_done=lambda res: (
                self._apply_detected_region(res[0], res[1])
            ),
        )

    def _apply_detected_region(self, norm: list[float], hits: int) -> None:
        self.settings["sub_region"] = norm
        save_settings(self.settings)
        self.canvas.sub_region = list(norm)
        self.canvas.update()
        self._update_region_label()
        QMessageBox.information(self, "Tìm vùng chữ", f"Đã cập nhật vùng phụ đề (phát hiện ở {hits}/10 khung hình).")

    def _run_ocr_only(self) -> None:
        vid = self.inp_ocr_video.text().strip() or self.current_video
        if not vid or not Path(vid).exists():
            QMessageBox.information(self, "Chưa chọn video", "Hãy chọn video trước.")
            return
        self.settings["ocr_fps"] = self.sp_ocr_fps.value()
        save_settings(self.settings)
        reg = list(self.canvas.sub_region)
        fps = float(self.sp_ocr_fps.value())
        self._run_bg(
            lambda prog, log, cancel: ocr_video_to_srt(vid, reg, fps, prog, log, cancel),
            on_done=self._on_src_srt_ready,
        )

    def _run_whisper_only(self) -> None:
        vid = self.inp_whisper_video.text().strip() or self.current_video
        if not vid or not Path(vid).exists():
            QMessageBox.information(self, "Chưa chọn file", "Hãy chọn video/audio trước.")
            return
        model = self.cb_wh_model.currentText()
        lang = self.cb_wh_lang.currentData()
        self.settings["whisper_model"] = model
        self.settings["source_lang"] = lang
        save_settings(self.settings)
        work_dir = Path(self.settings["work_dir"]) / "whisper_tmp"
        self._run_bg(
            lambda prog, log, cancel: whisper_video_to_srt(vid, work_dir, model, lang, prog, log, cancel),
            on_done=self._on_src_srt_ready,
        )

    def _on_src_srt_ready(self, items: list[SrtItem]) -> None:
        self.current_src_srt_items = items
        srt_text = format_srt(items)
        self.txt_src_srt.setPlainText(srt_text)
        self.txt_tr_src.setPlainText(srt_text)
        self.log(f"INFO: Đã trích {len(items)} dòng phụ đề gốc.")
        QMessageBox.information(self, "Hoàn tất", f"Đã trích được {len(items)} dòng phụ đề!")

    def _load_srt_for_translate(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, "Chọn file SRT gốc", "", "Subtitle Files (*.srt)")
        if fp:
            items = read_srt(fp)
            self.current_src_srt_items = items
            self.txt_tr_src.setPlainText(format_srt(items))
            self.log(f"INFO: Đã nạp {len(items)} câu từ {Path(fp).name}")

    def _run_translate_srt(self) -> None:
        raw = self.txt_tr_src.toPlainText().strip()
        if not raw:
            QMessageBox.information(self, "Chưa có SRT", "Hãy trích phụ đề hoặc nạp file SRT gốc trước.")
            return
        items = parse_srt_text(raw)
        if not items:
            QMessageBox.warning(self, "Sai định dạng SRT", "Không đọc được mốc thời gian SRT hợp lệ.")
            return
        if not get_api_key(self.settings):
            QMessageBox.information(self, "Thiếu API key", "Vào mục 'Cấu hình dịch thuật' để nhập API key trước.")
            return
        cfg = dict(self.settings)
        self._run_bg(
            lambda prog, log, cancel: translate_srt_items(items, cfg, progress_cb=prog, log_cb=log, cancel_cb=cancel),
            on_done=self._on_vi_srt_ready,
        )

    def _on_vi_srt_ready(self, items: list[SrtItem]) -> None:
        self.current_vi_srt_items = items
        txt = format_srt(items)
        self.txt_tr_out.setPlainText(txt)
        self.txt_tts_srt.setPlainText(txt)
        self.log(f"INFO: Dịch hoàn tất {len(items)} câu tiếng Việt!")
        QMessageBox.information(self, "Dịch xong", f"Đã dịch {len(items)} câu sang tiếng Việt.")

    def _save_srt_text(self, text: str, default_name: str) -> None:
        if not text.strip():
            return
        fp, _ = QFileDialog.getSaveFileName(self, "Lưu file SRT", default_name, "SRT (*.srt)")
        if fp:
            Path(fp).write_text(text, encoding="utf-8")
            self.log(f"INFO: Đã lưu {fp}")

    # ==================== PAGE 3: VOICE (TTS) ====================
    def _build_voice_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        c1, l1 = make_card("Thiết lập giọng đọc (Edge-TTS Tiếng Việt)")
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("Giọng đọc:"))
        self.cb_voice = QComboBox()
        for vid, label in VI_VOICES:
            self.cb_voice.addItem(label, vid)
        cur_v = self.settings.get("tts_voice", "vi-VN-HoaiMyNeural")
        idx = self.cb_voice.findData(cur_v)
        if idx >= 0:
            self.cb_voice.setCurrentIndex(idx)
        r1.addWidget(self.cb_voice, 2)
        btn_sample = QPushButton("Nghe mẫu")
        btn_sample.setObjectName("secondaryBtn")
        btn_sample.clicked.connect(self._preview_tts_voice)
        r1.addWidget(btn_sample)
        r1.addWidget(QLabel("Tốc độ:"))
        self.sp_tts_speed = QDoubleSpinBox()
        self.sp_tts_speed.setRange(0.6, 1.8)
        self.sp_tts_speed.setSingleStep(0.05)
        self.sp_tts_speed.setValue(float(self.settings.get("tts_speed", 1.0)))
        r1.addWidget(self.sp_tts_speed)
        l1.addLayout(r1)

        self.chk_trim_sil = QCheckBox("Cắt khoảng lặng dài ở đầu/cuối mỗi câu & tự căn tốc độ theo mốc SRT")
        self.chk_trim_sil.setChecked(bool(self.settings.get("tts_trim_silence", True)))
        l1.addWidget(self.chk_trim_sil)
        lay.addWidget(c1)

        c2, l2 = make_card("Nội dung phụ đề tiếng Việt cần lồng tiếng")
        r2 = QHBoxLayout()
        btn_load_vi = QPushButton("Nạp file SRT")
        btn_load_vi.setObjectName("secondaryBtn")
        btn_load_vi.clicked.connect(self._load_srt_for_tts)
        btn_gen_tts = QPushButton("🎙  Tạo giọng đọc toàn bộ (MP3)")
        btn_gen_tts.setObjectName("primaryBtn")
        btn_gen_tts.clicked.connect(self._run_tts_build)
        r2.addWidget(btn_load_vi)
        r2.addStretch(1)
        r2.addWidget(btn_gen_tts)
        l2.addLayout(r2)
        self.txt_tts_srt = QTextEdit()
        self.txt_tts_srt.setPlaceholderText("SRT tiếng Việt sẽ tự động điền sau khi dịch, hoặc nạp file .srt tại đây...")
        l2.addWidget(self.txt_tts_srt, 1)
        self.lbl_tts_out = QLabel("Chưa tạo file voice_track.mp3")
        self.lbl_tts_out.setObjectName("muted")
        l2.addWidget(self.lbl_tts_out)
        lay.addWidget(c2, 1)
        return w

    def _preview_tts_voice(self) -> None:
        voice = self.cb_voice.currentData()
        speed = float(self.sp_tts_speed.value())
        out_mp3 = Path(self.settings["work_dir"]) / "preview_voice.mp3"
        self._run_bg(
            lambda _p, log, _c: (
                log(f"INFO: Đang tạo giọng mẫu {voice}..."),
                synthesize_line("Xin chào, đây là giọng đọc thử nghiệm của Vietsub Studio.", voice, speed, out_mp3),
            )[1],
            on_done=lambda p: QDesktopServices.openUrl(QUrl.fromLocalFile(str(p))),
        )

    def _load_srt_for_tts(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, "Chọn file SRT tiếng Việt", "", "SRT (*.srt)")
        if fp:
            self.txt_tts_srt.setPlainText(format_srt(read_srt(fp)))

    def _run_tts_build(self) -> None:
        raw = self.txt_tts_srt.toPlainText().strip()
        if not raw:
            QMessageBox.information(self, "Chưa có SRT", "Hãy nạp hoặc dịch SRT tiếng Việt trước.")
            return
        items = parse_srt_text(raw)
        if not items:
            QMessageBox.warning(self, "SRT không hợp lệ", "Không đọc được dòng SRT nào.")
            return
        voice = self.cb_voice.currentData()
        speed = float(self.sp_tts_speed.value())
        trim = bool(self.chk_trim_sil.isChecked())
        self.settings["tts_voice"] = voice
        self.settings["tts_speed"] = speed
        self.settings["tts_trim_silence"] = trim
        save_settings(self.settings)

        dur = max(self.current_video_duration, items[-1].end + 1.0)
        out_dir = Path(self.settings["work_dir"]) / "tts_manual"
        self._run_bg(
            lambda prog, log, cancel: build_voice_track(
                items, dur, out_dir, voice=voice, speed=speed,
                trim_silence=trim, align_to_srt=True,
                progress_cb=prog, log_cb=log, cancel_cb=cancel,
            ),
            on_done=self._on_tts_ready,
        )

    def _on_tts_ready(self, mp3_path: Path) -> None:
        self.current_voice_track = str(mp3_path)
        self.lbl_tts_out.setText(f"✅ Đã tạo track giọng đọc: {mp3_path}")
        QMessageBox.information(self, "Hoàn tất TTS", f"Đã ghép giọng đọc:\n{mp3_path}")

    # ==================== PAGE 4: EXPORT & REGION CANVAS ====================
    def _build_export_page(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # Left: interactive preview canvas
        left_card, ll = make_card("Xem trước & kéo-thả vùng che phụ đề / logo")
        self.canvas = RegionCanvas()
        self.canvas.sub_region = list(self.settings.get("sub_region", [0.10, 0.80, 0.80, 0.13]))
        self.canvas.logo_regions = [list(r) for r in self.settings.get("logo_blur_regions", [])]
        self.canvas.region_changed.connect(self._on_canvas_region_changed)
        ll.addWidget(self.canvas, 1)

        self.sl_frame = QSlider(Qt.Horizontal)
        self.sl_frame.setRange(0, 100)
        self.sl_frame.sliderReleased.connect(lambda: self._load_preview_frame(self.sl_frame.value() / 10.0))
        ll.addWidget(self.sl_frame)

        ctrl = QHBoxLayout()
        for label, delta in [("-5s", -5.0), ("-1s", -1.0), ("+1s", 1.0), ("+5s", 5.0)]:
            b = QPushButton(label)
            b.setObjectName("secondaryBtn")
            b.clicked.connect(lambda _=False, d=delta: self._seek_preview_delta(d))
            ctrl.addWidget(b)
        self.lbl_region_px = QLabel("Vùng sub gốc: --")
        self.lbl_region_px.setObjectName("muted")
        ctrl.addStretch(1)
        ctrl.addWidget(self.lbl_region_px)
        btn_center = QPushButton("Căn giữa")
        btn_center.setObjectName("secondaryBtn")
        btn_center.clicked.connect(self._center_sub_region)
        ctrl.addWidget(btn_center)
        ll.addLayout(ctrl)
        lay.addWidget(left_card, 3)

        # Right: display & export settings
        right_card, rl = make_card("Thiết lập hiển thị & xuất MP4")
        mode_row = QHBoxLayout()
        self.btn_mode_sub = QPushButton("Che chữ gốc")
        self.btn_mode_logo = QPushButton("Che logo cố định")
        for b in (self.btn_mode_sub, self.btn_mode_logo):
            b.setObjectName("secondaryBtn")
            b.setCheckable(True)
        self.btn_mode_sub.setChecked(True)
        self.btn_mode_sub.clicked.connect(lambda: (self.btn_mode_logo.setChecked(False), self.canvas.set_mode("sub")))
        self.btn_mode_logo.clicked.connect(lambda: (self.btn_mode_sub.setChecked(False), self.canvas.set_mode("logo")))
        mode_row.addWidget(self.btn_mode_sub)
        mode_row.addWidget(self.btn_mode_logo)
        rl.addLayout(mode_row)

        self.chk_sub_blur = QCheckBox("Làm mờ phụ đề gốc (ô màu cam)")
        self.chk_sub_blur.setChecked(bool(self.settings.get("sub_blur_enabled", True)))
        rl.addWidget(self.chk_sub_blur)

        bs_row = QHBoxLayout()
        bs_row.addWidget(QLabel("Mức mờ sub gốc:"))
        self.sp_sub_blur = QSpinBox()
        self.sp_sub_blur.setRange(2, 30)
        self.sp_sub_blur.setValue(int(self.settings.get("sub_blur_strength", 12)))
        bs_row.addWidget(self.sp_sub_blur)
        rl.addLayout(bs_row)

        self.chk_logo_blur = QCheckBox("Che logo / chữ cố định (các ô màu vàng)")
        self.chk_logo_blur.setChecked(bool(self.settings.get("logo_blur_enabled", False)))
        rl.addWidget(self.chk_logo_blur)

        lb_row = QHBoxLayout()
        btn_add_logo_box = QPushButton("+ Thêm vùng logo")
        btn_add_logo_box.setObjectName("secondaryBtn")
        btn_add_logo_box.clicked.connect(self._add_logo_blur_box)
        btn_del_logo_box = QPushButton("Xóa vùng chọn")
        btn_del_logo_box.setObjectName("secondaryBtn")
        btn_del_logo_box.clicked.connect(self._del_logo_blur_box)
        lb_row.addWidget(btn_add_logo_box)
        lb_row.addWidget(btn_del_logo_box)
        rl.addLayout(lb_row)

        self.chk_vi_sub = QCheckBox("Chèn phụ đề tiếng Việt vào video")
        self.chk_vi_sub.setChecked(bool(self.settings.get("vi_sub_enabled", True)))
        rl.addWidget(self.chk_vi_sub)

        fs_row = QHBoxLayout()
        fs_row.addWidget(QLabel("Cỡ chữ Việt:"))
        self.sp_font_size = QSpinBox()
        self.sp_font_size.setRange(12, 64)
        self.sp_font_size.setValue(int(self.settings.get("vi_sub_font_size", 24)))
        fs_row.addWidget(self.sp_font_size)
        rl.addLayout(fs_row)

        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel("Âm gốc:"))
        self.sp_orig_vol = QDoubleSpinBox()
        self.sp_orig_vol.setRange(0.0, 1.5)
        self.sp_orig_vol.setSingleStep(0.05)
        self.sp_orig_vol.setValue(float(self.settings.get("orig_audio_volume", 0.22)))
        vol_row.addWidget(self.sp_orig_vol)
        vol_row.addWidget(QLabel("TTS:"))
        self.sp_tts_vol = QDoubleSpinBox()
        self.sp_tts_vol.setRange(0.0, 2.0)
        self.sp_tts_vol.setSingleStep(0.1)
        self.sp_tts_vol.setValue(float(self.settings.get("tts_audio_volume", 1.0)))
        vol_row.addWidget(self.sp_tts_vol)
        rl.addLayout(vol_row)

        clogo_row = QHBoxLayout()
        self.chk_custom_logo = QCheckBox("Chèn logo kênh (PNG):")
        self.chk_custom_logo.setChecked(bool(self.settings.get("custom_logo_enabled", False)))
        btn_pick_logo = QPushButton("Chọn PNG")
        btn_pick_logo.setObjectName("secondaryBtn")
        btn_pick_logo.clicked.connect(self._pick_custom_logo)
        clogo_row.addWidget(self.chk_custom_logo)
        clogo_row.addWidget(btn_pick_logo)
        rl.addLayout(clogo_row)

        self.chk_qsv = QCheckBox("Ưu tiên tăng tốc Intel Quick Sync (h264_qsv)")
        self.chk_qsv.setChecked(bool(self.settings.get("prefer_qsv", True)))
        rl.addWidget(self.chk_qsv)

        rl.addStretch(1)
        btn_pick_v2 = QPushButton("Chọn video để xem trước")
        btn_pick_v2.setObjectName("secondaryBtn")
        btn_pick_v2.clicked.connect(self._pick_active_video)
        rl.addWidget(btn_pick_v2)

        out_btns = QHBoxLayout()
        btn_sample15 = QPushButton("Xuất mẫu 15s")
        btn_sample15.setObjectName("secondaryBtn")
        btn_sample15.clicked.connect(lambda: self._do_manual_render(max_dur=15.0))
        btn_render_full = QPushButton("Xuất video MP4")
        btn_render_full.setObjectName("primaryBtn")
        btn_render_full.clicked.connect(lambda: self._do_manual_render(max_dur=None))
        out_btns.addWidget(btn_sample15)
        out_btns.addWidget(btn_render_full)
        rl.addLayout(out_btns)
        lay.addWidget(right_card, 2)
        return w

    def _load_preview_frame(self, sec: float) -> None:
        if not self.current_video:
            return
        sec = max(0.0, min(self.current_video_duration, sec))
        frame = read_frame_at(self.current_video, sec)
        if frame is not None:
            self.canvas.set_frame_rgb(frame)
            self._update_region_label()
            self.sl_frame.blockSignals(True)
            self.sl_frame.setValue(int(sec * 10))
            self.sl_frame.blockSignals(False)

    def _seek_preview_delta(self, delta: float) -> None:
        cur = self.sl_frame.value() / 10.0
        self._load_preview_frame(cur + delta)

    def _on_canvas_region_changed(self) -> None:
        self.settings["sub_region"] = list(self.canvas.sub_region)
        self.settings["logo_blur_regions"] = [list(r) for r in self.canvas.logo_regions]
        self._update_region_label()

    def _update_region_label(self) -> None:
        x, y, w, h = self.canvas.get_sub_region_px()
        self.lbl_region_px.setText(f"Sub gốc: X {x} · Y {y} · {w}×{h} px")

    def _center_sub_region(self) -> None:
        _, ny, nw, nh = self.canvas.sub_region
        self.canvas.sub_region = [round((1.0 - nw) / 2.0, 4), ny, nw, nh]
        self.canvas.update()
        self._on_canvas_region_changed()

    def _add_logo_blur_box(self) -> None:
        self.canvas.logo_regions.append([0.03, 0.03, 0.14, 0.10])
        self.canvas.selected_logo_idx = len(self.canvas.logo_regions) - 1
        self.btn_mode_logo.setChecked(True)
        self.btn_mode_sub.setChecked(False)
        self.canvas.set_mode("logo")
        self.chk_logo_blur.setChecked(True)
        self._on_canvas_region_changed()

    def _del_logo_blur_box(self) -> None:
        idx = self.canvas.selected_logo_idx
        if 0 <= idx < len(self.canvas.logo_regions):
            self.canvas.logo_regions.pop(idx)
            self.canvas.selected_logo_idx = len(self.canvas.logo_regions) - 1
            self.canvas.update()
            self._on_canvas_region_changed()

    def _pick_custom_logo(self) -> None:
        fp, _ = QFileDialog.getOpenFileName(self, "Chọn ảnh logo PNG", "", "Images (*.png *.jpg *.webp)")
        if fp:
            self.settings["custom_logo_path"] = fp
            self.chk_custom_logo.setChecked(True)
            save_settings(self.settings)

    def _sync_export_settings(self) -> None:
        self.settings["sub_blur_enabled"] = self.chk_sub_blur.isChecked()
        self.settings["sub_blur_strength"] = self.sp_sub_blur.value()
        self.settings["sub_region"] = list(self.canvas.sub_region)
        self.settings["logo_blur_enabled"] = self.chk_logo_blur.isChecked()
        self.settings["logo_blur_regions"] = [list(r) for r in self.canvas.logo_regions]
        self.settings["vi_sub_enabled"] = self.chk_vi_sub.isChecked()
        self.settings["vi_sub_font_size"] = self.sp_font_size.value()
        self.settings["orig_audio_volume"] = self.sp_orig_vol.value()
        self.settings["tts_audio_volume"] = self.sp_tts_vol.value()
        self.settings["custom_logo_enabled"] = self.chk_custom_logo.isChecked()
        self.settings["prefer_qsv"] = self.chk_qsv.isChecked()
        save_settings(self.settings)

    def _do_manual_render(self, max_dur: Optional[float]) -> None:
        if not self.current_video:
            QMessageBox.information(self, "Chưa chọn video", "Hãy chọn video nguồn trước.")
            return
        self._sync_export_settings()
        raw_srt = self.txt_tr_out.toPlainText().strip() or self.txt_tts_srt.toPlainText().strip() or self.txt_src_srt.toPlainText().strip()
        srt_items = parse_srt_text(raw_srt) if raw_srt else None
        suffix = "_mau15s" if max_dur else "_vietsub"
        default_name = f"{safe_filename(Path(self.current_video).stem)}{suffix}.mp4"
        out_fp = str(Path(self.settings["output_dir"]) / default_name)
        src = self.current_video
        voice = self.current_voice_track
        cfg = dict(self.settings)
        self._run_bg(
            lambda prog, log, cancel: render_video(
                src, out_fp, cfg, srt_items=srt_items, voice_track=voice,
                max_duration_sec=max_dur, progress_cb=prog, log_cb=log, cancel_cb=cancel,
            ),
            on_done=lambda p: (
                QMessageBox.information(self, "Render xong", f"Đã xuất MP4:\n{p}"),
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).parent))),
            ),
        )

    # ==================== PAGE 5: ENV CHECK ====================
    def _build_env_page(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        card, cl = make_card("Trạng thái công cụ & thư viện Python")

        top = QHBoxLayout()
        top.addWidget(QLabel(f"Python: <b>{sys.version.split()[0]}</b> ({sys.executable})"))
        btn_refresh = QPushButton("Kiểm tra lại")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.clicked.connect(self._refresh_env_table)
        top.addWidget(btn_refresh)
        cl.addLayout(top)

        self.env_table = QTableWidget(0, 3)
        self.env_table.setHorizontalHeaderLabels(["Thành phần", "Loại", "Trạng thái"])
        self.env_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.env_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.env_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.env_table.verticalHeader().setVisible(False)
        cl.addWidget(self.env_table)
        layout.addWidget(card, 1)
        return w

    def _refresh_env_table(self) -> None:
        checks = [
            ("FFmpeg (render video)", "CLI", which_ffmpeg() is not None),
            ("FFprobe (đọc metadata)", "CLI", which_ffprobe() is not None),
            ("Intel Quick Sync (h264_qsv)", "GPU", supports_qsv()),
            ("Git (quản lý code)", "CLI", shutil.which("git") is not None),
            ("VS Code (code command)", "CLI", shutil.which("code") is not None),
            ("PySide6 (giao diện)", "Python", self._has_mod("PySide6")),
            ("psutil (CPU/RAM)", "Python", self._has_mod("psutil")),
            ("OpenCV (cv2)", "Python", self._has_mod("cv2")),
            ("Pillow (PIL)", "Python", self._has_mod("PIL")),
            ("yt-dlp (tải Douyin/Bilibili)", "Python", self._has_mod("yt_dlp")),
            ("RapidOCR (đọc sub cứng)", "Python", self._has_mod("rapidocr_onnxruntime")),
            ("Faster-Whisper (nghe lời thoại)", "Python", self._has_mod("faster_whisper")),
            ("Edge-TTS (giọng đọc Việt)", "Python", self._has_mod("edge_tts")),
            ("Google GenAI (Gemini API)", "Python", self._has_mod("google.genai")),
            ("OpenAI SDK", "Python", self._has_mod("openai")),
            ("httpx (HTTP client)", "Python", self._has_mod("httpx")),
            ("pysrt (xử lý SRT)", "Python", self._has_mod("pysrt")),
        ]
        self.env_table.setRowCount(len(checks))
        for row, (name, kind, ok) in enumerate(checks):
            self.env_table.setItem(row, 0, QTableWidgetItem(name))
            self.env_table.setItem(row, 1, QTableWidgetItem(kind))
            self.env_table.setItem(row, 2, QTableWidgetItem("✅ Sẵn sàng" if ok else "❌ Chưa có"))

    @staticmethod
    def _has_mod(mod: str) -> bool:
        try:
            importlib.import_module(mod)
            return True
        except Exception:
            return False

    # ==================== PAGE 6: API CONFIG ====================
    def _build_api_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        card, cl = make_card("Nguồn dịch (API)")
        tr = self.settings.get("translation", {})

        row = QHBoxLayout()
        row.addWidget(QLabel("Nhà cung cấp:"))
        self.cb_provider = QComboBox()
        self.cb_provider.addItems(list(PROVIDER_DEFAULTS.keys()))
        self.cb_provider.setCurrentText(str(tr.get("provider", "Google Gemini")))
        self.cb_provider.currentTextChanged.connect(self._on_provider_changed)
        row.addWidget(self.cb_provider, 1)

        row.addWidget(QLabel("Model:"))
        self.inp_model = QLineEdit(str(tr.get("model", "gemini-2.5-flash")))
        row.addWidget(self.inp_model, 1)
        cl.addLayout(row)

        url_row = QHBoxLayout()
        url_row.addWidget(QLabel("Base URL (tùy chọn):"))
        self.inp_base_url = QLineEdit(str(tr.get("base_url", "")))
        self.inp_base_url.setPlaceholderText("Để trống nếu dùng mặc định (Google Gemini / OpenAI)")
        url_row.addWidget(self.inp_base_url, 1)
        cl.addLayout(url_row)

        key_hdr = QHBoxLayout()
        key_hdr.addWidget(QLabel("API Key (mỗi dòng 1 key để tự xoay khi hết quota — không chụp ảnh lộ key!):"))
        self.chk_hide_key = QCheckBox("Ẩn key")
        self.chk_hide_key.setChecked(True)
        self.chk_hide_key.toggled.connect(self._toggle_key_mask)
        key_hdr.addStretch(1)
        key_hdr.addWidget(self.chk_hide_key)
        cl.addLayout(key_hdr)

        self.inp_api_key_line = QLineEdit()
        self.inp_api_key_line.setEchoMode(QLineEdit.Password)
        self.inp_api_key_line.setPlaceholderText("Dán API key mới tại đây (ví dụ AIza...)")
        self.txt_api_keys = QTextEdit()
        self.txt_api_keys.setMaximumHeight(95)
        self.txt_api_keys.setPlaceholderText("Mỗi dòng 1 key nếu muốn xoay vòng nhiều key...")
        self.txt_api_keys.setVisible(False)
        cl.addWidget(self.inp_api_key_line)
        cl.addWidget(self.txt_api_keys)

        cl.addWidget(QLabel("Phong cách dịch:"))
        self.txt_style_prompt = QTextEdit()
        self.txt_style_prompt.setMaximumHeight(68)
        self.txt_style_prompt.setPlainText(str(tr.get("style_prompt", "")))
        cl.addWidget(self.txt_style_prompt)

        cl.addWidget(QLabel("Quy tắc xưng hô / từ điển nhân vật (tùy chọn):"))
        self.txt_glossary = QTextEdit()
        self.txt_glossary.setMaximumHeight(78)
        self.txt_glossary.setPlaceholderText("Ví dụ:\n小明 -> Tiểu Minh (nam chính, gọi nữ chính là em)\n林老师 -> Cô Lâm")
        self.txt_glossary.setPlainText(str(tr.get("glossary", "")))
        cl.addWidget(self.txt_glossary)

        btn_row = QHBoxLayout()
        btn_test = QPushButton("Kiểm tra kết nối API")
        btn_test.setObjectName("secondaryBtn")
        btn_test.clicked.connect(self._test_api_btn)
        btn_save = QPushButton("Lưu cấu hình")
        btn_save.setObjectName("primaryBtn")
        btn_save.clicked.connect(self._save_api_config)
        btn_row.addWidget(btn_test)
        btn_row.addStretch(1)
        btn_row.addWidget(btn_save)
        cl.addLayout(btn_row)

        lay.addWidget(card)
        lay.addStretch(1)
        self._load_key_for_provider(self.cb_provider.currentText())
        return w

    def _toggle_key_mask(self, hide: bool) -> None:
        if hide:
            self.inp_api_key_line.setText(self.txt_api_keys.toPlainText().strip().splitlines()[0] if self.txt_api_keys.toPlainText().strip() else self.inp_api_key_line.text())
        else:
            if not self.txt_api_keys.toPlainText().strip() and self.inp_api_key_line.text().strip():
                self.txt_api_keys.setPlainText(self.inp_api_key_line.text().strip())
        self.inp_api_key_line.setVisible(hide)
        self.txt_api_keys.setVisible(not hide)

    def _load_key_for_provider(self, provider: str) -> None:
        keys_raw = str(self.settings.get("translation", {}).get("api_keys", {}).get(provider, ""))
        self.txt_api_keys.setPlainText(keys_raw)
        first = keys_raw.strip().splitlines()[0].strip() if keys_raw.strip() else ""
        self.inp_api_key_line.setText(first)

    def _on_provider_changed(self, provider: str) -> None:
        defaults = PROVIDER_DEFAULTS.get(provider, {})
        self.inp_model.setText(defaults.get("model", ""))
        self.inp_base_url.setText(defaults.get("base_url", ""))
        self._load_key_for_provider(provider)

    def _collect_api_keys_text(self) -> str:
        if self.chk_hide_key.isChecked():
            existing = self.txt_api_keys.toPlainText().strip()
            line_val = self.inp_api_key_line.text().strip()
            if line_val and (not existing or existing.splitlines()[0].strip() != line_val):
                rest = existing.splitlines()[1:] if existing else []
                return "\n".join([line_val, *rest])
            return existing or line_val
        return self.txt_api_keys.toPlainText().strip()

    def _save_api_config(self) -> None:
        provider = self.cb_provider.currentText()
        tr = self.settings.setdefault("translation", {})
        tr["provider"] = provider
        tr["model"] = self.inp_model.text().strip()
        tr["base_url"] = self.inp_base_url.text().strip()
        tr.setdefault("api_keys", {})[provider] = self._collect_api_keys_text()
        tr["style_prompt"] = self.txt_style_prompt.toPlainText().strip()
        tr["glossary"] = self.txt_glossary.toPlainText().strip()
        save_settings(self.settings)
        self._update_summary_card()
        self.log(f"INFO: Đã lưu cấu hình dịch thuật ({provider} · {tr['model']}).")
        QMessageBox.information(self, "Đã lưu", "Đã lưu cấu hình API dịch thuật vào máy.")

    def _test_api_btn(self) -> None:
        self._save_api_config()
        provider = self.cb_provider.currentText()
        model = self.inp_model.text().strip()
        base_url = self.inp_base_url.text().strip()
        key = get_api_key(self.settings, provider)
        self._run_bg(
            lambda _p, log, _c: (log(f"INFO: Đang kiểm tra kết nối {provider}..."), test_api_connection(provider, model, base_url, key))[1],
            on_done=lambda reply: QMessageBox.information(self, "Kết nối OK", f"{provider} phản hồi:\n{reply}"),
        )


def main() -> None:
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(APP_STYLE)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
