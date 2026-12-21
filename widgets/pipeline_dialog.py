"""Hộp thoại theo dõi quy trình tự động 7 bước (giống màn hình Gián Vietsub)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)

from core.pipeline import STEP_NAMES


class PipelineProgressDialog(QDialog):
    """Modal hiển thị tiến độ 7 bước, thanh tổng, log trực tiếp và nút Dừng / Mở thư mục."""

    def __init__(self, title_text: str, out_dir: str, on_cancel=None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Vietsub Studio · Theo dõi quy trình tự động")
        self.resize(860, 560)
        self._out_dir = out_dir
        self._on_cancel = on_cancel

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.lbl_title = QLabel(f"🎬  {title_text}")
        self.lbl_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff;")
        self.lbl_badge = QLabel("BƯỚC 01 / 07")
        self.lbl_badge.setStyleSheet(
            "background-color: #2b233f; border: 1px solid #a78bfa; border-radius: 8px; "
            "padding: 4px 12px; color: #fde68a; font-weight: 700;"
        )
        top.addWidget(self.lbl_title, 1)
        top.addWidget(self.lbl_badge)
        lay.addLayout(top)

        self.overall_bar = QProgressBar()
        self.overall_bar.setRange(0, 100)
        self.overall_bar.setValue(0)
        self.overall_bar.setStyleSheet(
            "QProgressBar { background:#110d1b; border:1px solid #352b50; border-radius:7px; height:16px; text-align:center; color:#fff; }"
            "QProgressBar::chunk { background:#b59cf7; border-radius:6px; }"
        )
        lay.addWidget(self.overall_bar)

        self.table = QTableWidget(len(STEP_NAMES), 4)
        self.table.setHorizontalHeaderLabels(["Bước xử lý", "Trạng thái", "Tiến độ", "Thời gian"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.table.setColumnWidth(2, 130)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)

        self._bars: list[QProgressBar] = []
        for i, name in enumerate(STEP_NAMES):
            self.table.setItem(i, 0, QTableWidgetItem(name))
            self.table.setItem(i, 1, QTableWidgetItem("Chờ"))
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setStyleSheet(
                "QProgressBar { background:#181326; border:1px solid #352b50; border-radius:5px; text-align:center; color:#fff; }"
                "QProgressBar::chunk { background:#9f83e6; border-radius:4px; }"
            )
            self._bars.append(bar)
            self.table.setCellWidget(i, 2, bar)
            self.table.setItem(i, 3, QTableWidgetItem("—"))
        lay.addWidget(self.table, 1)

        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(130)
        lay.addWidget(self.log_box)

        btn_row = QHBoxLayout()
        self.btn_stop = QPushButton("Dừng")
        self.btn_stop.setObjectName("secondaryBtn")
        self.btn_stop.setStyleSheet("color: #fca5a5; border-color: #7f3232;")
        self.btn_stop.clicked.connect(self._handle_cancel)
        btn_row.addWidget(self.btn_stop)

        btn_row.addStretch(1)
        self.btn_open_dir = QPushButton("Mở thư mục video")
        self.btn_open_dir.setObjectName("secondaryBtn")
        self.btn_open_dir.clicked.connect(self._open_out_dir)
        btn_row.addWidget(self.btn_open_dir)

        self.btn_close = QPushButton("Ẩn bảng")
        self.btn_close.setObjectName("primaryBtn")
        self.btn_close.clicked.connect(self.accept)
        btn_row.addWidget(self.btn_close)
        lay.addLayout(btn_row)

    def update_step(self, idx: int, status: str, pct: float, elapsed: str) -> None:
        if 0 <= idx < len(STEP_NAMES):
            self.lbl_badge.setText(f"BƯỚC {idx + 1:02d} / 07")
            self.table.setItem(idx, 1, QTableWidgetItem(status))
            self._bars[idx].setValue(int(max(0, min(100, round(pct)))))
            self.table.setItem(idx, 3, QTableWidgetItem(elapsed))

    def update_overall(self, _text: str, pct: float) -> None:
        self.overall_bar.setValue(int(max(0, min(100, round(pct)))))

    def append_log(self, msg: str) -> None:
        self.log_box.append(msg)

    def mark_finished(self, output_path: str) -> None:
        self._out_dir = str(Path(output_path).parent)
        self.overall_bar.setValue(100)
        self.btn_stop.setEnabled(False)
        self.append_log(f"✅ HOÀN TẤT: {output_path}")

    def mark_failed(self, err: str) -> None:
        self.btn_stop.setEnabled(False)
        self.append_log(f"❌ LỖI: {err}")

    def _handle_cancel(self) -> None:
        self.btn_stop.setEnabled(False)
        self.append_log("INFO: Đang gửi yêu cầu dừng...")
        if self._on_cancel:
            self._on_cancel()

    def _open_out_dir(self) -> None:
        p = Path(self._out_dir)
        p.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
