#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
main.py — رابط کاربری گرافیکی حرفه‌ای برای موتور اسمس‌بمبر
==========================================================

تمام منطق از engine.py می‌آید؛ این فایل فقط نمایش، انتخاب و هماهنگی است.
هیچ الگوریتم ارسال/اعتبارسنجی/کش در اینجا دوباره پیاده‌سازی نشده.

اجرا:  python main.py
نیازمندی: PySide6  (pip install PySide6)
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Sequence

from PySide6.QtCore import QObject, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QGuiApplication, QIcon, QTextOption
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from engine import (
    DEFAULT_SERVICES_URL,
    DEFAULT_TEST_PHONE,
    Engine,
    EngineConfig,
    EngineError,
    InvalidPhoneError,
    ServiceFetchError,
    ServiceNotFoundError,
    ServiceEndpoint,
    normalize_phone,
)

APP_NAME = "اسمس‌بمبر پرو"
APP_VERSION = "1.0.0"
CONFIG_PATH = Path.home() / ".smsbomber" / "gui_config.json"
MAX_LOG_ROWS = 600


# --------------------------------------------------------------------------- #
# پیکربندی پایدار
# --------------------------------------------------------------------------- #
DEFAULT_SETTINGS: dict[str, Any] = {
    "services_url": DEFAULT_SERVICES_URL,
    "home_dir": str(Path.home() / ".smsbomber"),
    "cache_ttl": 1800,
    "fetch_timeout": 15.0,
    "concurrency": 12,
    "per_host_concurrency": 2,
    "timeout": 12.0,
    "connect_timeout": 6.0,
    "retries": 1,
    "backoff_base": 0.6,
    "backoff_max": 6.0,
    "delay_min": 0.0,
    "delay_max": 0.25,
    "stealth": 1,
    "session_requests": 25,
    "strict_body_check": True,
    "verify_tls": True,
    "user_agent": "",
    "proxies": [],
    "overrides": {},
    "test_phone": DEFAULT_TEST_PHONE,
}

_CONFIG_KEYS = tuple(DEFAULT_SETTINGS.keys())


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    data["proxies"] = []
    data["overrides"] = {}
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key in _CONFIG_KEYS:
                if key in raw:
                    data[key] = raw[key]
    except (OSError, json.JSONDecodeError):
        pass
    if not isinstance(data.get("proxies"), list):
        data["proxies"] = []
    if not isinstance(data.get("overrides"), dict):
        data["overrides"] = {}
    return data


def save_settings(data: dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)


def build_engine_config(data: dict[str, Any]) -> EngineConfig:
    cfg = EngineConfig()
    cfg.services_url = str(data.get("services_url") or DEFAULT_SERVICES_URL)
    cfg.home_dir = Path(str(data.get("home_dir") or Path.home() / ".smsbomber")).expanduser()
    cfg.cache_ttl = int(data.get("cache_ttl", 1800))
    cfg.fetch_timeout = float(data.get("fetch_timeout", 15.0))
    cfg.concurrency = int(data.get("concurrency", 12))
    cfg.per_host_concurrency = int(data.get("per_host_concurrency", 2))
    cfg.timeout = float(data.get("timeout", 12.0))
    cfg.connect_timeout = float(data.get("connect_timeout", 6.0))
    cfg.retries = int(data.get("retries", 1))
    cfg.backoff_base = float(data.get("backoff_base", 0.6))
    cfg.backoff_max = float(data.get("backoff_max", 6.0))
    cfg.delay_min = float(data.get("delay_min", 0.0))
    cfg.delay_max = float(data.get("delay_max", 0.25))
    cfg.stealth = int(data.get("stealth", 1))
    cfg.session_requests = int(data.get("session_requests", 25))
    cfg.strict_body_check = bool(data.get("strict_body_check", True))
    cfg.verify_tls = bool(data.get("verify_tls", True))
    ua = str(data.get("user_agent") or "").strip()
    cfg.user_agent = ua or None
    proxies = [str(p).strip() for p in data.get("proxies", []) if str(p).strip()]
    cfg.proxies = tuple(proxies)
    return cfg


# --------------------------------------------------------------------------- #
# کمکی‌ها
# --------------------------------------------------------------------------- #
def describe_error(exc: BaseException) -> str:
    if isinstance(exc, InvalidPhoneError):
        return f"شمارهٔ موبایل نامعتبر است — {exc}"
    if isinstance(exc, ServiceFetchError):
        return f"دریافت فهرست سرویس‌ها ناموفق بود — {exc}"
    if isinstance(exc, ServiceNotFoundError):
        return f"سرویس مورد نظر یافت نشد — {exc}"
    if isinstance(exc, EngineError):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


def now_text() -> str:
    return datetime.now().strftime("%H:%M:%S")


def make_table(headers: Sequence[str], stretch_column: int = 0) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(list(headers))
    table.verticalHeader().setVisible(False)
    table.setAlternatingRowColors(True)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setWordWrap(False)
    table.setShowGrid(False)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setStretchLastSection(False)
    for i in range(len(headers)):
        header.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
    if 0 <= stretch_column < len(headers):
        header.setSectionResizeMode(stretch_column, QHeaderView.ResizeMode.Stretch)
    return table


def append_row(table: QTableWidget, values: Sequence[Any], ok: bool | None = None) -> None:
    if table.rowCount() >= MAX_LOG_ROWS:
        table.removeRow(0)
    row = table.rowCount()
    table.insertRow(row)
    for col, value in enumerate(values):
        item = QTableWidgetItem("" if value is None else str(value))
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if ok is not None and col == len(values) - 1:
            item.setForeground(QColor("#43d39e" if ok else "#ff5c7c"))
        table.setItem(row, col, item)
    table.scrollToBottom()


def card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 16)
    layout.setSpacing(10)
    if title:
        label = QLabel(title)
        label.setObjectName("cardTitle")
        layout.addWidget(label)
    return frame, layout


class Banner(QFrame):
    """نوار پیام خطا/اطلاع در بالای صفحه."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("banner")
        self.setVisible(False)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        self._label = QLabel("")
        self._label.setWordWrap(True)
        self._label.setObjectName("bannerText")
        layout.addWidget(self._label, 1)
        close = QPushButton("×")
        close.setObjectName("bannerClose")
        close.setFixedSize(24, 24)
        close.clicked.connect(self.hide)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)

    def show_message(self, text: str, kind: str = "error") -> None:
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self._label.setText(text)
        self.setVisible(True)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "") -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        layout.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        layout.addWidget(title_label)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("pageSubtitle")
            sub.setWordWrap(True)
            layout.addWidget(sub)


# --------------------------------------------------------------------------- #
# کارگرهای پس‌زمینه
# --------------------------------------------------------------------------- #
class EventBridge(QObject):
    event = Signal(str, dict)


class TaskWorker(QThread):
    """اجرای یک فراخوانی دلخواه موتور در پس‌زمینه."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:  # noqa: D401
        try:
            self.succeeded.emit(self._fn(*self._args, **self._kwargs))
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(describe_error(exc))


class SendWorker(QThread):
    """اجرای engine.send با گزارش پیشرفت."""

    progress = Signal(int, int, object)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, engine: Engine, phone: str, options: dict[str, Any]) -> None:
        super().__init__()
        self._engine = engine
        self._phone = phone
        self._options = options

    def run(self) -> None:
        try:
            report = self._engine.send(
                self._phone,
                progress=lambda done, total, res: self.progress.emit(done, total, res),
                **self._options,
            )
            self.succeeded.emit(report)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(describe_error(exc))


class BulkWorker(QThread):
    """ارسال به چند شماره با فراخوانی‌های engine.send."""

    phone_started = Signal(int, int, str)
    phone_done = Signal(str, object)
    failed = Signal(str)

    def __init__(self, engine: Engine, phones: Sequence[str], options: dict[str, Any]) -> None:
        super().__init__()
        self._engine = engine
        self._phones = list(phones)
        self._options = options

    def run(self) -> None:
        total = len(self._phones)
        for index, phone in enumerate(self._phones, start=1):
            if self.isInterruptionRequested():
                break
            self.phone_started.emit(index, total, phone)
            try:
                report = self._engine.send(phone, **self._options)
                self.phone_done.emit(phone, report)
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(f"{phone}: {describe_error(exc)}")


class TestWorker(QThread):
    """اجرای engine.test_services با گزارش پیشرفت."""

    progress = Signal(int, int, object)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, engine: Engine, options: dict[str, Any]) -> None:
        super().__init__()
        self._engine = engine
        self._options = options

    def run(self) -> None:
        try:
            results = self._engine.test_services(
                progress=lambda done, total, res: self.progress.emit(done, total, res),
                **self._options,
            )
            self.succeeded.emit(results)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(describe_error(exc))


# --------------------------------------------------------------------------- #
# صفحهٔ داشبورد
# --------------------------------------------------------------------------- #
class DashboardPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self._workers: list[QThread] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 24)
        outer.setSpacing(14)

        header = QHBoxLayout()
        header.addWidget(PageHeader("داشبورد", "نمای کلی وضعیت سرویس‌ها و عملکرد ارسال‌ها"), 1)
        self.refresh_btn = QPushButton("به‌روزرسانی")
        self.refresh_btn.setObjectName("primary")
        self.refresh_btn.clicked.connect(self.refresh)
        header.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignTop)
        outer.addLayout(header)

        self.banner = Banner()
        outer.addWidget(self.banner)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(14)

        grid = QGridLayout()
        grid.setSpacing(12)
        self._stats: dict[str, QLabel] = {}
        cards = [
            ("total", "کل سرویس‌ها", "#6c8cff"),
            ("sms", "سرویس پیامکی", "#43d39e"),
            ("call", "سرویس تماس", "#f6b73c"),
            ("verified", "تأییدشده", "#9d8cff"),
            ("sends", "کل ارسال‌ها", "#6c8cff"),
            ("ok", "ارسال موفق", "#43d39e"),
            ("fail", "ارسال ناموفق", "#ff5c7c"),
            ("rate", "نرخ موفقیت", "#f6b73c"),
        ]
        for index, (key, title, color) in enumerate(cards):
            frame = QFrame()
            frame.setObjectName("statCard")
            frame.setProperty("accent", color)
            box = QVBoxLayout(frame)
            box.setContentsMargins(16, 14, 16, 14)
            box.setSpacing(4)
            value = QLabel("—")
            value.setObjectName("statValue")
            value.setStyleSheet(f"color:{color};")
            caption = QLabel(title)
            caption.setObjectName("statCaption")
            box.addWidget(value)
            box.addWidget(caption)
            self._stats[key] = value
            grid.addWidget(frame, index // 4, index % 4)
        body_layout.addLayout(grid)

        meta_card, meta_layout = card("اطلاعات مخزن سرویس‌ها")
        self.meta_label = QLabel("در حال بارگذاری…")
        self.meta_label.setObjectName("mono")
        self.meta_label.setWordWrap(True)
        meta_layout.addWidget(self.meta_label)
        body_layout.addWidget(meta_card)

        recent_card, recent_layout = card("آخرین ارسال‌ها")
        self.recent_table = make_table(
            ["زمان", "شماره", "سرویس", "نوع", "وضعیت", "تأخیر"], stretch_column=2
        )
        self.recent_table.setMinimumHeight(220)
        recent_layout.addWidget(self.recent_table)
        body_layout.addWidget(recent_card)

        worst_card, worst_layout = card("سرویس‌های پرخطا")
        self.worst_table = make_table(["سرویس", "تعداد خطا"], stretch_column=0)
        self.worst_table.setMinimumHeight(160)
        worst_layout.addWidget(self.worst_table)
        body_layout.addWidget(worst_card)

        body_layout.addStretch(1)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

    # ------------------------------------------------------------------ #
    def refresh(self) -> None:
        self.banner.hide()
        self.refresh_btn.setEnabled(False)
        self.window.set_busy(True, "در حال دریافت فهرست سرویس‌ها…")

        worker = TaskWorker(self.window.engine.refresh_services, True)
        worker.succeeded.connect(self._on_fetched)
        worker.failed.connect(self._on_fetch_failed)
        worker.finished.connect(lambda: self.refresh_btn.setEnabled(True))
        self._workers.append(worker)
        worker.start()

    def _on_fetched(self, count: object) -> None:
        self.window.set_busy(False, f"{count} سرویس بارگذاری شد")
        self.window.update_status()
        self.reload()

    def _on_fetch_failed(self, message: str) -> None:
        self.window.set_busy(False, "دریافت سرویس‌ها ناموفق بود")
        self.banner.show_message(message)
        self.reload()

    def reload(self) -> None:
        engine = self.window.engine
        try:
            total = engine.count(include_disabled=True)
            sms = engine.count(type="sms", include_disabled=True)
            call = engine.count(type="call", include_disabled=True)
            verified = len(
                engine.services(include_disabled=True, include_legacy=True, verified_only=True)
            )
            stats = engine.stats()
        except EngineError as exc:
            self.banner.show_message(describe_error(exc))
            return

        self._stats["total"].setText(str(total))
        self._stats["sms"].setText(str(sms))
        self._stats["call"].setText(str(call))
        self._stats["verified"].setText(str(verified))
        self._stats["sends"].setText(str(stats["total"]))
        self._stats["ok"].setText(str(stats["ok"]))
        self._stats["fail"].setText(str(stats["failed"]))
        self._stats["rate"].setText(f"{stats['success_rate']}%")

        meta = engine.meta()
        error = engine.last_fetch_error()
        lines = [
            f"نسخهٔ مخزن: {meta.get('version', '—')}",
            f"تاریخ تولید: {meta.get('generated', '—')}",
            f"منبع: {self.window.settings.get('services_url', '—')}",
            f"سرویس‌های ردشده: {len(engine.rejected_services())}",
            f"آخرین خطای دریافت: {error or 'ندارد'}",
        ]
        self.meta_label.setText("\n".join(lines))

        self.recent_table.setRowCount(0)
        for row in engine.history(limit=60):
            stamp = datetime.fromtimestamp(row["ts"]).strftime("%m-%d %H:%M:%S")
            append_row(
                self.recent_table,
                [
                    stamp,
                    row["phone"],
                    row["service_name"],
                    "پیامک" if row["type"] == "sms" else "تماس",
                    "موفق" if row["ok"] else "ناموفق",
                    f"{row['latency_ms']} ms",
                ],
                ok=bool(row["ok"]),
            )

        self.worst_table.setRowCount(0)
        for row in stats.get("worst_services", []):
            append_row(self.worst_table, [row["service_name"], row["fails"]], ok=False)


# --------------------------------------------------------------------------- #
# صفحهٔ شروع حمله
# --------------------------------------------------------------------------- #
class AttackPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self._worker: SendWorker | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 24)
        outer.setSpacing(12)
        outer.addWidget(PageHeader("شروع حمله", "ارسال انبوه به همهٔ سرویس‌های انتخاب‌شده با کنترل کامل"))

        self.banner = Banner()
        outer.addWidget(self.banner)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

        # ------------------------- ستون تنظیمات ------------------------- #
        controls_scroll = QScrollArea()
        controls_scroll.setWidgetResizable(True)
        controls_scroll.setFrameShape(QFrame.Shape.NoFrame)
        controls_scroll.setMaximumWidth(400)
        controls_host = QWidget()
        controls = QVBoxLayout(controls_host)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(12)

        phone_card, phone_layout = card("شمارهٔ هدف")
        self.phone_input = QLineEdit()
        self.phone_input.setPlaceholderText("09121234567")
        self.phone_input.setObjectName("phoneInput")
        self.phone_input.textChanged.connect(self._preview_phone)
        phone_layout.addWidget(self.phone_input)
        self.phone_preview = QLabel("—")
        self.phone_preview.setObjectName("hint")
        phone_layout.addWidget(self.phone_preview)
        controls.addWidget(phone_card)

        type_card, type_layout = card("نوع عملیات")
        self.chk_sms = QCheckBox("پیامک")
        self.chk_sms.setChecked(True)
        self.chk_call = QCheckBox("تماس")
        self.chk_call.setChecked(True)
        type_layout.addWidget(self.chk_sms)
        type_layout.addWidget(self.chk_call)
        controls.addWidget(type_card)

        scope_card, scope_layout = card("دامنهٔ حمله")
        scope_layout.addWidget(QLabel("دسته‌بندی"))
        self.category_combo = QComboBox()
        scope_layout.addWidget(self.category_combo)
        self.max_services = QSpinBox()
        self.max_services.setRange(0, 500)
        self.max_services.setSpecialValueText("بدون محدودیت")
        scope_layout.addWidget(QLabel("حداکثر سرویس در هر دور"))
        scope_layout.addWidget(self.max_services)
        self.rounds = QSpinBox()
        self.rounds.setRange(1, 50)
        scope_layout.addWidget(QLabel("تعداد دور"))
        scope_layout.addWidget(self.rounds)
        self.chk_shuffle = QCheckBox("ترتیب تصادفی")
        self.chk_shuffle.setChecked(True)
        self.chk_legacy = QCheckBox("شامل سرویس‌های قدیمی")
        self.chk_disabled = QCheckBox("شامل سرویس‌های غیرفعال")
        self.chk_verified = QCheckBox("فقط سرویس‌های تأییدشده")
        for widget in (self.chk_shuffle, self.chk_legacy, self.chk_disabled, self.chk_verified):
            scope_layout.addWidget(widget)
        controls.addWidget(scope_card)

        perf_card, perf_layout = card("عملکرد")
        self.concurrency = QSpinBox()
        self.concurrency.setRange(1, 64)
        self.concurrency.setValue(12)
        perf_layout.addWidget(QLabel("هم‌زمانی کل"))
        perf_layout.addWidget(self.concurrency)
        self.per_host = QSpinBox()
        self.per_host.setRange(1, 8)
        self.per_host.setValue(2)
        perf_layout.addWidget(QLabel("هم‌زمانی هر دامنه"))
        perf_layout.addWidget(self.per_host)
        delay_row = QHBoxLayout()
        self.delay_min = QDoubleSpinBox()
        self.delay_min.setRange(0.0, 5.0)
        self.delay_min.setSingleStep(0.05)
        self.delay_min.setDecimals(2)
        self.delay_max = QDoubleSpinBox()
        self.delay_max.setRange(0.0, 5.0)
        self.delay_max.setSingleStep(0.05)
        self.delay_max.setDecimals(2)
        self.delay_max.setValue(0.25)
        delay_row.addWidget(self.delay_min)
        delay_row.addWidget(QLabel("تا"))
        delay_row.addWidget(self.delay_max)
        perf_layout.addWidget(QLabel("تأخیر تصادفی (ثانیه)"))
        perf_layout.addLayout(delay_row)
        controls.addWidget(perf_card)

        controls.addStretch(1)
        controls_scroll.setWidget(controls_host)
        splitter.addWidget(controls_scroll)

        # ------------------------- ستون نتایج ------------------------- #
        result_card, result_layout = card("گزارش زنده")
        summary_row = QHBoxLayout()
        self.summary_label = QLabel("آماده")
        self.summary_label.setObjectName("summary")
        summary_row.addWidget(self.summary_label, 1)
        self.start_btn = QPushButton("شروع حمله")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("توقف")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        summary_row.addWidget(self.start_btn)
        summary_row.addWidget(self.stop_btn)
        result_layout.addLayout(summary_row)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        result_layout.addWidget(self.progress)

        self.table = make_table(
            ["زمان", "سرویس", "نوع", "کد", "تأخیر", "پیام"], stretch_column=1
        )
        result_layout.addWidget(self.table, 1)
        splitter.addWidget(result_card)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([380, 700])

    # ------------------------------------------------------------------ #
    def reload(self) -> None:
        self.category_combo.blockSignals(True)
        current = self.category_combo.currentData()
        self.category_combo.clear()
        self.category_combo.addItem("همهٔ دسته‌ها", None)
        try:
            for row in self.window.engine.categories():
                self.category_combo.addItem(
                    f"{row['category']} ({row['total']})", row["category"]
                )
        except EngineError:
            pass
        if current is not None:
            index = self.category_combo.findData(current)
            if index >= 0:
                self.category_combo.setCurrentIndex(index)
        self.category_combo.blockSignals(False)

    def _preview_phone(self, text: str) -> None:
        text = text.strip()
        if not text:
            self.phone_preview.setText("—")
            return
        try:
            self.phone_preview.setText(f"استاندارد: {normalize_phone(text)}")
        except InvalidPhoneError:
            self.phone_preview.setText("شماره نامعتبر است")

    def _selected_types(self) -> list[str]:
        types = []
        if self.chk_sms.isChecked():
            types.append("sms")
        if self.chk_call.isChecked():
            types.append("call")
        return types

    def start(self) -> None:
        self.banner.hide()
        phone = self.phone_input.text().strip()
        if not phone:
            self.banner.show_message("شمارهٔ هدف را وارد کنید.")
            return
        try:
            normalize_phone(phone)
        except InvalidPhoneError as exc:
            self.banner.show_message(describe_error(exc))
            return

        types = self._selected_types()
        if not types:
            self.banner.show_message("حداقل یک نوع عملیات را انتخاب کنید.")
            return
        if self.delay_max.value() < self.delay_min.value():
            self.banner.show_message("حداکثر تأخیر نباید کمتر از حداقل باشد.")
            return

        category = self.category_combo.currentData()
        ids = [
            s.id
            for s in self.window.effective_services(
                type=None,
                category=category,
                include_legacy=self.chk_legacy.isChecked(),
                include_disabled=self.chk_disabled.isChecked(),
                verified_only=self.chk_verified.isChecked(),
            )
            if s.type in types
        ]
        if not ids:
            self.banner.show_message("با این فیلترها سرویسی انتخاب نشد.")
            return

        options: dict[str, Any] = {
            "service_ids": ids,
            "types": types,
            "rounds": self.rounds.value(),
            "shuffle": self.chk_shuffle.isChecked(),
            "concurrency": self.concurrency.value(),
            "delay": (self.delay_min.value(), self.delay_max.value()),
        }
        max_services = self.max_services.value()
        if max_services:
            options["max_services"] = max_services

        total = len(ids) * self.rounds.value()
        if max_services:
            total = min(total, max_services * self.rounds.value())

        self.table.setRowCount(0)
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(0)
        self.summary_label.setText(f"در حال ارسال به {total} هدف…")
        self._set_running(True)

        self._worker = SendWorker(self.window.engine, phone, options)
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def stop(self) -> None:
        self.window.engine.cancel()
        self.stop_btn.setEnabled(False)
        self.summary_label.setText("در حال توقف…")

    def _set_running(self, running: bool) -> None:
        self.start_btn.setEnabled(not running)
        self.stop_btn.setEnabled(running)

    def _on_progress(self, done: int, total: int, result: object) -> None:
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self.summary_label.setText(f"{done} از {total}")
        r = result  # SendResult
        append_row(
            self.table,
            [
                now_text(),
                getattr(r, "service_name", "?"),
                "پیامک" if getattr(r, "type", "") == "sms" else "تماس",
                getattr(r, "status", None) or "—",
                f"{getattr(r, 'latency_ms', 0)} ms",
                getattr(r, "error", None) or "موفق",
            ],
            ok=bool(getattr(r, "ok", False)),
        )

    def _on_done(self, report: object) -> None:
        self._set_running(False)
        self.summary_label.setText(
            f"پایان — موفق {getattr(report, 'ok_count', 0)} از {getattr(report, 'total', 0)}"
            f" ({getattr(report, 'success_rate', 0)}%)"
        )
        if getattr(report, "cancelled", False):
            self.banner.show_message("عملیات توسط کاربر متوقف شد.", "info")

    def _on_failed(self, message: str) -> None:
        self._set_running(False)
        self.summary_label.setText("ناموفق")
        self.banner.show_message(message)


# --------------------------------------------------------------------------- #
# صفحهٔ ارسال پیامک یا تماس (چند شماره)
# --------------------------------------------------------------------------- #
class SendPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self._worker: BulkWorker | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 24)
        outer.setSpacing(12)
        outer.addWidget(
            PageHeader("ارسال پیامک یا تماس", "ارسال سریع به چند شماره با انتخاب دستهٔ سرویس")
        )

        self.banner = Banner()
        outer.addWidget(self.banner)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

        left_host = QWidget()
        left = QVBoxLayout(left_host)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(12)

        phones_card, phones_layout = card("شماره‌ها")
        self.phones = QPlainTextEdit()
        self.phones.setPlaceholderText("هر شماره در یک خط…")
        self.phones.setMinimumHeight(160)
        phones_layout.addWidget(self.phones)
        left.addWidget(phones_card, 1)

        options_card, options_layout = card("تنظیمات")
        self.mode = QComboBox()
        self.mode.addItem("پیامک", "sms")
        self.mode.addItem("تماس", "call")
        options_layout.addWidget(QLabel("نوع"))
        options_layout.addWidget(self.mode)

        self.send_category = QComboBox()
        options_layout.addWidget(QLabel("دستهٔ سرویس"))
        options_layout.addWidget(self.send_category)

        self.chk_healthy = QCheckBox("فقط سرویس‌های تست‌شده و سالم")
        options_layout.addWidget(self.chk_healthy)

        self.send_concurrency = QSpinBox()
        self.send_concurrency.setRange(1, 16)
        options_layout.addWidget(QLabel("هم‌زمانی شماره‌ها"))
        options_layout.addWidget(self.send_concurrency)

        self.chk_legacy_send = QCheckBox("شامل سرویس‌های قدیمی")
        options_layout.addWidget(self.chk_legacy_send)

        buttons = QHBoxLayout()
        self.send_btn = QPushButton("ارسال")
        self.send_btn.setObjectName("primary")
        self.send_btn.clicked.connect(self.start)
        self.cancel_btn = QPushButton("توقف")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.stop)
        buttons.addWidget(self.send_btn)
        buttons.addWidget(self.cancel_btn)
        options_layout.addLayout(buttons)
        left.addWidget(options_card)

        splitter.addWidget(left_host)

        result_card, result_layout = card("نتیجه به تفکیک شماره")
        self.status_label = QLabel("آماده")
        self.status_label.setObjectName("summary")
        result_layout.addWidget(self.status_label)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        result_layout.addWidget(self.progress)
        self.table = make_table(
            ["شماره", "کل", "موفق", "ناموفق", "نرخ", "وضعیت"], stretch_column=0
        )
        result_layout.addWidget(self.table, 1)
        splitter.addWidget(result_card)
        splitter.setSizes([380, 700])

    def reload(self) -> None:
        self.send_category.clear()
        self.send_category.addItem("همهٔ دسته‌ها", None)
        try:
            for row in self.window.engine.categories():
                self.send_category.addItem(f"{row['category']} ({row['total']})", row["category"])
        except EngineError:
            pass

    def start(self) -> None:
        self.banner.hide()
        raw_lines = [line.strip() for line in self.phones.toPlainText().splitlines() if line.strip()]
        if not raw_lines:
            self.banner.show_message("حداقل یک شماره وارد کنید.")
            return

        phones: list[str] = []
        invalid: list[str] = []
        for line in raw_lines:
            try:
                phones.append(normalize_phone(line))
            except InvalidPhoneError:
                invalid.append(line)
        if not phones:
            self.banner.show_message("هیچ شمارهٔ معتبری وارد نشده است.")
            return
        phones = list(dict.fromkeys(phones))
        if invalid:
            self.banner.show_message(
                f"{len(invalid)} شماره نامعتبر نادیده گرفته شد: {', '.join(invalid[:5])}",
                "info",
            )

        stype = self.mode.currentData()
        category = self.send_category.currentData()

        if self.chk_healthy.isChecked():
            try:
                pool = self.window.engine.healthy_services(type=stype, min_success_rate=0.5)
            except EngineError as exc:
                self.banner.show_message(describe_error(exc))
                return
        else:
            pool = self.window.effective_services(
                type=stype,
                category=category,
                include_legacy=self.chk_legacy_send.isChecked(),
            )
        ids = [s.id for s in pool]
        if not ids:
            self.banner.show_message("سرویسی با این فیلترها موجود نیست.")
            return

        self.table.setRowCount(0)
        self.progress.setRange(0, len(phones))
        self.progress.setValue(0)
        self.status_label.setText("در حال ارسال…")
        self.send_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)

        options: dict[str, Any] = {"service_ids": ids, "types": [stype]}
        self._worker = BulkWorker(self.window.engine, phones, options)
        self._worker.phone_started.connect(self._on_phone_started)
        self._worker.phone_done.connect(self._on_phone_done)
        self._worker.failed.connect(self._on_phone_failed)
        self._worker.finished.connect(self._on_finished)
        self._worker.start()

    def stop(self) -> None:
        self.window.engine.cancel()
        if self._worker is not None:
            self._worker.requestInterruption()
        self.cancel_btn.setEnabled(False)
        self.status_label.setText("در حال توقف…")

    def _on_phone_started(self, index: int, total: int, phone: str) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(index - 1)
        self.status_label.setText(f"شماره {index} از {total} — {phone}")

    def _on_phone_done(self, phone: str, report: object) -> None:
        self.progress.setValue(self.progress.value() + 1)
        append_row(
            self.table,
            [
                phone,
                getattr(report, "total", 0),
                getattr(report, "ok_count", 0),
                getattr(report, "fail_count", 0),
                f"{getattr(report, 'success_rate', 0)}%",
                "تکمیل",
            ],
            ok=getattr(report, "ok_count", 0) > 0,
        )

    def _on_phone_failed(self, message: str) -> None:
        self.banner.show_message(message)

    def _on_finished(self) -> None:
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.status_label.setText("پایان عملیات")
        self.progress.setValue(self.progress.maximum())


# --------------------------------------------------------------------------- #
# صفحهٔ تست سرویس‌ها
# --------------------------------------------------------------------------- #
class TestPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self._worker: TestWorker | None = None
        self._healthy: list[str] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 24)
        outer.setSpacing(12)
        outer.addWidget(
            PageHeader("تست سرویس‌ها", "سلامت سرویس‌ها را پیش از حمله بسنجید")
        )

        self.banner = Banner()
        outer.addWidget(self.banner)

        form_card, form_layout = card("پارامترهای تست")
        row1 = QHBoxLayout()
        self.phone = QLineEdit(self.window.settings.get("test_phone", DEFAULT_TEST_PHONE))
        self.phone.setObjectName("phoneInput")
        row1.addWidget(QLabel("شمارهٔ تست"))
        row1.addWidget(self.phone, 1)
        form_layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.type_combo = QComboBox()
        self.type_combo.addItem("پیامک", "sms")
        self.type_combo.addItem("تماس", "call")
        row2.addWidget(QLabel("نوع"))
        row2.addWidget(self.type_combo)
        self.limit = QSpinBox()
        self.limit.setRange(0, 500)
        self.limit.setSpecialValueText("همه")
        row2.addWidget(QLabel("محدودیت تعداد"))
        row2.addWidget(self.limit)
        self.test_concurrency = QSpinBox()
        self.test_concurrency.setRange(1, 32)
        self.test_concurrency.setValue(6)
        row2.addWidget(QLabel("هم‌زمانی"))
        row2.addWidget(self.test_concurrency)
        row2.addStretch(1)
        self.start_btn = QPushButton("شروع تست")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("توقف")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self.stop)
        self.copy_btn = QPushButton("کپی سرویس‌های سالم")
        self.copy_btn.clicked.connect(self.copy_healthy)
        row2.addWidget(self.start_btn)
        row2.addWidget(self.stop_btn)
        row2.addWidget(self.copy_btn)
        form_layout.addLayout(row2)
        outer.addWidget(form_card)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        outer.addWidget(self.progress)

        self.summary = QLabel("آماده")
        self.summary.setObjectName("summary")
        outer.addWidget(self.summary)

        self.table = make_table(["سرویس", "نوع", "نتیجه", "کد", "تأخیر", "پیام"], stretch_column=0)
        outer.addWidget(self.table, 1)

    def start(self) -> None:
        self.banner.hide()
        try:
            normalize_phone(self.phone.text())
        except InvalidPhoneError as exc:
            self.banner.show_message(describe_error(exc))
            return

        options: dict[str, Any] = {
            "phone": self.phone.text().strip(),
            "types": [self.type_combo.currentData()],
            "concurrency": self.test_concurrency.value(),
        }
        if self.limit.value():
            options["limit"] = self.limit.value()

        self.table.setRowCount(0)
        self._healthy = []
        self.progress.setRange(0, 0)
        self.summary.setText("در حال تست…")
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)

        self._worker = TestWorker(self.window.engine, options)
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def stop(self) -> None:
        self.window.engine.cancel()
        self.stop_btn.setEnabled(False)
        self.summary.setText("در حال توقف…")

    def _on_progress(self, done: int, total: int, result: object) -> None:
        if self.progress.maximum() != total:
            self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self.summary.setText(f"{done} از {total} — موفق: {len(self._healthy)}")
        ok = bool(getattr(result, "ok", False))
        if ok:
            self._healthy.append(getattr(result, "service_id", ""))
        append_row(
            self.table,
            [
                getattr(result, "service_name", "?"),
                "پیامک" if getattr(result, "type", "") == "sms" else "تماس",
                "موفق" if ok else "ناموفق",
                getattr(result, "status", None) or "—",
                f"{getattr(result, 'latency_ms', 0)} ms",
                getattr(result, "error", None) or "—",
            ],
            ok=ok,
        )

    def _on_done(self, results: object) -> None:
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress.setValue(self.progress.maximum())
        total = len(results) if hasattr(results, "__len__") else 0
        self.summary.setText(f"پایان — {len(self._healthy)} سرویس سالم از {total}")

    def _on_failed(self, message: str) -> None:
        self.start_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.progress.setValue(0)
        self.summary.setText("ناموفق")
        self.banner.show_message(message)

    def copy_healthy(self) -> None:
        if not self._healthy:
            self.banner.show_message("فهرست سرویس‌های سالم خالی است.", "info")
            return
        QGuiApplication.clipboard().setText("\n".join(self._healthy))
        self.banner.show_message(f"{len(self._healthy)} شناسه کپی شد.", "info")


# --------------------------------------------------------------------------- #
# صفحهٔ مدیریت سرویس‌ها
# --------------------------------------------------------------------------- #
class ServicesPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self._rows: list[ServiceEndpoint] = []
        self._worker: TaskWorker | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 24)
        outer.setSpacing(12)
        outer.addWidget(
            PageHeader("مدیریت سرویس‌ها", "مرور، جست‌وجو، تست و فعال/غیرفعال‌سازی محلی سرویس‌ها")
        )

        self.banner = Banner()
        outer.addWidget(self.banner)

        filters_card, filters = card()
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("جست‌وجو در نام، شناسه یا دامنه…")
        self.search.textChanged.connect(self.apply_filters)
        row.addWidget(self.search, 1)
        self.type_filter = QComboBox()
        self.type_filter.addItem("همه", None)
        self.type_filter.addItem("پیامک", "sms")
        self.type_filter.addItem("تماس", "call")
        self.type_filter.currentIndexChanged.connect(self.apply_filters)
        row.addWidget(self.type_filter)
        self.state_filter = QComboBox()
        self.state_filter.addItem("همه", "all")
        self.state_filter.addItem("فعال", "enabled")
        self.state_filter.addItem("غیرفعال محلی", "disabled")
        self.state_filter.addItem("قدیمی", "legacy")
        self.state_filter.currentIndexChanged.connect(self.apply_filters)
        row.addWidget(self.state_filter)
        filters.addLayout(row)
        outer.addWidget(filters_card)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        outer.addWidget(splitter, 1)

        self.table = make_table(["شناسه", "نام", "دسته", "نوع", "دامنه", "تأیید", "وضعیت"], 1)
        self.table.itemSelectionChanged.connect(self._show_details)
        splitter.addWidget(self.table)

        details_card, details_layout = card("جزئیات سرویس")
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setObjectName("mono")
        self.details.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        details_layout.addWidget(self.details, 1)
        actions = QHBoxLayout()
        self.test_btn = QPushButton("تست این سرویس")
        self.test_btn.clicked.connect(self.test_selected)
        self.toggle_btn = QPushButton("تغییر وضعیت")
        self.toggle_btn.clicked.connect(self.toggle_selected)
        self.copy_btn = QPushButton("کپی شناسه")
        self.copy_btn.clicked.connect(self.copy_selected)
        self.open_btn = QPushButton("بازکردن آدرس")
        self.open_btn.clicked.connect(self.open_selected)
        for btn in (self.test_btn, self.toggle_btn, self.copy_btn, self.open_btn):
            actions.addWidget(btn)
        details_layout.addLayout(actions)
        splitter.addWidget(details_card)
        splitter.setSizes([700, 380])

    # ------------------------------------------------------------------ #
    def reload(self) -> None:
        try:
            self._rows = self.window.engine.services(
                include_disabled=True, include_legacy=True
            )
        except EngineError as exc:
            self.banner.show_message(describe_error(exc))
            return
        self.apply_filters()

    def apply_filters(self) -> None:
        needle = self.search.text().strip().lower()
        stype = self.type_filter.currentData()
        state = self.state_filter.currentData()

        self.table.setRowCount(0)
        for svc in self._rows:
            if stype and svc.type != stype:
                continue
            enabled = self.window.is_enabled(svc)
            if state == "enabled" and not enabled:
                continue
            if state == "disabled" and enabled:
                continue
            if state == "legacy" and not svc.legacy:
                continue
            if needle and needle not in f"{svc.id} {svc.name} {svc.host} {svc.category}".lower():
                continue

            row = self.table.rowCount()
            self.table.insertRow(row)
            values = [
                svc.id,
                svc.name,
                svc.category,
                "پیامک" if svc.type == "sms" else "تماس",
                svc.host,
                "بله" if svc.verified else "خیر",
                "فعال" if enabled else "غیرفعال",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == 6:
                    item.setForeground(QColor("#43d39e" if enabled else "#ff5c7c"))
                item.setData(Qt.ItemDataRole.UserRole, svc.id)
                self.table.setItem(row, col, item)

    def _selected(self) -> ServiceEndpoint | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        sid = self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        for svc in self._rows:
            if svc.id == sid:
                return svc
        return None

    def _show_details(self) -> None:
        svc = self._selected()
        if svc is None:
            self.details.clear()
            return
        health = self.window.engine.health(svc.id)
        payload = svc.as_dict()
        payload["headers"] = dict(svc.headers)
        payload["params"] = dict(svc.params)
        payload["body"] = svc.body
        payload["form"] = dict(svc.form)
        payload["expect"] = sorted(svc.expect)
        payload["health"] = health or "بدون سابقه"
        self.details.setPlainText(json.dumps(payload, ensure_ascii=False, indent=2))

    def test_selected(self) -> None:
        svc = self._selected()
        if svc is None:
            self.banner.show_message("ابتدا یک سرویس انتخاب کنید.", "info")
            return
        phone = self.window.settings.get("test_phone", DEFAULT_TEST_PHONE)
        self.test_btn.setEnabled(False)
        self._worker = TaskWorker(self.window.engine.test_service, svc.id, phone)
        self._worker.succeeded.connect(lambda r: self._on_test_done(r))
        self._worker.failed.connect(lambda m: self.banner.show_message(m))
        self._worker.finished.connect(lambda: self.test_btn.setEnabled(True))
        self._worker.start()

    def _on_test_done(self, result: object) -> None:
        ok = bool(getattr(result, "ok", False))
        text = "موفق" if ok else f"ناموفق — {getattr(result, 'error', '')}"
        self.banner.show_message(f"{getattr(result, 'service_name', '')}: {text}", "info" if ok else "error")
        self._show_details()

    def toggle_selected(self) -> None:
        svc = self._selected()
        if svc is None:
            self.banner.show_message("ابتدا یک سرویس انتخاب کنید.", "info")
            return
        self.window.toggle_override(svc.id)
        self.apply_filters()

    def copy_selected(self) -> None:
        svc = self._selected()
        if svc is None:
            return
        QGuiApplication.clipboard().setText(svc.id)
        self.banner.show_message("شناسه کپی شد.", "info")

    def open_selected(self) -> None:
        svc = self._selected()
        if svc is None:
            return
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        QDesktopServices.openUrl(QUrl(svc.url))


# --------------------------------------------------------------------------- #
# صفحهٔ تنظیمات
# --------------------------------------------------------------------------- #
class SettingsPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 24)
        outer.setSpacing(12)
        outer.addWidget(PageHeader("تنظیمات", "پیکربندی موتور، شبکه و مخزن سرویس‌ها"))

        self.banner = Banner()
        outer.addWidget(self.banner)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        form = QVBoxLayout(host)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(12)

        source_card, source_layout = card("منبع سرویس‌ها")
        self.url_input = QLineEdit()
        source_layout.addWidget(QLabel("آدرس JSON"))
        source_layout.addWidget(self.url_input)
        home_row = QHBoxLayout()
        self.home_input = QLineEdit()
        browse = QPushButton("انتخاب…")
        browse.clicked.connect(self._browse_home)
        home_row.addWidget(self.home_input, 1)
        home_row.addWidget(browse)
        source_layout.addWidget(QLabel("پوشهٔ داده (کش و دیتابیس)"))
        source_layout.addLayout(home_row)
        self.cache_ttl = QSpinBox()
        self.cache_ttl.setRange(60, 86400)
        source_layout.addWidget(QLabel("مدت اعتبار کش (ثانیه)"))
        source_layout.addWidget(self.cache_ttl)
        form.addWidget(source_card)

        net_card, net_layout = card("شبکه")
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(2.0, 120.0)
        self.connect_timeout = QDoubleSpinBox()
        self.connect_timeout.setRange(1.0, 60.0)
        self.retries = QSpinBox()
        self.retries.setRange(0, 5)
        grid = QGridLayout()
        grid.addWidget(QLabel("تایم‌اوت کل (ثانیه)"), 0, 0)
        grid.addWidget(self.timeout, 0, 1)
        grid.addWidget(QLabel("تایم‌اوت اتصال (ثانیه)"), 1, 0)
        grid.addWidget(self.connect_timeout, 1, 1)
        grid.addWidget(QLabel("تعداد تلاش مجدد"), 2, 0)
        grid.addWidget(self.retries, 2, 1)
        net_layout.addLayout(grid)
        self.chk_tls = QCheckBox("بررسی گواهی TLS")
        self.chk_strict = QCheckBox("تشخیص خطا در بدنهٔ پاسخ")
        net_layout.addWidget(self.chk_tls)
        net_layout.addWidget(self.chk_strict)
        self.ua_input = QLineEdit()
        self.ua_input.setPlaceholderText("خالی = چرخش خودکار")
        net_layout.addWidget(QLabel("User-Agent سفارشی"))
        net_layout.addWidget(self.ua_input)
        self.proxies_input = QPlainTextEdit()
        self.proxies_input.setMaximumHeight(90)
        self.proxies_input.setPlaceholderText("اختیاری — هر پروکسی در یک خط")
        net_layout.addWidget(QLabel("پروکسی‌ها"))
        net_layout.addWidget(self.proxies_input)
        form.addWidget(net_card)

        perf_card, perf_layout = card("عملکرد و پنهان‌کاری")
        pgrid = QGridLayout()
        self.concurrency = QSpinBox()
        self.concurrency.setRange(1, 64)
        self.per_host = QSpinBox()
        self.per_host.setRange(1, 8)
        self.stealth = QComboBox()
        self.stealth.addItem("خام (بدون تغییر هدر)", 0)
        self.stealth.addItem("استاندارد", 1)
        self.stealth.addItem("تهاجمی (چرخش کامل UA)", 2)
        self.session_requests = QSpinBox()
        self.session_requests.setRange(1, 500)
        self.delay_min = QDoubleSpinBox()
        self.delay_min.setRange(0.0, 5.0)
        self.delay_min.setDecimals(2)
        self.delay_max = QDoubleSpinBox()
        self.delay_max.setRange(0.0, 5.0)
        self.delay_max.setDecimals(2)
        pgrid.addWidget(QLabel("هم‌زمانی کل"), 0, 0)
        pgrid.addWidget(self.concurrency, 0, 1)
        pgrid.addWidget(QLabel("هم‌زمانی هر دامنه"), 1, 0)
        pgrid.addWidget(self.per_host, 1, 1)
        pgrid.addWidget(QLabel("سطح پنهان‌کاری"), 2, 0)
        pgrid.addWidget(self.stealth, 2, 1)
        pgrid.addWidget(QLabel("چرخش کلاینت هر N درخواست"), 3, 0)
        pgrid.addWidget(self.session_requests, 3, 1)
        pgrid.addWidget(QLabel("حداقل تأخیر"), 4, 0)
        pgrid.addWidget(self.delay_min, 4, 1)
        pgrid.addWidget(QLabel("حداکثر تأخیر"), 5, 0)
        pgrid.addWidget(self.delay_max, 5, 1)
        perf_layout.addLayout(pgrid)
        form.addWidget(perf_card)

        actions_card, actions_layout = card("عملیات")
        row = QHBoxLayout()
        save_btn = QPushButton("ذخیره و اعمال")
        save_btn.setObjectName("primary")
        save_btn.clicked.connect(self.save)
        reset_btn = QPushButton("بازگردانی پیش‌فرض")
        reset_btn.clicked.connect(self.reset)
        refresh_btn = QPushButton("دریافت مجدد سرویس‌ها")
        refresh_btn.clicked.connect(self.refresh_services)
        row.addWidget(save_btn)
        row.addWidget(reset_btn)
        row.addWidget(refresh_btn)
        row.addStretch(1)
        actions_layout.addLayout(row)

        danger = QHBoxLayout()
        clear_history = QPushButton("پاک‌کردن تاریخچه")
        clear_history.setObjectName("danger")
        clear_history.clicked.connect(self.clear_history)
        danger.addWidget(clear_history)
        danger.addStretch(1)
        actions_layout.addLayout(danger)

        self.paths_label = QLabel("")
        self.paths_label.setObjectName("mono")
        actions_layout.addWidget(self.paths_label)
        form.addWidget(actions_card)

        form.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

    # ------------------------------------------------------------------ #
    def _browse_home(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "انتخاب پوشهٔ داده", self.home_input.text())
        if path:
            self.home_input.setText(path)

    def load(self) -> None:
        s = self.window.settings
        self.url_input.setText(str(s.get("services_url", "")))
        self.home_input.setText(str(s.get("home_dir", "")))
        self.cache_ttl.setValue(int(s.get("cache_ttl", 1800)))
        self.timeout.setValue(float(s.get("timeout", 12.0)))
        self.connect_timeout.setValue(float(s.get("connect_timeout", 6.0)))
        self.retries.setValue(int(s.get("retries", 1)))
        self.chk_tls.setChecked(bool(s.get("verify_tls", True)))
        self.chk_strict.setChecked(bool(s.get("strict_body_check", True)))
        self.ua_input.setText(str(s.get("user_agent", "")))
        self.proxies_input.setPlainText("\n".join(s.get("proxies", [])))
        self.concurrency.setValue(int(s.get("concurrency", 12)))
        self.per_host.setValue(int(s.get("per_host_concurrency", 2)))
        index = self.stealth.findData(int(s.get("stealth", 1)))
        self.stealth.setCurrentIndex(index if index >= 0 else 1)
        self.session_requests.setValue(int(s.get("session_requests", 25)))
        self.delay_min.setValue(float(s.get("delay_min", 0.0)))
        self.delay_max.setValue(float(s.get("delay_max", 0.25)))
        self.paths_label.setText(
            f"دیتابیس: {self.window.engine.config.db_file}\n"
            f"کش: {self.window.engine.config.cache_file}\n"
            f"نسخهٔ برنامه: {APP_VERSION}"
        )

    def save(self) -> None:
        self.banner.hide()
        if self.delay_max.value() < self.delay_min.value():
            self.banner.show_message("حداکثر تأخیر نباید کمتر از حداقل باشد.")
            return
        s = self.window.settings
        s["services_url"] = self.url_input.text().strip() or DEFAULT_SERVICES_URL
        s["home_dir"] = self.home_input.text().strip()
        s["cache_ttl"] = self.cache_ttl.value()
        s["timeout"] = self.timeout.value()
        s["connect_timeout"] = self.connect_timeout.value()
        s["retries"] = self.retries.value()
        s["verify_tls"] = self.chk_tls.isChecked()
        s["strict_body_check"] = self.chk_strict.isChecked()
        s["user_agent"] = self.ua_input.text().strip()
        s["proxies"] = [
            line.strip() for line in self.proxies_input.toPlainText().splitlines() if line.strip()
        ]
        s["concurrency"] = self.concurrency.value()
        s["per_host_concurrency"] = self.per_host.value()
        s["stealth"] = int(self.stealth.currentData())
        s["session_requests"] = self.session_requests.value()
        s["delay_min"] = self.delay_min.value()
        s["delay_max"] = self.delay_max.value()
        try:
            save_settings(s)
        except OSError as exc:
            self.banner.show_message(f"ذخیرهٔ تنظیمات ناموفق بود — {exc}")
            return
        self.window.rebuild_engine()
        self.load()
        self.banner.show_message("تنظیمات ذخیره و اعمال شد.", "info")

    def reset(self) -> None:
        if (
            QMessageBox.question(self, "بازگردانی", "همهٔ تنظیمات به پیش‌فرض برگردد؟")
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.window.settings.update(
            {k: v for k, v in DEFAULT_SETTINGS.items() if k not in ("overrides",)}
        )
        self.window.settings["proxies"] = []
        save_settings(self.window.settings)
        self.window.rebuild_engine()
        self.load()

    def refresh_services(self) -> None:
        self.window.dashboard.refresh()

    def clear_history(self) -> None:
        if (
            QMessageBox.question(self, "پاک‌کردن تاریخچه", "همهٔ تاریخچهٔ ارسال‌ها پاک شود؟")
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            engine = self.window.engine
            engine._db._conn.execute("DELETE FROM sends")  # noqa: SLF001
            engine._db._conn.execute("DELETE FROM service_health")  # noqa: SLF001
            engine._db._conn.commit()  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001
            self.banner.show_message(describe_error(exc))
            return
        self.banner.show_message("تاریخچه پاک شد.", "info")
        self.window.dashboard.reload()


# --------------------------------------------------------------------------- #
# پنجرهٔ اصلی
# --------------------------------------------------------------------------- #
class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.settings = load_settings()
        self._bridge = EventBridge()
        self._bridge.event.connect(self._on_engine_event)
        self.engine = Engine(build_engine_config(self.settings), on_event=self._bridge.event.emit)

        self.setWindowTitle(APP_NAME)
        self.resize(1280, 820)
        self.setMinimumSize(1040, 680)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ------------------------- نوار کناری ------------------------- #
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(232)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 20, 16, 20)
        side.setSpacing(6)

        brand = QLabel("اسمس‌بمبر")
        brand.setObjectName("brand")
        side.addWidget(brand)
        sub = QLabel("پنل مدیریت ارسال")
        sub.setObjectName("brandSub")
        side.addWidget(sub)
        side.addSpacing(16)

        self.nav_buttons: list[QPushButton] = []
        for index, (title, _) in enumerate(
            [
                ("داشبورد", "dashboard"),
                ("شروع حمله", "attack"),
                ("تست سرویس‌ها", "test"),
                ("ارسال پیامک یا تماس", "send"),
                ("مدیریت سرویس‌ها", "services"),
                ("تنظیمات", "settings"),
            ]
        ):
            btn = QPushButton(title)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=index: self.goto(i))
            side.addWidget(btn)
            self.nav_buttons.append(btn)

        side.addStretch(1)
        self.engine_status = QLabel("در حال بارگذاری…")
        self.engine_status.setObjectName("engineStatus")
        self.engine_status.setWordWrap(True)
        side.addWidget(self.engine_status)
        layout.addWidget(sidebar)

        # ------------------------- محتوا ------------------------- #
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        self.dashboard = DashboardPage(self)
        self.attack = AttackPage(self)
        self.test_page = TestPage(self)
        self.send_page = SendPage(self)
        self.services_page = ServicesPage(self)
        self.settings_page = SettingsPage(self)

        for page in (
            self.dashboard,
            self.attack,
            self.test_page,
            self.send_page,
            self.services_page,
            self.settings_page,
        ):
            self.stack.addWidget(page)

        self.statusBar().showMessage("آماده")
        self.goto(0)
        QTimer.singleShot(120, self.bootstrap)

    # ------------------------------------------------------------------ #
    def goto(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)
        page = self.stack.widget(index)
        for name in ("reload", "load"):
            method = getattr(page, name, None)
            if callable(method):
                try:
                    method()
                except EngineError as exc:
                    banner = getattr(page, "banner", None)
                    if banner is not None:
                        banner.show_message(describe_error(exc))

    def bootstrap(self) -> None:
        self.dashboard.refresh()

    def rebuild_engine(self) -> None:
        old = self.engine
        self.engine = Engine(build_engine_config(self.settings), on_event=self._bridge.event.emit)
        try:
            old.close()
        except Exception:  # noqa: BLE001
            pass
        self.set_busy(True, "در حال بارگذاری مجدد سرویس‌ها…")
        worker = TaskWorker(self.engine.refresh_services, True)
        worker.succeeded.connect(self._on_rebuilt)
        worker.failed.connect(lambda m: self._on_rebuilt(m, failed=True))
        worker.start()
        self._rebuild_worker = worker

    def _on_rebuilt(self, payload: object, failed: bool = False) -> None:
        self.set_busy(False, "بارگذاری مجدد انجام شد")
        self.update_status()
        self.dashboard.reload()
        if failed:
            self.dashboard.banner.show_message(str(payload))

    # ------------------------- وضعیت ------------------------- #
    def set_busy(self, busy: bool, message: str = "") -> None:
        if message:
            self.statusBar().showMessage(message)

    def update_status(self) -> None:
        try:
            total = self.engine.count(include_disabled=False)
            self.engine_status.setText(f"سرویس‌های فعال: {total}")
        except EngineError:
            self.engine_status.setText("سرویس‌ها بارگذاری نشدند")

    def _on_engine_event(self, event: str, data: dict[str, Any]) -> None:
        if event == "loaded":
            self.update_status()
            self.statusBar().showMessage(f"{data.get('count', 0)} سرویس بارگذاری شد", 4000)
        elif event == "fetch_fail":
            self.statusBar().showMessage("دریافت سرویس‌ها ناموفق بود", 6000)

    # ------------------------- override ------------------------- #
    def is_enabled(self, svc: ServiceEndpoint) -> bool:
        override = self.settings.get("overrides", {}).get(svc.id)
        return svc.enabled if override is None else bool(override)

    def toggle_override(self, service_id: str) -> None:
        overrides = self.settings.setdefault("overrides", {})
        current = overrides.get(service_id)
        if current is None:
            try:
                base = self.engine.service(service_id).enabled
            except ServiceNotFoundError:
                base = True
            overrides[service_id] = not base
        else:
            overrides[service_id] = not bool(current)
        save_settings(self.settings)
        self.update_status()

    def effective_services(
        self,
        *,
        type: str | None = None,  # noqa: A002
        category: str | None = None,
        include_legacy: bool = False,
        include_disabled: bool = False,
        verified_only: bool = False,
    ) -> list[ServiceEndpoint]:
        items = self.engine.services(
            type=type,
            category=category,
            include_disabled=True,
            include_legacy=include_legacy,
            verified_only=verified_only,
        )
        out: list[ServiceEndpoint] = []
        for svc in items:
            enabled = self.is_enabled(svc)
            if enabled or include_disabled:
                out.append(svc)
        return out

    # ------------------------- بستن ------------------------- #
    def closeEvent(self, event: Any) -> None:
        try:
            self.engine.cancel()
            self.engine.close()
            save_settings(self.settings)
        finally:
            super().closeEvent(event)


# --------------------------------------------------------------------------- #
# تم
# --------------------------------------------------------------------------- #
QSS = """
* { font-family: "Vazirmatn", "Segoe UI", "Tahoma", sans-serif; font-size: 13px; }
QMainWindow, QWidget { background: #0f1116; color: #e7eaf2; }
QScrollArea { background: transparent; }
QScrollBar:vertical { background: #12151c; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #2b3140; border-radius: 5px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #3a4255; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: #12151c; height: 10px; }
QScrollBar::handle:horizontal { background: #2b3140; border-radius: 5px; min-width: 28px; }

#sidebar { background: #12151c; border-left: 1px solid #1d222c; }
#brand { font-size: 19px; font-weight: 800; color: #ffffff; }
#brandSub { font-size: 11px; color: #77809a; }
#engineStatus { font-size: 11px; color: #77809a; padding: 8px; background: #171b23; border-radius: 8px; }

QPushButton#nav {
    text-align: right; padding: 11px 14px; border-radius: 10px;
    background: transparent; color: #b8bfd0; border: 1px solid transparent;
}
QPushButton#nav:hover { background: #1a1f29; color: #ffffff; }
QPushButton#nav:checked { background: #1e2637; color: #ffffff; border: 1px solid #2c3a56; font-weight: 700; }

#pageTitle { font-size: 21px; font-weight: 800; color: #ffffff; }
#pageSubtitle { font-size: 12px; color: #7f889f; }
#cardTitle { font-size: 13px; font-weight: 700; color: #cfd6e6; }
#summary { color: #9aa3b8; font-size: 12px; }
#hint { color: #77809a; font-size: 11px; }
#mono { font-family: "Cascadia Mono", "Consolas", monospace; font-size: 11px; color: #a9b3c9; }

QFrame#card { background: #161a22; border: 1px solid #222836; border-radius: 14px; }
QFrame#statCard { background: #161a22; border: 1px solid #222836; border-radius: 14px; }
#statValue { font-size: 24px; font-weight: 800; }
#statCaption { font-size: 11px; color: #7f889f; }

QFrame#banner { background: #2a1b21; border: 1px solid #5c2b39; border-radius: 10px; }
QFrame#banner[kind="info"] { background: #1a2434; border-color: #2f4a72; }
#bannerText { color: #ffd6de; }
QFrame#banner[kind="info"] #bannerText { color: #cfe0ff; }
QPushButton#bannerClose { background: transparent; color: #c9d2e4; border: none; font-size: 16px; }

QPushButton {
    background: #212734; color: #dfe5f2; border: 1px solid #2c3446;
    border-radius: 9px; padding: 8px 14px;
}
QPushButton:hover { background: #2a3242; }
QPushButton:pressed { background: #1c222d; }
QPushButton:disabled { color: #5d6579; background: #191d25; border-color: #232935; }
QPushButton#primary { background: #4f7cff; border-color: #4f7cff; color: #ffffff; font-weight: 700; }
QPushButton#primary:hover { background: #6389ff; }
QPushButton#primary:disabled { background: #2c3f77; border-color: #2c3f77; color: #93a6d8; }
QPushButton#danger { background: #3a1f28; border-color: #5c2b39; color: #ffb9c7; }
QPushButton#danger:hover { background: #4a2733; }

QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #10141b; border: 1px solid #262d3b; border-radius: 9px;
    padding: 7px 10px; color: #e7eaf2; selection-background-color: #35507f;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #4f7cff;
}
#phoneInput { font-size: 15px; letter-spacing: 1px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: #141922; border: 1px solid #262d3b; selection-background-color: #25324b;
    outline: none; padding: 4px;
}

QCheckBox { spacing: 8px; color: #c3cadb; }
QCheckBox::indicator {
    width: 17px; height: 17px; border-radius: 5px;
    border: 1px solid #333c4f; background: #10141b;
}
QCheckBox::indicator:checked { background: #4f7cff; border-color: #4f7cff; }

QTableWidget {
    background: #12161d; alternate-background-color: #151a23;
    border: 1px solid #222836; border-radius: 10px; gridline-color: transparent;
}
QTableWidget::item { padding: 6px 8px; }
QTableWidget::item:selected { background: #24314a; color: #ffffff; }
QHeaderView::section {
    background: #171c25; color: #8d96ac; padding: 8px; border: none;
    border-bottom: 1px solid #222836; font-weight: 700;
}

QProgressBar {
    background: #141922; border: 1px solid #222836; border-radius: 7px;
    height: 12px; text-align: center; color: #b8c2d8; font-size: 10px;
}
QProgressBar::chunk { background: #4f7cff; border-radius: 6px; }

QSplitter::handle { background: #1a1f29; width: 6px; }
QStatusBar { background: #12151c; color: #7f889f; border-top: 1px solid #1d222c; }
"""


def apply_theme(app: QApplication) -> None:
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    font = QFont("Vazirmatn", 10)
    if not QFont(font).exactMatch():
        font = QFont("Segoe UI", 10)
    app.setFont(font)
    app.setStyleSheet(QSS)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    apply_theme(app)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
