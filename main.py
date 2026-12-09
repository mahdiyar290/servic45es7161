#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
main.py — رابط کاربری سبک با CustomTkinter برای موتور اسمس‌بمبر
================================================================

همهٔ منطق از engine.py می‌آید؛ این فایل فقط نمایش، انتخاب و هماهنگی است.

اجرا:  python main.py
نیازمندی: customtkinter  (pip install customtkinter)
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Sequence

import customtkinter as ctk
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox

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

APP_NAME = "اسمس‌بمبر"
APP_VERSION = "1.0.0"
CONFIG_PATH = Path.home() / ".smsbomber" / "gui_config.json"
MAX_LOG_ROWS = 250
MAX_SERVICE_ROWS = 400

# --------------------------------------------------------------------------- #
# پالت رنگ
# --------------------------------------------------------------------------- #
BG = "#0f1116"
SIDEBAR = "#12151c"
PANEL = "#161a22"
PANEL_2 = "#171c25"
FIELD = "#10141b"
BORDER = "#222836"
TEXT = "#e7eaf2"
TEXT_SOFT = "#b8bfd0"
MUTED = "#7f889f"
ACCENT = "#4f7cff"
ACCENT_HOVER = "#6389ff"
DANGER = "#3a1f28"
DANGER_HOVER = "#4a2733"
DANGER_TEXT = "#ffb9c7"
OK = "#43d39e"
FAIL = "#ff5c7c"

_FONT_FAMILY: str | None = None


def ui_font(size: int = 12, bold: bool = False) -> ctk.CTkFont:
    family = _FONT_FAMILY or "Tahoma"
    return ctk.CTkFont(family=family, size=size, weight="bold" if bold else "normal")


def detect_font(root: tk.Misc) -> None:
    """انتخاب فونت فارسی موجود روی سیستم."""
    global _FONT_FAMILY
    try:
        families = {f.lower() for f in tkfont.families(root)}
    except Exception:  # noqa: BLE001
        families = set()
    for candidate in ("vazirmatn", "vazir", "iran sans", "iransans", "tahoma", "segoe ui"):
        if candidate in families:
            _FONT_FAMILY = candidate.title()
            return
    _FONT_FAMILY = "Tahoma"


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


def to_int(text: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(str(text).strip())
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


def to_float(text: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(str(text).strip().replace(",", "."))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(maximum, value))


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


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULT_SETTINGS)
    data["proxies"] = []
    data["overrides"] = {}
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key in DEFAULT_SETTINGS:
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
    cfg.proxies = tuple(str(p).strip() for p in data.get("proxies", []) if str(p).strip())
    return cfg


# --------------------------------------------------------------------------- #
# اجزای پایه
# --------------------------------------------------------------------------- #
class Card(ctk.CTkFrame):
    def __init__(self, master: Any, title: str | None = None, **kwargs: Any) -> None:
        kwargs.setdefault("fg_color", PANEL)
        kwargs.setdefault("border_color", BORDER)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("corner_radius", 14)
        super().__init__(master, **kwargs)
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=16, pady=14)
        if title:
            ctk.CTkLabel(
                self.body, text=title, anchor="e", text_color=TEXT_SOFT, font=ui_font(12, True)
            ).pack(fill="x", pady=(0, 8))


class CheckRow(ctk.CTkFrame):
    """
    ردیف چک‌باکس راست‌چین.

    CTkCheckBox آرگومان anchor ندارد، بنابراین برچسب جدا و چک‌باکس خالی
    ساخته می‌شود تا متن همچنان راست‌چین بماند.
    """

    def __init__(self, master: Any, text: str, variable: tk.BooleanVar) -> None:
        super().__init__(master, fg_color="transparent")
        self._var = variable
        self.box = ctk.CTkCheckBox(
            self, text="", width=24, height=22, variable=variable,
            checkbox_width=17, checkbox_height=17, corner_radius=5,
            border_color="#333c4f", fg_color=ACCENT, hover_color=ACCENT_HOVER,
        )
        self.box.pack(side="left", padx=(0, 6))
        self.label = ctk.CTkLabel(
            self, text=text, anchor="e", justify="right", text_color=TEXT_SOFT,
            font=ui_font(11), wraplength=260, cursor="hand2",
        )
        self.label.pack(side="right", fill="x", expand=True)
        self.label.bind("<Button-1>", lambda _e: self.toggle())

    def toggle(self) -> None:
        self._var.set(not bool(self._var.get()))

    def get(self) -> bool:
        return bool(self._var.get())

    def set(self, value: bool) -> None:
        self._var.set(bool(value))


class Banner(ctk.CTkFrame):
    """نوار پیام خطا/اطلاع."""

    def __init__(self, master: Any) -> None:
        super().__init__(master, fg_color="#2a1b21", border_color="#5c2b39", border_width=1, corner_radius=10)
        self._label = ctk.CTkLabel(
            self, text="", anchor="e", justify="right", text_color="#ffd6de",
            font=ui_font(11), wraplength=760,
        )
        self._label.pack(side="right", fill="x", expand=True, padx=12, pady=8)
        self._close = ctk.CTkButton(
            self, text="×", width=24, height=24, fg_color="transparent",
            hover_color="#3a2530", text_color=TEXT_SOFT, font=ui_font(14),
            command=self.hide,
        )
        self._close.pack(side="left", padx=(0, 8))
        self._visible = False

    def show_message(self, text: str, kind: str = "error") -> None:
        if kind == "info":
            self.configure(fg_color="#1a2434", border_color="#2f4a72")
            self._label.configure(text_color="#cfe0ff")
        else:
            self.configure(fg_color="#2a1b21", border_color="#5c2b39")
            self._label.configure(text_color="#ffd6de")
        self._label.configure(text=text)
        if not self._visible:
            self.pack(fill="x", pady=(0, 10))
            self._visible = True

    def hide(self) -> None:
        if self._visible:
            self.pack_forget()
            self._visible = False


class PageHeader(ctk.CTkFrame):
    def __init__(self, master: Any, title: str, subtitle: str = "") -> None:
        super().__init__(master, fg_color="transparent")
        ctk.CTkLabel(self, text=title, anchor="e", text_color="#ffffff", font=ui_font(20, True)).pack(
            fill="x"
        )
        if subtitle:
            ctk.CTkLabel(
                self, text=subtitle, anchor="e", text_color=MUTED, font=ui_font(11),
                wraplength=760, justify="right",
            ).pack(fill="x", pady=(2, 0))


class NumericRow(ctk.CTkFrame):
    """برچسب + ورودی عددی در یک ردیف."""

    def __init__(self, master: Any, label: str, default: Any, *, decimal: bool = False) -> None:
        super().__init__(master, fg_color="transparent")
        self._decimal = decimal
        ctk.CTkLabel(self, text=label, anchor="e", text_color=TEXT_SOFT, font=ui_font(11)).pack(
            fill="x"
        )
        self.entry = ctk.CTkEntry(
            self, justify="right", fg_color=FIELD, border_color=BORDER, height=30
        )
        self.entry.insert(0, str(default))
        self.entry.pack(fill="x", pady=(3, 0))

    def int_value(self, default: int, minimum: int, maximum: int) -> int:
        return to_int(self.entry.get(), default, minimum, maximum)

    def float_value(self, default: float, minimum: float, maximum: float) -> float:
        return to_float(self.entry.get(), default, minimum, maximum)

    def set(self, value: Any) -> None:
        self.entry.delete(0, "end")
        self.entry.insert(0, str(value))


class DataTable(ctk.CTkFrame):
    """جدول سبک ساخته‌شده از برچسب‌ها، راست‌چین و با سقف ردیف."""

    def __init__(
        self,
        master: Any,
        headers: Sequence[str],
        weights: Sequence[int] | None = None,
        max_rows: int = MAX_LOG_ROWS,
    ) -> None:
        super().__init__(master, fg_color="#12161d", border_color=BORDER, border_width=1, corner_radius=10)
        self._headers = list(headers)
        self._weights = list(weights or [1] * len(headers))
        self._max_rows = max_rows
        self._rows: list[ctk.CTkFrame] = []

        header = ctk.CTkFrame(self, fg_color=PANEL_2, corner_radius=0, height=30)
        header.pack(fill="x", padx=1, pady=(1, 0))
        for index, title in enumerate(self._headers):
            col = len(self._headers) - 1 - index
            header.grid_columnconfigure(col, weight=self._weights[index])
            ctk.CTkLabel(
                header, text=title, anchor="e", text_color=MUTED, font=ui_font(10, True)
            ).grid(row=0, column=col, sticky="ew", padx=8, pady=6)

        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.body.pack(fill="both", expand=True, padx=1, pady=1)

    def clear(self) -> None:
        for row in self._rows:
            row.destroy()
        self._rows.clear()

    def add_row(self, values: Sequence[Any], ok: bool | None = None) -> None:
        if len(self._rows) >= self._max_rows:
            self._rows.pop(0).destroy()
        row = ctk.CTkFrame(self.body, fg_color="transparent")
        row.pack(fill="x")
        last = len(values) - 1
        for index, value in enumerate(values):
            col = len(self._headers) - 1 - index
            row.grid_columnconfigure(col, weight=self._weights[index])
            color = TEXT
            if ok is not None and index == last:
                color = OK if ok else FAIL
            ctk.CTkLabel(
                row, text="" if value is None else str(value), anchor="e",
                justify="right", text_color=color, font=ui_font(10), wraplength=190,
            ).grid(row=0, column=col, sticky="ew", padx=8, pady=3)
        self._rows.append(row)
        try:
            self.body._parent_canvas.yview_moveto(1.0)  # noqa: SLF001
        except Exception:  # noqa: BLE001
            pass


def field_label(master: Any, text: str) -> ctk.CTkLabel:
    return ctk.CTkLabel(master, text=text, anchor="e", text_color=TEXT_SOFT, font=ui_font(11))


def primary_button(master: Any, text: str, command: Callable[[], None], **kwargs: Any) -> ctk.CTkButton:
    kwargs.setdefault("fg_color", ACCENT)
    kwargs.setdefault("hover_color", ACCENT_HOVER)
    kwargs.setdefault("text_color", "#ffffff")
    kwargs.setdefault("font", ui_font(12, True))
    kwargs.setdefault("height", 34)
    kwargs.setdefault("corner_radius", 9)
    return ctk.CTkButton(master, text=text, command=command, **kwargs)


def plain_button(master: Any, text: str, command: Callable[[], None], **kwargs: Any) -> ctk.CTkButton:
    kwargs.setdefault("fg_color", "#212734")
    kwargs.setdefault("hover_color", "#2a3242")
    kwargs.setdefault("border_color", "#2c3446")
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("text_color", "#dfe5f2")
    kwargs.setdefault("font", ui_font(11))
    kwargs.setdefault("height", 30)
    kwargs.setdefault("corner_radius", 8)
    return ctk.CTkButton(master, text=text, command=command, **kwargs)


def danger_button(master: Any, text: str, command: Callable[[], None], **kwargs: Any) -> ctk.CTkButton:
    kwargs.setdefault("fg_color", DANGER)
    kwargs.setdefault("hover_color", DANGER_HOVER)
    kwargs.setdefault("border_color", "#5c2b39")
    kwargs.setdefault("border_width", 1)
    kwargs.setdefault("text_color", DANGER_TEXT)
    kwargs.setdefault("font", ui_font(11))
    kwargs.setdefault("height", 30)
    kwargs.setdefault("corner_radius", 8)
    return ctk.CTkButton(master, text=text, command=command, **kwargs)


# --------------------------------------------------------------------------- #
# صفحهٔ داشبورد
# --------------------------------------------------------------------------- #
class DashboardPage(ctk.CTkFrame):
    def __init__(self, master: Any, app: "App") -> None:
        super().__init__(master, fg_color=BG)
        self.app = app

        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=24, pady=18)

        head = ctk.CTkFrame(outer, fg_color="transparent")
        head.pack(fill="x", pady=(0, 10))
        PageHeader(head, "داشبورد", "نمای کلی وضعیت سرویس‌ها و عملکرد ارسال‌ها").pack(
            side="right", fill="x", expand=True
        )
        primary_button(head, "به‌روزرسانی", self.refresh, width=120).pack(side="left", anchor="n")

        self.banner = Banner(outer)

        body = ctk.CTkScrollableFrame(outer, fg_color="transparent")
        body.pack(fill="both", expand=True)

        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.pack(fill="x")
        self._stats: dict[str, ctk.CTkLabel] = {}
        cards = [
            ("total", "کل سرویس‌ها", ACCENT),
            ("sms", "سرویس پیامکی", OK),
            ("call", "سرویس تماس", "#f6b73c"),
            ("verified", "تأییدشده", "#9d8cff"),
            ("sends", "کل ارسال‌ها", ACCENT),
            ("ok", "ارسال موفق", OK),
            ("fail", "ارسال ناموفق", FAIL),
            ("rate", "نرخ موفقیت", "#f6b73c"),
        ]
        for index, (key, caption, color) in enumerate(cards):
            frame = ctk.CTkFrame(grid, fg_color=PANEL, border_color=BORDER, border_width=1, corner_radius=12)
            frame.grid(row=index // 4, column=index % 4, padx=5, pady=5, sticky="nsew")
            value = ctk.CTkLabel(frame, text="—", anchor="e", text_color=color, font=ui_font(22, True))
            value.pack(fill="x", padx=14, pady=(12, 0))
            ctk.CTkLabel(frame, text=caption, anchor="e", text_color=MUTED, font=ui_font(10)).pack(
                fill="x", padx=14, pady=(0, 12)
            )
            self._stats[key] = value
        for col in range(4):
            grid.grid_columnconfigure(col, weight=1)

        meta_card = Card(body, "اطلاعات مخزن سرویس‌ها")
        meta_card.pack(fill="x", pady=8)
        self.meta_label = ctk.CTkLabel(
            meta_card.body, text="در حال بارگذاری…", anchor="e", justify="right",
            text_color="#a9b3c9", font=ui_font(10), wraplength=760,
        )
        self.meta_label.pack(fill="x")

        recent_card = Card(body, "آخرین ارسال‌ها")
        recent_card.pack(fill="both", expand=True, pady=8)
        self.recent_table = DataTable(
            recent_card.body, ["زمان", "شماره", "سرویس", "نوع", "وضعیت", "تأخیر"],
            weights=[2, 2, 4, 1, 2, 2],
        )
        self.recent_table.pack(fill="both", expand=True)

        worst_card = Card(body, "سرویس‌های پرخطا")
        worst_card.pack(fill="both", expand=True, pady=8)
        self.worst_table = DataTable(worst_card.body, ["سرویس", "تعداد خطا"], weights=[6, 2])
        self.worst_table.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ #
    def refresh(self) -> None:
        self.banner.hide()
        self.app.set_status("در حال دریافت فهرست سرویس‌ها…")
        self.app.run_bg(
            self.app.engine.refresh_services, self._on_fetched, self._on_fetch_failed, True
        )

    def _on_fetched(self, count: object) -> None:
        self.app.ready = True
        self.app.set_status(f"{count} سرویس بارگذاری شد")
        self.app.update_status()
        self.reload()

    def _on_fetch_failed(self, message: str) -> None:
        self.app.set_status("دریافت سرویس‌ها ناموفق بود")
        self.banner.show_message(message)
        self.reload()

    def reload(self) -> None:
        if not self.app.ready:
            self.meta_label.configure(text="در حال بارگذاری سرویس‌ها…")
            return

        engine = self.app.engine
        try:
            total = engine.count(include_disabled=True)
            sms = engine.count(type="sms", include_disabled=True)
            call = engine.count(type="call", include_disabled=True)
            verified = len(engine.services(include_disabled=True, include_legacy=True, verified_only=True))
            stats = engine.stats()
        except EngineError as exc:
            self.banner.show_message(describe_error(exc))
            return

        values = {
            "total": total, "sms": sms, "call": call, "verified": verified,
            "sends": stats["total"], "ok": stats["ok"], "fail": stats["failed"],
            "rate": f"{stats['success_rate']}%",
        }
        for key, value in values.items():
            self._stats[key].configure(text=str(value))

        meta = engine.meta()
        self.meta_label.configure(
            text="\n".join(
                [
                    f"نسخهٔ مخزن: {meta.get('version', '—')}",
                    f"تاریخ تولید: {meta.get('generated', '—')}",
                    f"منبع: {self.app.settings.get('services_url', '—')}",
                    f"سرویس‌های ردشده: {len(engine.rejected_services())}",
                    f"آخرین خطای دریافت: {engine.last_fetch_error() or 'ندارد'}",
                ]
            )
        )

        self.recent_table.clear()
        for row in engine.history(limit=60):
            stamp = datetime.fromtimestamp(row["ts"]).strftime("%m-%d %H:%M:%S")
            self.recent_table.add_row(
                [
                    stamp, row["phone"], row["service_name"],
                    "پیامک" if row["type"] == "sms" else "تماس",
                    "موفق" if row["ok"] else "ناموفق", f"{row['latency_ms']} ms",
                ],
                ok=bool(row["ok"]),
            )

        self.worst_table.clear()
        for row in stats.get("worst_services", []):
            self.worst_table.add_row([row["service_name"], row["fails"]], ok=False)


# --------------------------------------------------------------------------- #
# صفحهٔ شروع حمله
# --------------------------------------------------------------------------- #
class AttackPage(ctk.CTkFrame):
    def __init__(self, master: Any, app: "App") -> None:
        super().__init__(master, fg_color=BG)
        self.app = app

        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=24, pady=18)
        PageHeader(outer, "شروع حمله", "ارسال انبوه به همهٔ سرویس‌های انتخاب‌شده با کنترل کامل").pack(
            fill="x", pady=(0, 10)
        )
        self.banner = Banner(outer)

        columns = ctk.CTkFrame(outer, fg_color="transparent")
        columns.pack(fill="both", expand=True)

        controls = ctk.CTkScrollableFrame(
            columns, fg_color="transparent", width=360, scrollbar_button_color=BORDER
        )
        controls.pack(side="right", fill="y", padx=(10, 0))
        results = ctk.CTkFrame(columns, fg_color="transparent")
        results.pack(side="left", fill="both", expand=True)

        phone_card = Card(controls, "شمارهٔ هدف")
        phone_card.pack(fill="x", pady=5)
        self.phone_input = ctk.CTkEntry(
            phone_card.body, justify="right", fg_color=FIELD, border_color=BORDER,
            height=36, font=ui_font(14), placeholder_text="09121234567",
        )
        self.phone_input.pack(fill="x")
        self.phone_input.bind("<KeyRelease>", lambda _e: self._preview_phone())
        self.phone_preview = ctk.CTkLabel(phone_card.body, text="—", anchor="e", text_color=MUTED, font=ui_font(10))
        self.phone_preview.pack(fill="x", pady=(4, 0))

        type_card = Card(controls, "نوع عملیات")
        type_card.pack(fill="x", pady=5)
        self.var_sms = tk.BooleanVar(value=True)
        self.var_call = tk.BooleanVar(value=True)
        CheckRow(type_card.body, "پیامک", self.var_sms).pack(fill="x", pady=2)
        CheckRow(type_card.body, "تماس", self.var_call).pack(fill="x", pady=2)

        scope_card = Card(controls, "دامنهٔ حمله")
        scope_card.pack(fill="x", pady=5)
        field_label(scope_card.body, "دسته‌بندی").pack(fill="x")
        self.category_menu = ctk.CTkOptionMenu(
            scope_card.body, values=["همهٔ دسته‌ها"], anchor="e", fg_color=FIELD,
            button_color="#242b39", button_hover_color="#2c3446", text_color=TEXT,
            font=ui_font(11), height=30,
        )
        self.category_menu.pack(fill="x", pady=(3, 8))
        self.f_max = NumericRow(scope_card.body, "حداکثر سرویس در هر دور (۰ = بی‌نهایت)", 0)
        self.f_max.pack(fill="x", pady=3)
        self.f_rounds = NumericRow(scope_card.body, "تعداد دور", 1)
        self.f_rounds.pack(fill="x", pady=3)

        self.var_shuffle = tk.BooleanVar(value=True)
        self.var_legacy = tk.BooleanVar(value=False)
        self.var_disabled = tk.BooleanVar(value=False)
        self.var_verified = tk.BooleanVar(value=False)
        for text, var in (
            ("ترتیب تصادفی", self.var_shuffle),
            ("شامل سرویس‌های قدیمی", self.var_legacy),
            ("شامل سرویس‌های غیرفعال", self.var_disabled),
            ("فقط سرویس‌های تأییدشده", self.var_verified),
        ):
            CheckRow(scope_card.body, text, var).pack(fill="x", pady=2)

        perf_card = Card(controls, "عملکرد")
        perf_card.pack(fill="x", pady=5)
        self.f_concurrency = NumericRow(perf_card.body, "هم‌زمانی کل", 12)
        self.f_concurrency.pack(fill="x", pady=3)
        self.f_per_host = NumericRow(perf_card.body, "هم‌زمانی هر دامنه", 2)
        self.f_per_host.pack(fill="x", pady=3)
        delay_row = ctk.CTkFrame(perf_card.body, fg_color="transparent")
        delay_row.pack(fill="x", pady=3)
        self.f_delay_min = NumericRow(delay_row, "حداقل تأخیر (ثانیه)", "0.0", decimal=True)
        self.f_delay_min.pack(side="right", fill="x", expand=True, padx=(0, 4))
        self.f_delay_max = NumericRow(delay_row, "حداکثر تأخیر", "0.25", decimal=True)
        self.f_delay_max.pack(side="left", fill="x", expand=True, padx=(4, 0))

        # ------------------------- نتایج ------------------------- #
        head = ctk.CTkFrame(results, fg_color="transparent")
        head.pack(fill="x")
        self.summary_label = ctk.CTkLabel(head, text="آماده", anchor="e", text_color="#9aa3b8", font=ui_font(11))
        self.summary_label.pack(side="right", fill="x", expand=True)
        self.start_btn = primary_button(head, "شروع حمله", self.start, width=110)
        self.start_btn.pack(side="left", padx=4)
        self.stop_btn = danger_button(head, "توقف", self.stop, width=80)
        self.stop_btn.pack(side="left")
        self.stop_btn.configure(state="disabled")

        self.progress = ctk.CTkProgressBar(
            results, height=10, corner_radius=6, fg_color="#141922", progress_color=ACCENT
        )
        self.progress.pack(fill="x", pady=8)
        self.progress.set(0)

        self.table = DataTable(
            results, ["زمان", "سرویس", "نوع", "کد", "تأخیر", "پیام"],
            weights=[2, 5, 1, 1, 2, 5], max_rows=MAX_LOG_ROWS,
        )
        self.table.pack(fill="both", expand=True)

    # ------------------------------------------------------------------ #
    def reload(self) -> None:
        if not self.app.ready:
            return
        values = ["همهٔ دسته‌ها"]
        try:
            values += [f"{row['category']} ({row['total']})" for row in self.app.engine.categories()]
        except EngineError:
            pass
        current = self.category_menu.get()
        self.category_menu.configure(values=values)
        self.category_menu.set(current if current in values else values[0])

    def _category(self) -> str | None:
        text = self.category_menu.get()
        if text == "همهٔ دسته‌ها":
            return None
        return text.rsplit(" (", 1)[0]

    def _preview_phone(self) -> None:
        text = self.phone_input.get().strip()
        if not text:
            self.phone_preview.configure(text="—")
            return
        try:
            self.phone_preview.configure(text=f"استاندارد: {normalize_phone(text)}", text_color=MUTED)
        except InvalidPhoneError:
            self.phone_preview.configure(text="شماره نامعتبر است", text_color=FAIL)

    def start(self) -> None:
        self.banner.hide()
        phone = self.phone_input.get().strip()
        if not phone:
            self.banner.show_message("شمارهٔ هدف را وارد کنید.")
            return
        try:
            normalize_phone(phone)
        except InvalidPhoneError as exc:
            self.banner.show_message(describe_error(exc))
            return

        types = [t for t, v in (("sms", self.var_sms.get()), ("call", self.var_call.get())) if v]
        if not types:
            self.banner.show_message("حداقل یک نوع عملیات را انتخاب کنید.")
            return

        delay_min = self.f_delay_min.float_value(0.0, 0.0, 5.0)
        delay_max = self.f_delay_max.float_value(0.25, 0.0, 5.0)
        if delay_max < delay_min:
            self.banner.show_message("حداکثر تأخیر نباید کمتر از حداقل باشد.")
            return

        pool = self.app.effective_services(
            category=self._category(),
            include_legacy=self.var_legacy.get(),
            include_disabled=self.var_disabled.get(),
            verified_only=self.var_verified.get(),
        )
        ids = [s.id for s in pool if s.type in types]
        if not ids:
            self.banner.show_message("با این فیلترها سرویسی انتخاب نشد.")
            return

        rounds = self.f_rounds.int_value(1, 1, 50)
        options: dict[str, Any] = {
            "service_ids": ids,
            "types": types,
            "rounds": rounds,
            "shuffle": self.var_shuffle.get(),
            "concurrency": self.f_concurrency.int_value(12, 1, 64),
            "delay": (delay_min, delay_max),
        }
        max_services = self.f_max.int_value(0, 0, 500)
        if max_services:
            options["max_services"] = max_services

        total = len(ids) * rounds
        if max_services:
            total = min(total, max_services * rounds)

        self.table.clear()
        self.progress.set(0)
        self.summary_label.configure(text=f"در حال ارسال به {total} هدف…")
        self._set_running(True)
        self.app.run_attack(phone, options, total)

    def stop(self) -> None:
        self.app.engine.cancel()
        self.stop_btn.configure(state="disabled")
        self.summary_label.configure(text="در حال توقف…")

    def _set_running(self, running: bool) -> None:
        self.start_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")

    def on_progress(self, done: int, total: int, result: Any) -> None:
        self.progress.set(0 if total <= 0 else min(1.0, done / total))
        self.summary_label.configure(text=f"{done} از {total}")
        self.table.add_row(
            [
                now_text(),
                getattr(result, "service_name", "?"),
                "پیامک" if getattr(result, "type", "") == "sms" else "تماس",
                getattr(result, "status", None) or "—",
                f"{getattr(result, 'latency_ms', 0)} ms",
                getattr(result, "error", None) or "موفق",
            ],
            ok=bool(getattr(result, "ok", False)),
        )

    def on_done(self, report: Any) -> None:
        self._set_running(False)
        self.summary_label.configure(
            text=(
                f"پایان — موفق {getattr(report, 'ok_count', 0)} از {getattr(report, 'total', 0)}"
                f" ({getattr(report, 'success_rate', 0)}%)"
            )
        )
        if getattr(report, "cancelled", False):
            self.banner.show_message("عملیات توسط کاربر متوقف شد.", "info")

    def on_failed(self, message: str) -> None:
        self._set_running(False)
        self.summary_label.configure(text="ناموفق")
        self.banner.show_message(message)


# --------------------------------------------------------------------------- #
# صفحهٔ ارسال پیامک یا تماس
# --------------------------------------------------------------------------- #
class SendPage(ctk.CTkFrame):
    def __init__(self, master: Any, app: "App") -> None:
        super().__init__(master, fg_color=BG)
        self.app = app
        self.progress_total = 1

        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=24, pady=18)
        PageHeader(outer, "ارسال پیامک یا تماس", "ارسال سریع به چند شماره با انتخاب دستهٔ سرویس").pack(
            fill="x", pady=(0, 10)
        )
        self.banner = Banner(outer)

        columns = ctk.CTkFrame(outer, fg_color="transparent")
        columns.pack(fill="both", expand=True)

        left = ctk.CTkFrame(columns, fg_color="transparent", width=360)
        left.pack(side="right", fill="y", padx=(10, 0))

        phones_card = Card(left, "شماره‌ها")
        phones_card.pack(fill="both", expand=True, pady=5)
        self.phones = ctk.CTkTextbox(
            phones_card.body, fg_color=FIELD, border_color=BORDER, border_width=1,
            corner_radius=9, text_color=TEXT, font=ui_font(11), height=140,
        )
        self.phones.pack(fill="both", expand=True)

        options_card = Card(left, "تنظیمات")
        options_card.pack(fill="x", pady=5)
        field_label(options_card.body, "نوع").pack(fill="x")
        self.mode_menu = ctk.CTkOptionMenu(
            options_card.body, values=["پیامک", "تماس"], anchor="e", fg_color=FIELD,
            button_color="#242b39", button_hover_color="#2c3446", text_color=TEXT,
            font=ui_font(11), height=30,
        )
        self.mode_menu.pack(fill="x", pady=(3, 8))
        field_label(options_card.body, "دستهٔ سرویس").pack(fill="x")
        self.category_menu = ctk.CTkOptionMenu(
            options_card.body, values=["همهٔ دسته‌ها"], anchor="e", fg_color=FIELD,
            button_color="#242b39", button_hover_color="#2c3446", text_color=TEXT,
            font=ui_font(11), height=30,
        )
        self.category_menu.pack(fill="x", pady=(3, 8))

        self.var_healthy = tk.BooleanVar(value=False)
        self.var_legacy = tk.BooleanVar(value=False)
        CheckRow(options_card.body, "فقط سرویس‌های تست‌شده و سالم", self.var_healthy).pack(fill="x", pady=2)
        CheckRow(options_card.body, "شامل سرویس‌های قدیمی", self.var_legacy).pack(fill="x", pady=2)

        self.f_phone_concurrency = NumericRow(options_card.body, "هم‌زمانی شماره‌ها", 1)
        self.f_phone_concurrency.pack(fill="x", pady=(6, 4))

        buttons = ctk.CTkFrame(options_card.body, fg_color="transparent")
        buttons.pack(fill="x", pady=(6, 0))
        self.send_btn = primary_button(buttons, "ارسال", self.start)
        self.send_btn.pack(side="right", fill="x", expand=True, padx=(0, 4))
        self.cancel_btn = danger_button(buttons, "توقف", self.stop)
        self.cancel_btn.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.cancel_btn.configure(state="disabled")

        results = ctk.CTkFrame(columns, fg_color="transparent")
        results.pack(side="left", fill="both", expand=True)
        self.status_label = ctk.CTkLabel(results, text="آماده", anchor="e", text_color="#9aa3b8", font=ui_font(11))
        self.status_label.pack(fill="x")
        self.progress = ctk.CTkProgressBar(
            results, height=10, corner_radius=6, fg_color="#141922", progress_color=ACCENT
        )
        self.progress.pack(fill="x", pady=8)
        self.progress.set(0)
        self.table = DataTable(
            results, ["شماره", "کل", "موفق", "ناموفق", "نرخ", "وضعیت"],
            weights=[5, 1, 1, 2, 2, 2],
        )
        self.table.pack(fill="both", expand=True)

    def reload(self) -> None:
        if not self.app.ready:
            return
        values = ["همهٔ دسته‌ها"]
        try:
            values += [f"{row['category']} ({row['total']})" for row in self.app.engine.categories()]
        except EngineError:
            pass
        current = self.category_menu.get()
        self.category_menu.configure(values=values)
        self.category_menu.set(current if current in values else values[0])

    def _category(self) -> str | None:
        text = self.category_menu.get()
        return None if text == "همهٔ دسته‌ها" else text.rsplit(" (", 1)[0]

    def start(self) -> None:
        self.banner.hide()
        raw = [line.strip() for line in self.phones.get("1.0", "end").splitlines() if line.strip()]
        if not raw:
            self.banner.show_message("حداقل یک شماره وارد کنید.")
            return

        phones: list[str] = []
        invalid: list[str] = []
        for line in raw:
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
                f"{len(invalid)} شماره نامعتبر نادیده گرفته شد: {', '.join(invalid[:5])}", "info"
            )

        stype = "sms" if self.mode_menu.get() == "پیامک" else "call"
        if self.var_healthy.get():
            try:
                pool = self.app.engine.healthy_services(type=stype, min_success_rate=0.5)
            except EngineError as exc:
                self.banner.show_message(describe_error(exc))
                return
        else:
            pool = self.app.effective_services(
                type=stype, category=self._category(), include_legacy=self.var_legacy.get()
            )
        ids = [s.id for s in pool]
        if not ids:
            self.banner.show_message("سرویسی با این فیلترها موجود نیست.")
            return

        self.table.clear()
        self.progress.set(0)
        self.status_label.configure(text="در حال ارسال…")
        self.send_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.app.run_bulk(
            phones, {"service_ids": ids, "types": [stype]},
            self.f_phone_concurrency.int_value(1, 1, 16),
        )

    def stop(self) -> None:
        self.app.engine.cancel()
        self.cancel_btn.configure(state="disabled")
        self.status_label.configure(text="در حال توقف…")

    def on_phone_started(self, index: int, total: int, phone: str) -> None:
        self.progress.set(0 if total <= 0 else (index - 1) / total)
        self.status_label.configure(text=f"شماره {index} از {total} — {phone}")

    def on_phone_done(self, phone: str, report: Any) -> None:
        self.progress.set(min(1.0, self.progress.get() + (1.0 / max(1, self.progress_total))))
        self.table.add_row(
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

    def on_phone_failed(self, message: str) -> None:
        self.banner.show_message(message)

    def on_finished(self) -> None:
        self.send_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_label.configure(text="پایان عملیات")
        self.progress.set(1.0)


# --------------------------------------------------------------------------- #
# صفحهٔ تست سرویس‌ها
# --------------------------------------------------------------------------- #
class TestPage(ctk.CTkFrame):
    def __init__(self, master: Any, app: "App") -> None:
        super().__init__(master, fg_color=BG)
        self.app = app
        self._healthy: list[str] = []

        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=24, pady=18)
        PageHeader(outer, "تست سرویس‌ها", "سلامت سرویس‌ها را پیش از حمله بسنجید").pack(
            fill="x", pady=(0, 10)
        )
        self.banner = Banner(outer)

        form_card = Card(outer, "پارامترهای تست")
        form_card.pack(fill="x", pady=(0, 10))
        row1 = ctk.CTkFrame(form_card.body, fg_color="transparent")
        row1.pack(fill="x", pady=3)
        field_label(row1, "شمارهٔ تست").pack(side="right", padx=(0, 8))
        self.phone_input = ctk.CTkEntry(
            row1, justify="right", fg_color=FIELD, border_color=BORDER, height=32, font=ui_font(12)
        )
        self.phone_input.insert(0, str(self.app.settings.get("test_phone", DEFAULT_TEST_PHONE)))
        self.phone_input.pack(side="right", fill="x", expand=True)

        row2 = ctk.CTkFrame(form_card.body, fg_color="transparent")
        row2.pack(fill="x", pady=(6, 0))
        self.type_menu = ctk.CTkOptionMenu(
            row2, values=["پیامک", "تماس"], width=110, anchor="e", fg_color=FIELD,
            button_color="#242b39", button_hover_color="#2c3446", text_color=TEXT,
            font=ui_font(11), height=30,
        )
        self.type_menu.pack(side="right", padx=(0, 6))
        self.f_limit = NumericRow(row2, "محدودیت تعداد (۰ = همه)", 0)
        self.f_limit.pack(side="right", padx=6, fill="x", expand=True)
        self.f_concurrency = NumericRow(row2, "هم‌زمانی", 6)
        self.f_concurrency.pack(side="right", padx=6, fill="x", expand=True)
        self.start_btn = primary_button(row2, "شروع تست", self.start, width=110)
        self.start_btn.pack(side="left", padx=(6, 0))
        self.stop_btn = danger_button(row2, "توقف", self.stop, width=70)
        self.stop_btn.pack(side="left", padx=(6, 0))
        self.stop_btn.configure(state="disabled")
        self.copy_btn = plain_button(row2, "کپی سالم‌ها", self.copy_healthy, width=100)
        self.copy_btn.pack(side="left", padx=(6, 0))

        self.progress = ctk.CTkProgressBar(
            outer, height=10, corner_radius=6, fg_color="#141922", progress_color=ACCENT
        )
        self.progress.pack(fill="x", pady=(0, 8))
        self.progress.set(0)

        self.summary = ctk.CTkLabel(outer, text="آماده", anchor="e", text_color="#9aa3b8", font=ui_font(11))
        self.summary.pack(fill="x", pady=(0, 6))

        self.table = DataTable(
            outer, ["سرویس", "نوع", "نتیجه", "کد", "تأخیر", "پیام"],
            weights=[5, 1, 2, 1, 2, 5],
        )
        self.table.pack(fill="both", expand=True)

    def reload(self) -> None:
        pass

    def start(self) -> None:
        self.banner.hide()
        phone = self.phone_input.get().strip()
        try:
            normalize_phone(phone)
        except InvalidPhoneError as exc:
            self.banner.show_message(describe_error(exc))
            return

        options: dict[str, Any] = {
            "phone": phone,
            "types": ["sms" if self.type_menu.get() == "پیامک" else "call"],
            "concurrency": self.f_concurrency.int_value(6, 1, 32),
        }
        limit = self.f_limit.int_value(0, 0, 500)
        if limit:
            options["limit"] = limit

        self.table.clear()
        self._healthy = []
        self.progress.set(0)
        self.summary.configure(text="در حال تست…")
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.app.run_test(options)

    def stop(self) -> None:
        self.app.engine.cancel()
        self.stop_btn.configure(state="disabled")
        self.summary.configure(text="در حال توقف…")

    def on_progress(self, done: int, total: int, result: Any) -> None:
        self.progress.set(0 if total <= 0 else done / total)
        self.summary.configure(text=f"{done} از {total} — موفق: {len(self._healthy)}")
        ok = bool(getattr(result, "ok", False))
        if ok:
            self._healthy.append(getattr(result, "service_id", ""))
        self.table.add_row(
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

    def on_done(self, results: Any) -> None:
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.progress.set(1.0)
        total = len(results) if hasattr(results, "__len__") else 0
        self.summary.configure(text=f"پایان — {len(self._healthy)} سرویس سالم از {total}")

    def on_failed(self, message: str) -> None:
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.progress.set(0)
        self.summary.configure(text="ناموفق")
        self.banner.show_message(message)

    def copy_healthy(self) -> None:
        if not self._healthy:
            self.banner.show_message("فهرست سرویس‌های سالم خالی است.", "info")
            return
        self.clipboard_clear()
        self.clipboard_append("\n".join(self._healthy))
        self.banner.show_message(f"{len(self._healthy)} شناسه کپی شد.", "info")


# --------------------------------------------------------------------------- #
# صفحهٔ مدیریت سرویس‌ها
# --------------------------------------------------------------------------- #
class ServicesPage(ctk.CTkFrame):
    def __init__(self, master: Any, app: "App") -> None:
        super().__init__(master, fg_color=BG)
        self.app = app
        self._rows: list[ServiceEndpoint] = []
        self._shown: list[ServiceEndpoint] = []
        self._selected: ServiceEndpoint | None = None

        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=24, pady=18)
        PageHeader(outer, "مدیریت سرویس‌ها", "مرور، جست‌وجو، تست و فعال/غیرفعال‌سازی محلی سرویس‌ها").pack(
            fill="x", pady=(0, 10)
        )
        self.banner = Banner(outer)

        filters = ctk.CTkFrame(outer, fg_color="transparent")
        filters.pack(fill="x", pady=(0, 8))
        self.search = ctk.CTkEntry(
            filters, justify="right", fg_color=FIELD, border_color=BORDER,
            placeholder_text="جست‌وجو در نام، شناسه یا دامنه…", height=32,
        )
        self.search.pack(side="right", fill="x", expand=True, padx=(0, 6))
        self.search.bind("<KeyRelease>", lambda _e: self.apply_filters())
        self.type_filter = ctk.CTkOptionMenu(
            filters, values=["همه", "پیامک", "تماس"], width=90, anchor="e", fg_color=FIELD,
            button_color="#242b39", button_hover_color="#2c3446", text_color=TEXT,
            font=ui_font(11), height=32, command=lambda _v: self.apply_filters(),
        )
        self.type_filter.pack(side="right", padx=3)
        self.state_filter = ctk.CTkOptionMenu(
            filters, values=["همه", "فعال", "غیرفعال محلی", "قدیمی"], width=110, anchor="e",
            fg_color=FIELD, button_color="#242b39", button_hover_color="#2c3446",
            text_color=TEXT, font=ui_font(11), height=32,
            command=lambda _v: self.apply_filters(),
        )
        self.state_filter.pack(side="right", padx=3)

        columns = ctk.CTkFrame(outer, fg_color="transparent")
        columns.pack(fill="both", expand=True)

        self.table = DataTable(
            columns, ["شناسه", "نام", "دسته", "نوع", "دامنه", "تأیید", "وضعیت"],
            weights=[2, 5, 3, 1, 4, 1, 2], max_rows=MAX_SERVICE_ROWS,
        )
        self.table.pack(side="left", fill="both", expand=True)

        details_card = Card(columns, "جزئیات سرویس", width=330)
        details_card.pack(side="right", fill="y", padx=(10, 0))
        details_card.pack_propagate(False)
        self.details = ctk.CTkTextbox(
            details_card.body, fg_color=FIELD, border_color=BORDER, border_width=1,
            corner_radius=9, text_color="#a9b3c9", font=ui_font(10), wrap="word",
        )
        self.details.pack(fill="both", expand=True)
        self.details.configure(state="disabled")

        actions = ctk.CTkFrame(details_card.body, fg_color="transparent")
        actions.pack(fill="x", pady=(8, 0))
        plain_button(actions, "تست", self.test_selected).pack(fill="x", pady=2)
        plain_button(actions, "تغییر وضعیت", self.toggle_selected).pack(fill="x", pady=2)
        plain_button(actions, "کپی شناسه", self.copy_selected).pack(fill="x", pady=2)
        plain_button(actions, "بازکردن آدرس", self.open_selected).pack(fill="x", pady=2)

    # ------------------------------------------------------------------ #
    def _bind_row(self, event: Any) -> None:
        widget = event.widget
        depth = 0
        while widget is not None and depth < 6:
            service_id = getattr(widget, "_svc_id", None)
            if service_id:
                self.select(service_id)
                return
            widget = getattr(widget, "master", None)
            depth += 1

    def select(self, service_id: str) -> None:
        for svc in self._shown:
            if svc.id == service_id:
                self._selected = svc
                self._show_details(svc)
                return

    def reload(self) -> None:
        if not self.app.ready:
            return
        try:
            self._rows = self.app.engine.services(include_disabled=True, include_legacy=True)
        except EngineError as exc:
            self.banner.show_message(describe_error(exc))
            return
        self.apply_filters()

    def apply_filters(self) -> None:
        needle = self.search.get().strip().lower()
        stype = {"پیامک": "sms", "تماس": "call"}.get(self.type_filter.get())
        state = self.state_filter.get()

        self.table.clear()
        self._shown = []
        for svc in self._rows:
            if stype and svc.type != stype:
                continue
            enabled = self.app.is_enabled(svc)
            if state == "فعال" and not enabled:
                continue
            if state == "غیرفعال محلی" and enabled:
                continue
            if state == "قدیمی" and not svc.legacy:
                continue
            if needle and needle not in f"{svc.id} {svc.name} {svc.host} {svc.category}".lower():
                continue
            if len(self._shown) >= MAX_SERVICE_ROWS:
                break
            self._shown.append(svc)
            self.table.add_row(
                [
                    svc.id, svc.name, svc.category,
                    "پیامک" if svc.type == "sms" else "تماس",
                    svc.host, "بله" if svc.verified else "خیر",
                    "فعال" if enabled else "غیرفعال",
                ],
                ok=enabled,
            )
            row = self.table._rows[-1]  # noqa: SLF001
            for widget in [row, *row.winfo_children()]:
                widget._svc_id = svc.id  # type: ignore[attr-defined]
                widget.bind("<Button-1>", self._bind_row)
                try:
                    widget.configure(cursor="hand2")
                except Exception:  # noqa: BLE001
                    pass

    def _show_details(self, svc: ServiceEndpoint) -> None:
        payload = svc.as_dict()
        payload["headers"] = dict(svc.headers)
        payload["params"] = dict(svc.params)
        payload["body"] = svc.body
        payload["form"] = dict(svc.form)
        payload["expect"] = sorted(svc.expect)
        payload["health"] = self.app.engine.health(svc.id) or "بدون سابقه"
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def _require(self) -> ServiceEndpoint | None:
        if self._selected is None:
            self.banner.show_message("ابتدا یک سرویس را از جدول انتخاب کنید.", "info")
        return self._selected

    def test_selected(self) -> None:
        svc = self._require()
        if svc is None:
            return
        phone = str(self.app.settings.get("test_phone", DEFAULT_TEST_PHONE))
        self.banner.show_message("در حال تست…", "info")
        self.app.run_bg(
            self.app.engine.test_service, self._on_test_done, self.banner.show_message, svc.id, phone
        )

    def _on_test_done(self, result: Any) -> None:
        ok = bool(getattr(result, "ok", False))
        text = "موفق" if ok else f"ناموفق — {getattr(result, 'error', '')}"
        self.banner.show_message(f"{getattr(result, 'service_name', '')}: {text}", "info" if ok else "error")
        if self._selected is not None:
            self._show_details(self._selected)

    def toggle_selected(self) -> None:
        svc = self._require()
        if svc is None:
            return
        self.app.toggle_override(svc.id)
        self.apply_filters()

    def copy_selected(self) -> None:
        svc = self._require()
        if svc is None:
            return
        self.clipboard_clear()
        self.clipboard_append(svc.id)
        self.banner.show_message("شناسه کپی شد.", "info")

    def open_selected(self) -> None:
        svc = self._require()
        if svc is None:
            return
        import webbrowser

        webbrowser.open(svc.url)


# --------------------------------------------------------------------------- #
# صفحهٔ تنظیمات
# --------------------------------------------------------------------------- #
class SettingsPage(ctk.CTkFrame):
    def __init__(self, master: Any, app: "App") -> None:
        super().__init__(master, fg_color=BG)
        self.app = app

        outer = ctk.CTkFrame(self, fg_color="transparent")
        outer.pack(fill="both", expand=True, padx=24, pady=18)
        PageHeader(outer, "تنظیمات", "پیکربندی موتور، شبکه و مخزن سرویس‌ها").pack(fill="x", pady=(0, 10))
        self.banner = Banner(outer)

        body = ctk.CTkScrollableFrame(outer, fg_color="transparent")
        body.pack(fill="both", expand=True)

        source = Card(body, "منبع سرویس‌ها")
        source.pack(fill="x", pady=5)
        field_label(source.body, "آدرس JSON").pack(fill="x")
        self.url_input = ctk.CTkEntry(source.body, justify="left", fg_color=FIELD, border_color=BORDER, height=30)
        self.url_input.pack(fill="x", pady=(3, 8))
        field_label(source.body, "پوشهٔ داده (کش و دیتابیس)").pack(fill="x")
        home_row = ctk.CTkFrame(source.body, fg_color="transparent")
        home_row.pack(fill="x", pady=(3, 8))
        self.home_input = ctk.CTkEntry(home_row, justify="left", fg_color=FIELD, border_color=BORDER, height=30)
        self.home_input.pack(side="right", fill="x", expand=True, padx=(0, 6))
        plain_button(home_row, "انتخاب…", self._browse_home, width=80).pack(side="left")
        self.f_cache_ttl = NumericRow(source.body, "مدت اعتبار کش (ثانیه)", 1800)
        self.f_cache_ttl.pack(fill="x", pady=3)

        net = Card(body, "شبکه")
        net.pack(fill="x", pady=5)
        net_row = ctk.CTkFrame(net.body, fg_color="transparent")
        net_row.pack(fill="x")
        self.f_timeout = NumericRow(net_row, "تایم‌اوت کل (ثانیه)", 12.0, decimal=True)
        self.f_timeout.pack(side="right", fill="x", expand=True, padx=(0, 4))
        self.f_connect = NumericRow(net_row, "تایم‌اوت اتصال", 6.0, decimal=True)
        self.f_connect.pack(side="left", fill="x", expand=True, padx=(4, 0))
        self.f_retries = NumericRow(net.body, "تعداد تلاش مجدد", 1)
        self.f_retries.pack(fill="x", pady=3)

        self.var_tls = tk.BooleanVar(value=True)
        self.var_strict = tk.BooleanVar(value=True)
        self.chk_tls = CheckRow(net.body, "بررسی گواهی TLS", self.var_tls)
        self.chk_tls.pack(fill="x", pady=2)
        self.chk_strict = CheckRow(net.body, "تشخیص خطا در بدنهٔ پاسخ", self.var_strict)
        self.chk_strict.pack(fill="x", pady=2)

        field_label(net.body, "User-Agent سفارشی (خالی = چرخش خودکار)").pack(fill="x", pady=(8, 0))
        self.ua_input = ctk.CTkEntry(net.body, justify="left", fg_color=FIELD, border_color=BORDER, height=30)
        self.ua_input.pack(fill="x", pady=(3, 8))
        field_label(net.body, "پروکسی‌ها (اختیاری، هر خط یک مورد)").pack(fill="x")
        self.proxies_input = ctk.CTkTextbox(
            net.body, fg_color=FIELD, border_color=BORDER, border_width=1,
            corner_radius=9, text_color=TEXT, font=ui_font(10), height=80,
        )
        self.proxies_input.pack(fill="x", pady=(3, 0))

        perf = Card(body, "عملکرد و پنهان‌کاری")
        perf.pack(fill="x", pady=5)
        self.f_concurrency = NumericRow(perf.body, "هم‌زمانی کل", 12)
        self.f_concurrency.pack(fill="x", pady=3)
        self.f_per_host = NumericRow(perf.body, "هم‌زمانی هر دامنه", 2)
        self.f_per_host.pack(fill="x", pady=3)
        field_label(perf.body, "سطح پنهان‌کاری").pack(fill="x")
        self.stealth_menu = ctk.CTkOptionMenu(
            perf.body, values=["خام (بدون تغییر هدر)", "استاندارد", "تهاجمی (چرخش کامل UA)"],
            anchor="e", fg_color=FIELD, button_color="#242b39", button_hover_color="#2c3446",
            text_color=TEXT, font=ui_font(11), height=30,
        )
        self.stealth_menu.pack(fill="x", pady=(3, 8))
        self.f_session = NumericRow(perf.body, "چرخش کلاینت هر N درخواست", 25)
        self.f_session.pack(fill="x", pady=3)
        delay_row = ctk.CTkFrame(perf.body, fg_color="transparent")
        delay_row.pack(fill="x", pady=3)
        self.f_delay_min = NumericRow(delay_row, "حداقل تأخیر", 0.0, decimal=True)
        self.f_delay_min.pack(side="right", fill="x", expand=True, padx=(0, 4))
        self.f_delay_max = NumericRow(delay_row, "حداکثر تأخیر", 0.25, decimal=True)
        self.f_delay_max.pack(side="left", fill="x", expand=True, padx=(4, 0))

        actions = Card(body, "عملیات")
        actions.pack(fill="x", pady=5)
        row = ctk.CTkFrame(actions.body, fg_color="transparent")
        row.pack(fill="x")
        primary_button(row, "ذخیره و اعمال", self.save).pack(side="right", padx=(0, 4))
        plain_button(row, "بازگردانی پیش‌فرض", self.reset).pack(side="right", padx=4)
        plain_button(row, "دریافت مجدد سرویس‌ها", self.refresh_services).pack(side="right", padx=4)
        row2 = ctk.CTkFrame(actions.body, fg_color="transparent")
        row2.pack(fill="x", pady=(8, 0))
        danger_button(row2, "پاک‌کردن تاریخچه", self.clear_history, width=140).pack(side="right")
        self.paths_label = ctk.CTkLabel(
            actions.body, text="", anchor="e", justify="right", text_color="#a9b3c9",
            font=ui_font(10), wraplength=700,
        )
        self.paths_label.pack(fill="x", pady=(10, 0))

    # ------------------------------------------------------------------ #
    def _browse_home(self) -> None:
        from tkinter import filedialog

        path = filedialog.askdirectory(initialdir=self.home_input.get() or str(Path.home()))
        if path:
            self.home_input.delete(0, "end")
            self.home_input.insert(0, path)

    def load(self) -> None:
        s = self.app.settings
        for entry, value in (
            (self.url_input, s.get("services_url", "")),
            (self.home_input, s.get("home_dir", "")),
            (self.ua_input, s.get("user_agent", "")),
        ):
            entry.delete(0, "end")
            entry.insert(0, str(value))
        self.f_cache_ttl.set(s.get("cache_ttl", 1800))
        self.f_timeout.set(s.get("timeout", 12.0))
        self.f_connect.set(s.get("connect_timeout", 6.0))
        self.f_retries.set(s.get("retries", 1))
        self.chk_tls.set(bool(s.get("verify_tls", True)))
        self.chk_strict.set(bool(s.get("strict_body_check", True)))
        self.proxies_input.delete("1.0", "end")
        self.proxies_input.insert("1.0", "\n".join(s.get("proxies", [])))
        self.f_concurrency.set(s.get("concurrency", 12))
        self.f_per_host.set(s.get("per_host_concurrency", 2))
        self.stealth_menu.set(
            {0: "خام (بدون تغییر هدر)", 1: "استاندارد", 2: "تهاجمی (چرخش کامل UA)"}.get(
                int(s.get("stealth", 1)), "استاندارد"
            )
        )
        self.f_session.set(s.get("session_requests", 25))
        self.f_delay_min.set(s.get("delay_min", 0.0))
        self.f_delay_max.set(s.get("delay_max", 0.25))
        self.paths_label.configure(
            text=(
                f"دیتابیس: {self.app.engine.config.db_file}\n"
                f"کش: {self.app.engine.config.cache_file}\n"
                f"نسخهٔ برنامه: {APP_VERSION}"
            )
        )

    def save(self) -> None:
        self.banner.hide()
        delay_min = self.f_delay_min.float_value(0.0, 0.0, 5.0)
        delay_max = self.f_delay_max.float_value(0.25, 0.0, 5.0)
        if delay_max < delay_min:
            self.banner.show_message("حداکثر تأخیر نباید کمتر از حداقل باشد.")
            return

        s = self.app.settings
        s["services_url"] = self.url_input.get().strip() or DEFAULT_SERVICES_URL
        s["home_dir"] = self.home_input.get().strip()
        s["cache_ttl"] = self.f_cache_ttl.int_value(1800, 60, 86400)
        s["timeout"] = self.f_timeout.float_value(12.0, 2.0, 120.0)
        s["connect_timeout"] = self.f_connect.float_value(6.0, 1.0, 60.0)
        s["retries"] = self.f_retries.int_value(1, 0, 5)
        s["verify_tls"] = self.var_tls.get()
        s["strict_body_check"] = self.var_strict.get()
        s["user_agent"] = self.ua_input.get().strip()
        s["proxies"] = [ln.strip() for ln in self.proxies_input.get("1.0", "end").splitlines() if ln.strip()]
        s["concurrency"] = self.f_concurrency.int_value(12, 1, 64)
        s["per_host_concurrency"] = self.f_per_host.int_value(2, 1, 8)
        s["stealth"] = {"خام (بدون تغییر هدر)": 0, "استاندارد": 1, "تهاجمی (چرخش کامل UA)": 2}.get(
            self.stealth_menu.get(), 1
        )
        s["session_requests"] = self.f_session.int_value(25, 1, 500)
        s["delay_min"] = delay_min
        s["delay_max"] = delay_max

        try:
            save_settings(s)
        except OSError as exc:
            self.banner.show_message(f"ذخیرهٔ تنظیمات ناموفق بود — {exc}")
            return

        self.app.rebuild_engine()
        self.load()
        self.banner.show_message("تنظیمات ذخیره و اعمال شد.", "info")

    def reset(self) -> None:
        if not messagebox.askyesno("بازگردانی", "همهٔ تنظیمات به پیش‌فرض برگردد؟", parent=self):
            return
        for key, value in DEFAULT_SETTINGS.items():
            if key not in ("overrides", "proxies"):
                self.app.settings[key] = value
        self.app.settings["proxies"] = []
        save_settings(self.app.settings)
        self.app.rebuild_engine()
        self.load()

    def refresh_services(self) -> None:
        self.app.dashboard.refresh()

    def clear_history(self) -> None:
        if not messagebox.askyesno("پاک‌کردن تاریخچه", "همهٔ تاریخچهٔ ارسال‌ها پاک شود؟", parent=self):
            return
        try:
            engine = self.app.engine
            engine._db._conn.execute("DELETE FROM sends")  # noqa: SLF001
            engine._db._conn.execute("DELETE FROM service_health")  # noqa: SLF001
            engine._db._conn.commit()  # noqa: SLF001
        except Exception as exc:  # noqa: BLE001
            self.banner.show_message(describe_error(exc))
            return
        self.banner.show_message("تاریخچه پاک شد.", "info")
        self.app.dashboard.reload()


# --------------------------------------------------------------------------- #
# برنامهٔ اصلی
# --------------------------------------------------------------------------- #
class App(ctk.CTk):
    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        super().__init__(fg_color=BG)
        self.settings = load_settings()
        self.engine = Engine(build_engine_config(self.settings))
        self._queue: queue.Queue[tuple[Callable[..., None], tuple[Any, ...]]] = queue.Queue()
        self.ready = False

        self.title(APP_NAME)
        self.geometry("1280x820")
        self.minsize(1040, 680)

        detect_font(self)

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)

        self.content = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.content.grid(row=0, column=0, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0, width=232)
        self.sidebar.grid(row=0, column=1, sticky="ns")
        self.sidebar.grid_propagate(False)
        self._build_sidebar()

        self.pages: list[ctk.CTkFrame] = []
        self.dashboard = DashboardPage(self.content, self)
        self.attack = AttackPage(self.content, self)
        self.test_page = TestPage(self.content, self)
        self.send_page = SendPage(self.content, self)
        self.services_page = ServicesPage(self.content, self)
        self.settings_page = SettingsPage(self.content, self)
        for page in (
            self.dashboard, self.attack, self.test_page,
            self.send_page, self.services_page, self.settings_page,
        ):
            page.grid(row=0, column=0, sticky="nsew")
            self.pages.append(page)

        self.status = ctk.CTkLabel(
            self, text="آماده", anchor="e", text_color=MUTED, font=ui_font(10),
            fg_color=SIDEBAR, height=24,
        )
        self.status.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12)

        self.goto(0)
        self.after(60, self._pump)
        self.after(120, self.dashboard.refresh)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------------ #
    def _build_sidebar(self) -> None:
        box = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=16, pady=18)

        ctk.CTkLabel(box, text="اسمس‌بمبر", anchor="e", text_color="#ffffff", font=ui_font(18, True)).pack(fill="x")
        ctk.CTkLabel(box, text="پنل مدیریت ارسال", anchor="e", text_color=MUTED, font=ui_font(10)).pack(
            fill="x", pady=(0, 16)
        )

        self.nav_buttons: list[ctk.CTkButton] = []
        for index, title in enumerate(
            ("داشبورد", "شروع حمله", "تست سرویس‌ها", "ارسال پیامک یا تماس", "مدیریت سرویس‌ها", "تنظیمات")
        ):
            button = ctk.CTkButton(
                box, text=title, anchor="e", height=38, corner_radius=10,
                fg_color="transparent", hover_color="#1a1f29", text_color=TEXT_SOFT,
                font=ui_font(12), border_width=0,
                command=lambda i=index: self.goto(i),
            )
            button.pack(fill="x", pady=2)
            self.nav_buttons.append(button)

        self.engine_status = ctk.CTkLabel(
            box, text="در حال بارگذاری…", anchor="e", justify="right",
            text_color=MUTED, font=ui_font(10), fg_color="#171b23", corner_radius=8,
            wraplength=180,
        )
        self.engine_status.pack(side="bottom", fill="x", ipady=6)

    # ------------------------------------------------------------------ #
    def goto(self, index: int) -> None:
        page = self.pages[index]
        page.tkraise()
        for i, button in enumerate(self.nav_buttons):
            active = i == index
            button.configure(
                fg_color="#1e2637" if active else "transparent",
                text_color="#ffffff" if active else TEXT_SOFT,
                font=ui_font(12, True) if active else ui_font(12),
            )
        if not self.ready:
            self.set_status("در حال بارگذاری سرویس‌ها…")
            return
        reload_method = getattr(page, "reload", None)
        if callable(reload_method):
            try:
                reload_method()
            except EngineError as exc:
                banner = getattr(page, "banner", None)
                if banner is not None:
                    banner.show_message(describe_error(exc))

    # ------------------------- صف رویداد ------------------------- #
    def post(self, fn: Callable[..., None], *args: Any) -> None:
        self._queue.put((fn, args))

    def _pump(self) -> None:
        while True:
            try:
                fn, args = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn(*args)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self.after(60, self._pump)

    def run_bg(
        self,
        fn: Callable[..., Any],
        on_ok: Callable[[Any], None] | None = None,
        on_err: Callable[[str], None] | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        def target() -> None:
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                if on_err is not None:
                    self.post(on_err, describe_error(exc))
                return
            if on_ok is not None:
                self.post(on_ok, result)

        threading.Thread(target=target, daemon=True).start()

    # ------------------------- عملیات موتور ------------------------- #
    def run_attack(self, phone: str, options: dict[str, Any], total: int) -> None:
        def target() -> None:
            try:
                report = self.engine.send(
                    phone,
                    progress=lambda done, t, res: self.post(self.attack.on_progress, done, t, res),
                    **options,
                )
            except Exception as exc:  # noqa: BLE001
                self.post(self.attack.on_failed, describe_error(exc))
                return
            self.post(self.attack.on_done, report)

        threading.Thread(target=target, daemon=True).start()

    def run_bulk(self, phones: Sequence[str], options: dict[str, Any], concurrency: int) -> None:
        self.send_page.progress_total = max(1, len(phones))

        def target() -> None:
            total = len(phones)
            for index, phone in enumerate(phones, start=1):
                self.post(self.send_page.on_phone_started, index, total, phone)
                try:
                    report = self.engine.send(phone, **options)
                except Exception as exc:  # noqa: BLE001
                    self.post(self.send_page.on_phone_failed, f"{phone}: {describe_error(exc)}")
                    continue
                self.post(self.send_page.on_phone_done, phone, report)
            self.post(self.send_page.on_finished)

        threading.Thread(target=target, daemon=True).start()

    def run_test(self, options: dict[str, Any]) -> None:
        def target() -> None:
            try:
                results = self.engine.test_services(
                    progress=lambda done, t, res: self.post(self.test_page.on_progress, done, t, res),
                    **options,
                )
            except Exception as exc:  # noqa: BLE001
                self.post(self.test_page.on_failed, describe_error(exc))
                return
            self.post(self.test_page.on_done, results)

        threading.Thread(target=target, daemon=True).start()

    # ------------------------- وضعیت ------------------------- #
    def set_status(self, message: str) -> None:
        self.status.configure(text=message)

    def update_status(self) -> None:
        if not self.ready:
            return
        try:
            total = self.engine.count(include_disabled=False)
            self.engine_status.configure(text=f"سرویس‌های فعال: {total}")
        except EngineError:
            self.engine_status.configure(text="سرویس‌ها بارگذاری نشدند")

    def rebuild_engine(self) -> None:
        old = self.engine
        self.engine = Engine(build_engine_config(self.settings))
        try:
            old.close()
        except Exception:  # noqa: BLE001
            pass
        self.ready = False
        self.set_status("در حال بارگذاری مجدد سرویس‌ها…")
        self.run_bg(self.engine.refresh_services, self._on_rebuilt, self._on_rebuild_failed, True)

    def _on_rebuilt(self, count: object) -> None:
        self.ready = True
        self.set_status("بارگذاری مجدد انجام شد")
        self.update_status()
        self.dashboard.reload()

    def _on_rebuild_failed(self, message: str) -> None:
        self.set_status("بارگذاری مجدد ناموفق بود")
        self.dashboard.banner.show_message(message)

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
        try:
            save_settings(self.settings)
        except OSError:
            pass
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
            type=type, category=category, include_disabled=True,
            include_legacy=include_legacy, verified_only=verified_only,
        )
        out: list[ServiceEndpoint] = []
        for svc in items:
            if self.is_enabled(svc) or include_disabled:
                out.append(svc)
        return out

    # ------------------------- بستن ------------------------- #
    def on_close(self) -> None:
        try:
            self.engine.cancel()
            self.engine.close()
            save_settings(self.settings)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        self.destroy()


def main() -> int:
    app = App()
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())