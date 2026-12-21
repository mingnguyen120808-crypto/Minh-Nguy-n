"""Widget xem trước video và kéo-thả khoanh vùng che phụ đề gốc / che logo cố định."""

from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget


class RegionCanvas(QWidget):
    """Canvas vẽ frame video RGB và cho phép kéo/resize vùng che sub gốc & vùng che logo cố định."""

    region_changed = Signal()

    HANDLE_SIZE = 12

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(480, 270)
        self.setMouseTracking(True)
        self._pixmap: Optional[QPixmap] = None
        self._vid_w = 1920
        self._vid_h = 1080
        self._display_rect = QRectF()

        self.mode = "sub"  # "sub" | "logo" | "vi_preview"
        self.sub_region: list[float] = [0.10, 0.80, 0.80, 0.13]  # [nx, ny, nw, nh]
        self.logo_regions: list[list[float]] = []
        self.selected_logo_idx: int = -1
        self.show_vi_preview = True
        self.vi_preview_text = "Mẫu phụ đề tiếng Việt"

        self._drag_kind: Optional[str] = None  # "move" | "resize_br" | "new"
        self._drag_target: Optional[str] = None  # "sub" | "logo"
        self._drag_start = QPointF()
        self._drag_orig_rect: list[float] = []

    def set_frame_rgb(self, frame_rgb: Optional[np.ndarray]) -> None:
        if frame_rgb is None or frame_rgb.size == 0:
            self._pixmap = None
            self.update()
            return
        h, w, ch = frame_rgb.shape
        self._vid_w, self._vid_h = w, h
        bytes_per_line = ch * w
        qimg = QImage(frame_rgb.data, w, h, bytes_per_line, QImage.Format_RGB888).copy()
        self._pixmap = QPixmap.fromImage(qimg)
        self.update()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.update()

    def _compute_display_rect(self) -> QRectF:
        cw, ch = self.width(), self.height()
        if cw <= 10 or ch <= 10:
            return QRectF()
        aspect = self._vid_w / max(1, self._vid_h)
        if cw / ch > aspect:
            dh = ch
            dw = dh * aspect
        else:
            dw = cw
            dh = dw / aspect
        dx = (cw - dw) / 2.0
        dy = (ch - dh) / 2.0
        return QRectF(dx, dy, dw, dh)

    def _norm_to_widget(self, rect: list[float]) -> QRectF:
        d = self._display_rect
        return QRectF(
            d.left() + rect[0] * d.width(),
            d.top() + rect[1] * d.height(),
            rect[2] * d.width(),
            rect[3] * d.height(),
        )

    def _clamp_norm(self, rect: list[float]) -> list[float]:
        nx, ny, nw, nh = rect
        nw = max(0.03, min(1.0, nw))
        nh = max(0.03, min(1.0, nh))
        nx = max(0.0, min(1.0 - nw, nx))
        ny = max(0.0, min(1.0 - nh, ny))
        return [round(nx, 4), round(ny, 4), round(nw, 4), round(nh, 4)]

    def get_sub_region_px(self) -> tuple[int, int, int, int]:
        x, y, w, h = self.sub_region
        return (
            int(round(x * self._vid_w)),
            int(round(y * self._vid_h)),
            int(round(w * self._vid_w)),
            int(round(h * self._vid_h)),
        )

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0d0a14"))

        self._display_rect = self._compute_display_rect()
        if self._pixmap is not None and not self._display_rect.isEmpty():
            painter.drawPixmap(self._display_rect.toRect(), self._pixmap)
        else:
            painter.setPen(QColor("#8e83aa"))
            painter.drawRect(self._display_rect)
            painter.drawText(
                self.rect(), Qt.AlignCenter, "Chọn video để xem trước & kéo-thả khoanh vùng"
            )
            return

        # Draw fixed logo blur boxes (yellow)
        for i, lrect in enumerate(self.logo_regions):
            wr = self._norm_to_widget(lrect)
            is_sel = self.mode == "logo" and i == self.selected_logo_idx
            painter.fillRect(wr, QColor(250, 204, 21, 55 if is_sel else 35))
            pen = QPen(QColor("#facc15"), 2.5 if is_sel else 1.5, Qt.SolidLine if is_sel else Qt.DashLine)
            painter.setPen(pen)
            painter.drawRect(wr)
            if is_sel:
                self._draw_handle(painter, wr, QColor("#facc15"))
            painter.setPen(QColor("#fde047"))
            painter.drawText(wr.adjusted(4, 2, -2, -2), Qt.AlignTop | Qt.AlignLeft, f"Logo {i + 1}")

        # Draw original subtitle blur box (orange)
        sr = self._norm_to_widget(self.sub_region)
        is_sub_active = self.mode == "sub"
        painter.fillRect(sr, QColor(251, 146, 60, 55 if is_sub_active else 30))
        painter.setPen(QPen(QColor("#fb923c"), 2.5 if is_sub_active else 1.5))
        painter.drawRect(sr)
        if is_sub_active:
            self._draw_handle(painter, sr, QColor("#fb923c"))

        # Draw Vietnamese subtitle preview text inside bottom center
        if self.show_vi_preview:
            painter.setFont(QFont("Segoe UI", max(11, int(self._display_rect.height() * 0.042)), QFont.Bold))
            text_rect = sr if self.mode in ("sub", "vi_preview") else self._norm_to_widget(self.sub_region)
            painter.setPen(QColor(0, 0, 0, 200))
            painter.drawText(text_rect.translated(1.5, 1.5), Qt.AlignCenter, self.vi_preview_text)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(text_rect, Qt.AlignCenter, self.vi_preview_text)

    def _draw_handle(self, painter: QPainter, r: QRectF, color: QColor) -> None:
        hs = self.HANDLE_SIZE
        hr = QRectF(r.right() - hs / 2, r.bottom() - hs / 2, hs, hs)
        painter.fillRect(hr, color)

    def _hit_test_rect(self, pt: QPointF, r: QRectF) -> Optional[str]:
        hs = self.HANDLE_SIZE + 4
        br = QRectF(r.right() - hs, r.bottom() - hs, hs * 1.6, hs * 1.6)
        if br.contains(pt):
            return "resize_br"
        if r.contains(pt):
            return "move"
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.LeftButton or self._pixmap is None or self._display_rect.isEmpty():
            return
        pt = event.position()
        if not self._display_rect.contains(pt):
            return

        if self.mode == "sub":
            hit = self._hit_test_rect(pt, self._norm_to_widget(self.sub_region))
            if hit:
                self._drag_kind = hit
                self._drag_target = "sub"
                self._drag_start = pt
                self._drag_orig_rect = list(self.sub_region)
                return
            # Start drawing a new subtitle region
            nx = (pt.x() - self._display_rect.left()) / self._display_rect.width()
            ny = (pt.y() - self._display_rect.top()) / self._display_rect.height()
            self.sub_region = self._clamp_norm([nx, ny, 0.04, 0.04])
            self._drag_kind = "new"
            self._drag_target = "sub"
            self._drag_start = pt
            self._drag_orig_rect = list(self.sub_region)
            self.region_changed.emit()
            self.update()
        elif self.mode == "logo":
            for i in range(len(self.logo_regions) - 1, -1, -1):
                hit = self._hit_test_rect(pt, self._norm_to_widget(self.logo_regions[i]))
                if hit:
                    self.selected_logo_idx = i
                    self._drag_kind = hit
                    self._drag_target = "logo"
                    self._drag_start = pt
                    self._drag_orig_rect = list(self.logo_regions[i])
                    self.region_changed.emit()
                    self.update()
                    return

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_kind is None or self._display_rect.isEmpty():
            return
        pt = event.position()
        dx = (pt.x() - self._drag_start.x()) / self._display_rect.width()
        dy = (pt.y() - self._drag_start.y()) / self._display_rect.height()

        orig = self._drag_orig_rect
        if self._drag_kind == "move":
            new_rect = self._clamp_norm([orig[0] + dx, orig[1] + dy, orig[2], orig[3]])
        else:
            new_rect = self._clamp_norm([orig[0], orig[1], orig[2] + dx, orig[3] + dy])

        if self._drag_target == "sub":
            self.sub_region = new_rect
        elif self._drag_target == "logo" and 0 <= self.selected_logo_idx < len(self.logo_regions):
            self.logo_regions[self.selected_logo_idx] = new_rect

        self.region_changed.emit()
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_kind = None
        self._drag_target = None
