#!/usr/bin/env python3
"""反重力管理器 桌面图形界面。

在 ``manager.py`` 之上套一层 PySide6 (Qt) 窗口，复用命令行/TUI 完全相同的
入口（``scan`` / ``run`` / ``run_accounts``），因此行为与命令行一致，只是把
命令变成了按钮，并额外提供：

* 打补丁前自动关闭 Antigravity（反重力）程序与进程；
* 反重力更新后，打开软件自动重新打补丁；
* 一键还原；
* 图形化「使用帮助 / 常见问题」。

开发时直接运行::

    pip install -r requirements-gui.txt
    python gui.py
"""
from __future__ import annotations

import contextlib
import glob
import hashlib
import hmac
import io
import os
import subprocess
import sys
import time
from typing import Callable

from PySide6 import QtCore, QtGui, QtWidgets

import manager

APP_NAME = "agy-manager"            # 内部代号(二进制/包名),不对用户展示
APP_DISPLAY = "反重力管理器"          # 给用户看的名字(标题栏/界面)
APP_SUBTITLE = "Antigravity 一键打补丁 · 账号管理"

# ---- 启动口令（防止软件被随手转发到外部使用）--------------------------------
# 口令仅以不可逆的 PBKDF2-SHA256 哈希形式保存在这里，源码里看不到明文口令。
# 请勿手改下面三行：在项目目录运行  python3 set_password.py  自动写入。
# 三者任一为空 ⇒ 不启用口令锁（直接进入软件）。
_UNLOCK_SALT = ""   # 盐值（十六进制）
_UNLOCK_HASH = ""   # 口令哈希（十六进制）
_UNLOCK_ITERS = 200000

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = not IS_WINDOWS and not IS_MACOS

EM_DASH = "\u2014"
DOT = "\u25cf"

# Antigravity（反重力）相关进程名，打补丁前会尝试关闭。
# 用精确镜像名/进程名，避免误杀本软件自身（agy-manager）。
_PROC_WIN = ["Antigravity.exe", "language_server.exe", "agy.exe"]
_PROC_NIX = ["Antigravity", "language_server", "agy"]
_CREATE_NO_WINDOW = 0x08000000

# manager 内部用英文状态；此处映射成中文显示（逻辑仍用英文）。
STATUS_ZH = {
    "patched": "已打补丁",
    "unpatched": "未打补丁",
    "unknown": "未知",
    "not found": "未检测到",
    "error": "错误",
    manager.HOMEBREW_WRAPPER_STATUS: "包装脚本 (Homebrew)",
    manager.SHELL_WRAPPER_STATUS: "包装脚本",
}
_STATUS_ICON = {
    "patched": "\u2713", "unpatched": "\u25cf", "unknown": "?",
    "not found": "\u00b7", "error": "!",
    manager.HOMEBREW_WRAPPER_STATUS: "!", manager.SHELL_WRAPPER_STATUS: "!",
}
# 状态徽章配色：(文字色, 背景色)
_STATUS_COLORS = {
    "patched": ("#0f9d58", "rgba(15,157,88,0.14)"),
    "unpatched": ("#e07b00", "rgba(224,123,0,0.15)"),
    "unknown": ("#7c4dff", "rgba(124,77,255,0.14)"),
    "not found": ("#8a9099", "rgba(138,144,153,0.16)"),
    "error": ("#e5484d", "rgba(229,72,77,0.15)"),
    manager.HOMEBREW_WRAPPER_STATUS: ("#e07b00", "rgba(224,123,0,0.15)"),
    manager.SHELL_WRAPPER_STATUS: ("#e07b00", "rgba(224,123,0,0.15)"),
}


def _zh(label: str) -> str:
    return STATUS_ZH.get(label, label)


def _resource_path(rel: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def _kill_antigravity() -> None:
    """尝试关闭 Antigravity（反重力）的程序与后台进程。"""
    print("  正在关闭反重力（Antigravity）程序与进程…")
    killed = []
    try:
        if IS_WINDOWS:
            for name in _PROC_WIN:
                r = subprocess.run(["taskkill", "/F", "/T", "/IM", name],
                                   capture_output=True, text=True,
                                   creationflags=_CREATE_NO_WINDOW)
                if r.returncode == 0:
                    killed.append(name)
        else:
            for name in _PROC_NIX:  # 精确进程名，避免误杀本软件
                r = subprocess.run(["pkill", "-x", name], capture_output=True, text=True)
                if r.returncode == 0:
                    killed.append(name)
            subprocess.run(["pkill", "-f", "Antigravity"], capture_output=True, text=True)
    except Exception as exc:  # pragma: no cover
        print(f"  关闭进程时出错：{exc}")
        return
    print("  已关闭：" + ("、".join(killed) if killed else "没有正在运行的反重力进程"))



# =============================================================================
# 样式表（简洁专业风：左侧导航 + 白色卡片 + 橙色主按钮）
# =============================================================================
ACCENT = "#ff6a00"
ACCENT_HOVER = "#ff7f24"
ACCENT_PRESS = "#e65f00"
MI_ORANGE = ACCENT  # 兼容旧名

APP_QSS = """
* {
    font-family: "MiSans", "MiSans VF", "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei UI",
        "Noto Sans CJK SC", "Segoe UI", sans-serif;
    font-size: 16px; color: #1f2329;
}
QWidget#main, QWidget#pageContent, QWidget#pageViewport, QStackedWidget { background: transparent; }
QDialog { background: #ffffff; }

/* 左侧导航 */
QWidget#sidebar { background: rgba(255,255,255,0.52); border-right: 1px solid rgba(255,255,255,0.85); }
QLabel#brand { font-size: 18px; font-weight: 700; color: #1f2329; }
QLabel#brandSub { font-size: 16px; color: #9aa0ab; }
QPushButton#nav {
    text-align: left; padding: 12px 18px; border: none; border-radius: 14px;
    background: transparent; color: #4e5562; font-weight: 500;
}
QPushButton#nav:hover { background: rgba(255,255,255,0.7); color: #1f2329; }
QPushButton#nav:checked { background: rgba(255,255,255,0.95); color: %(accent)s; font-weight: 700; }
QLabel#sideFoot { color: #a6abb5; font-size: 16px; }

/* 页面标题 */
QLabel#pageTitle { font-size: 30px; font-weight: 700; color: #15171c; }
QLabel#pageSub { color: #8a919f; }
QLabel#sectionTitle { font-size: 17px; font-weight: 700; color: #1f2329; }
QLabel#muted { color: #8a919f; }

/* 卡片 */
QFrame#card { background: rgba(255,255,255,0.66); border: 1px solid rgba(255,255,255,0.95); border-radius: 24px; }
QFrame#divider { background: rgba(20,30,50,0.06); border: none; max-height: 1px; min-height: 1px; }
QLabel#heroTitle { font-size: 21px; font-weight: 700; color: #1f2329; }
QLabel#appName { font-weight: 600; color: #1f2329; }
QLabel#appPath { color: #9aa0ab; }

/* 按钮 */
QPushButton {
    background: rgba(255,255,255,0.85); border: 1px solid rgba(20,30,50,0.08); border-radius: 14px;
    padding: 9px 20px; color: #1f2329; font-weight: 500;
}
QPushButton:hover { background: #ffffff; border-color: rgba(20,30,50,0.16); }
QPushButton:pressed { background: #eef0f3; }
QPushButton:disabled { color: #b9bdc5; background: rgba(255,255,255,0.45); border-color: rgba(20,30,50,0.05); }
QPushButton#primary, QPushButton#hero {
    background: %(accent)s; border: 1px solid %(accent)s; color: #ffffff; font-weight: 700;
}
QPushButton#hero { padding: 13px 36px; font-size: 17px; border-radius: 24px; }
QPushButton#primary:hover, QPushButton#hero:hover { background: %(hover)s; border-color: %(hover)s; }
QPushButton#primary:pressed, QPushButton#hero:pressed { background: %(press)s; }
QPushButton#primary:disabled, QPushButton#hero:disabled {
    background: #ffc9a3; border-color: #ffc9a3; color: #ffffff;
}
QPushButton#ghost {
    background: transparent; border: none; color: #5b6270; padding: 6px 10px;
}
QPushButton#ghost:hover { color: %(accent)s; background: transparent; }
QPushButton#ghost:disabled { color: #c3c7ce; }
QPushButton#danger { color: #d93026; border-color: #f2c7c3; }
QPushButton#danger:hover { background: #fdf1f0; }

/* 输入 */
QLineEdit, QComboBox {
    background: rgba(255,255,255,0.85); border: 1px solid rgba(20,30,50,0.10); border-radius: 12px;
    padding: 9px 12px; selection-background-color: %(accent)s;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid %(accent)s; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox QAbstractItemView {
    border: 1px solid #e3e5ea; background: #ffffff; outline: none; padding: 4px;
    selection-background-color: #fff2e8; selection-color: %(accent)s;
}

QCheckBox { spacing: 10px; color: #1f2329; }
QCheckBox::indicator {
    width: 18px; height: 18px; border: 1.5px solid #c4c8d0; border-radius: 5px;
    background: #ffffff;
}
QCheckBox::indicator:hover { border-color: %(accent)s; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; }

QListWidget {
    background: transparent; border: none; outline: none;
}
QListWidget::item {
    padding: 13px 14px; border-bottom: 1px solid rgba(20,30,50,0.06); color: #1f2329;
}
QListWidget::item:selected { background: rgba(255,106,0,0.10); color: %(accent)s; border-radius: 12px; }
QListWidget::item:hover:!selected { background: rgba(255,255,255,0.6); }

/* 日志 */
QPlainTextEdit#log {
    background: transparent; color: #4e5562; border: none;
    padding: 10px 26px;
    font-family: "JetBrains Mono", "Cascadia Code", "Consolas", "Menlo",
        "Noto Sans Mono CJK SC", monospace; font-size: 15px;
    selection-background-color: #ffd9bf; selection-color: #1f2329;
}

QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: rgba(20,30,50,0.16); border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #bfc3ca; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollBar:horizontal { height: 0; }
QToolTip { background: #1f2329; color: #ffffff; border: none; padding: 6px 10px; }
""" % {"accent": ACCENT, "hover": ACCENT_HOVER, "press": ACCENT_PRESS}

# 状态徽章配色：(文字色, 背景色)
_BADGE = {
    "patched": ("#1a7f37", "#e7f5ec"),
    "unpatched": ("#c25100", "#fff1e6"),
    "unknown": ("#5b6270", "rgba(20,30,50,0.06)"),
    "not found": ("#8a919f", "rgba(20,30,50,0.06)"),
    "error": ("#c62828", "#fdecec"),
    manager.HOMEBREW_WRAPPER_STATUS: ("#c25100", "#fff1e6"),
    manager.SHELL_WRAPPER_STATUS: ("#c25100", "#fff1e6"),
}


def _brand_pixmap(size: int) -> QtGui.QPixmap:
    """程序内绘制的品牌图标：橙色渐变圆角方块 + 白色闪电（与 App 图标一致）。"""
    dpr = 2.0
    pm = QtGui.QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    g = QtGui.QLinearGradient(0, 0, size, size)
    g.setColorAt(0.0, QtGui.QColor("#ff9a3d"))
    g.setColorAt(1.0, QtGui.QColor("#ff5a00"))
    p.setBrush(g)
    p.setPen(QtCore.Qt.NoPen)
    p.drawRoundedRect(QtCore.QRectF(0, 0, size, size), size * 0.24, size * 0.24)
    s = size / 100.0
    bolt = QtGui.QPolygonF([QtCore.QPointF(x * s, y * s) for x, y in (
        (57, 14), (27, 56), (47, 56), (41, 86), (73, 41), (53, 41), (61, 14))])
    p.setBrush(QtGui.QColor("#ffffff"))
    p.drawPolygon(bolt)
    p.end()
    return pm


class GlassBackground(QtWidgets.QWidget):
    """毛玻璃底：柔和浅色渐变 + 几团低饱和的弥散光，卡片用半透明白叠在上面。"""

    def paintEvent(self, _e: QtGui.QPaintEvent) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = self.rect()
        w, h = r.width(), r.height()
        base = QtGui.QLinearGradient(0, 0, w, h)
        base.setColorAt(0.0, QtGui.QColor("#f4f1ee"))
        base.setColorAt(0.5, QtGui.QColor("#eef0f5"))
        base.setColorAt(1.0, QtGui.QColor("#e9edf4"))
        p.fillRect(r, base)
        m = max(w, h)
        for cx, cy, rad, col in (
            (w * 0.18, h * -0.05, m * 0.55, QtGui.QColor(255, 140, 60, 60)),
            (w * 1.00, h * 0.10, m * 0.50, QtGui.QColor(130, 160, 255, 45)),
            (w * 0.70, h * 1.05, m * 0.60, QtGui.QColor(255, 180, 140, 40)),
        ):
            g = QtGui.QRadialGradient(cx, cy, rad)
            g.setColorAt(0.0, col)
            edge = QtGui.QColor(col)
            edge.setAlpha(0)
            g.setColorAt(1.0, edge)
            p.fillRect(r, g)


def _shadow(w: QtWidgets.QWidget) -> None:
    eff = QtWidgets.QGraphicsDropShadowEffect(w)
    eff.setBlurRadius(36)
    eff.setOffset(0, 8)
    eff.setColor(QtGui.QColor(40, 50, 80, 22))
    w.setGraphicsEffect(eff)


def _middle_elide(text: str, limit: int = 56) -> str:
    if len(text) <= limit:
        return text
    keep = (limit - 1) // 2
    return text[:keep] + "\u2026" + text[-keep:]


def _card() -> QtWidgets.QFrame:
    f = QtWidgets.QFrame()
    f.setObjectName("card")
    _shadow(f)
    return f


def _divider() -> QtWidgets.QFrame:
    d = QtWidgets.QFrame()
    d.setObjectName("divider")
    d.setFixedHeight(1)
    return d


def _label(text: str, obj: str | None = None, wrap: bool = False) -> QtWidgets.QLabel:
    lbl = QtWidgets.QLabel(text)
    if obj:
        lbl.setObjectName(obj)
    if wrap:
        lbl.setWordWrap(True)
    return lbl


def _btn(text: str, obj: str | None = None, slot: Callable | None = None) -> QtWidgets.QPushButton:
    b = QtWidgets.QPushButton(text)
    if obj:
        b.setObjectName(obj)
    b.setCursor(QtCore.Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


class StateIcon(QtWidgets.QWidget):
    """补丁页顶部的大状态图标（圆形 + 符号）。"""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(60, 60)
        self._fg, self._bg, self._sym = "#8a919f", "#f2f3f5", "\u2026"

    def set_state(self, fg: str, bg: str, sym: str) -> None:
        self._fg, self._bg, self._sym = fg, bg, sym
        self.update()

    def paintEvent(self, _e: QtGui.QPaintEvent) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(self._bg))
        p.drawEllipse(self.rect())
        f = QtGui.QFont(self.font())
        f.setPixelSize(28)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QtGui.QColor(self._fg))
        p.drawText(self.rect(), QtCore.Qt.AlignCenter, self._sym)


class Badge(QtWidgets.QLabel):
    def set_status(self, status: str | None) -> None:
        if status is None:
            fg, bg, text = "#8a919f", "#f2f3f5", "检测中"
        else:
            fg, bg = _BADGE.get(status, ("#5b6270", "#f0f1f4"))
            text = _zh(status)
        self.setText(text)
        self.setStyleSheet(
            f"color:{fg};background:{bg};border-radius:13px;padding:3px 14px;"
            "font-weight:600;")


class UnlockDialog(QtWidgets.QDialog):
    """启动口令输入框。"""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"解锁 {APP_DISPLAY}")
        self.setFixedWidth(420)
        self.remaining = 5
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        bg = GlassBackground()
        outer.addWidget(bg)
        lay = QtWidgets.QVBoxLayout(bg)
        lay.setContentsMargins(40, 36, 40, 32)
        lay.setSpacing(0)
        icon = QtWidgets.QLabel()
        icon.setPixmap(_brand_pixmap(64))
        icon.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(icon)
        lay.addSpacing(18)
        t = _label(APP_DISPLAY, "heroTitle")
        t.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(t)
        lay.addSpacing(6)
        s = _label("内部工具，请输入启动口令", "muted")
        s.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(s)
        lay.addSpacing(26)
        self.edit = QtWidgets.QLineEdit()
        self.edit.setEchoMode(QtWidgets.QLineEdit.Password)
        self.edit.setPlaceholderText("启动口令")
        self.edit.setMinimumHeight(46)
        self.edit.returnPressed.connect(self._try)
        lay.addWidget(self.edit)
        lay.addSpacing(8)
        self.err = _label("", None)
        self.err.setStyleSheet("color:#d93026;")
        self.err.setMinimumHeight(24)
        lay.addWidget(self.err)
        lay.addSpacing(8)
        ok = _btn("解锁", "hero", self._try)
        ok.setMinimumHeight(48)
        lay.addWidget(ok)

    def _try(self) -> None:
        if _verify_password(self.edit.text()):
            self.accept()
            return
        self.remaining -= 1
        self.edit.clear()
        if self.remaining <= 0:
            QtWidgets.QMessageBox.critical(self, "已锁定", "口令错误次数过多，软件将退出。")
            self.reject()
            return
        self.err.setText(f"口令不正确，还可以再试 {self.remaining} 次")


# =============================================================================
# 子线程 stdout -> 界面
# =============================================================================
class _EmitStream(io.TextIOBase):
    def __init__(self, emit: Callable[[str], None]) -> None:
        super().__init__()
        self._emit = emit

    def write(self, text: str) -> int:  # type: ignore[override]
        if text:
            self._emit(text)
        return len(text)

    def flush(self) -> None:  # type: ignore[override]
        return None


class Worker(QtCore.QThread):
    output = QtCore.Signal(str)
    done = QtCore.Signal(int, str)

    def __init__(self, fn: Callable[[], int], parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        rc, err = 1, ""
        stream = _EmitStream(self.output.emit)
        try:
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                result = self._fn()
            rc = int(result) if isinstance(result, int) else 0
        except Exception as exc:  # pragma: no cover
            err = f"{type(exc).__name__}: {exc}"
            rc = 1
        self.done.emit(rc, err)


# =============================================================================
# 主窗口
# =============================================================================
class MainWindow(QtWidgets.QMainWindow):
    scan_ready = QtCore.Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.scan_ready.connect(self._apply_scan_ui)
        self.setWindowTitle(APP_DISPLAY)
        self.setWindowIcon(QtGui.QIcon(_brand_pixmap(128)))
        self.resize(1280, 900)
        self.setMinimumSize(1100, 720)
        self._worker: Worker | None = None
        self._path_edits: dict[str, QtWidgets.QLineEdit] = {}
        self._autofixing = False
        self._autofix_attempted = False
        self._last_status: dict = {}
        self._last_paths: dict = {}
        self._rows: dict[str, tuple] = {}
        self._acct_buttons: list[QtWidgets.QPushButton] = []
        self._patch_buttons: list[QtWidgets.QPushButton] = []

        root = GlassBackground()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QtWidgets.QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._build_sidebar())

        main = QtWidgets.QWidget()
        main.setObjectName("main")
        mv = QtWidgets.QVBoxLayout(main)
        mv.setContentsMargins(56, 40, 56, 32)
        mv.setSpacing(20)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self._build_patches_tab())
        self.stack.addWidget(self._build_accounts_tab())
        self.stack.addWidget(self._build_help_tab())
        mv.addWidget(self.stack, 1)
        self.log_card = self._build_log()
        log_wrap = QtWidgets.QHBoxLayout()
        self._log_wrap = log_wrap  # 右边距随滚动条显隐调整，保证与上方卡片对齐
        log_wrap.addWidget(self.log_card)
        mv.addLayout(log_wrap)
        h.addWidget(main, 1)

        self.statusBar().hide()
        self._go(0)
        QtCore.QTimer.singleShot(150, self.rescan)
        if IS_WINDOWS:
            QtCore.QTimer.singleShot(300, self.refresh_accounts)

    def _platform_label(self) -> str:
        return "Windows" if IS_WINDOWS else ("macOS" if IS_MACOS else "Linux")

    # ---- 左侧导航 ---------------------------------------------------------
    def _build_sidebar(self) -> QtWidgets.QWidget:
        side = QtWidgets.QWidget()
        side.setObjectName("sidebar")
        side.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        side.setFixedWidth(256)
        v = QtWidgets.QVBoxLayout(side)
        v.setContentsMargins(22, 34, 22, 26)
        v.setSpacing(6)

        brand = QtWidgets.QHBoxLayout()
        brand.setSpacing(12)
        icon = QtWidgets.QLabel()
        icon.setPixmap(_brand_pixmap(40))
        brand.addWidget(icon)
        bt = QtWidgets.QVBoxLayout()
        bt.setSpacing(0)
        bt.addWidget(_label(APP_DISPLAY, "brand"))
        bt.addWidget(_label("Antigravity 助手", "brandSub"))
        brand.addLayout(bt, 1)
        v.addLayout(brand)
        v.addSpacing(30)

        self._nav_group = QtWidgets.QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons = []
        for i, text in enumerate(("打补丁", "账号管理", "使用帮助")):
            b = _btn(text, "nav")
            b.setCheckable(True)
            b.setMinimumHeight(46)
            b.clicked.connect(lambda _=False, idx=i: self._go(idx))
            self._nav_group.addButton(b, i)
            self._nav_buttons.append(b)
            v.addWidget(b)
        v.addStretch(1)
        v.addWidget(_label("仅限内部使用 · 请勿外传", "sideFoot", wrap=True))
        return side

    def _go(self, idx: int) -> None:
        self._nav_buttons[idx].setChecked(True)
        self.stack.setCurrentIndex(idx)
        self.log_card.setVisible(idx != 2)
        self._align_log()

    def _page(self, title: str, sub: str) -> tuple[QtWidgets.QWidget, QtWidgets.QVBoxLayout]:
        """带滚动的页面骨架，返回 (页面, 内容布局)。"""
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.viewport().setObjectName("pageViewport")
        content = QtWidgets.QWidget()
        content.setObjectName("pageContent")
        lay = QtWidgets.QVBoxLayout(content)
        lay.setContentsMargins(4, 0, 20, 24)
        lay.setSpacing(20)
        lay.addWidget(_label(title, "pageTitle"))
        lay.addWidget(_label(sub, "pageSub", wrap=True))
        lay.addSpacing(4)
        scroll.setWidget(content)
        scroll.verticalScrollBar().rangeChanged.connect(lambda *_: self._align_log())
        return scroll, lay

    def _align_log(self) -> None:
        if not hasattr(self, "_log_wrap"):
            return
        page = self.stack.currentWidget()
        sb = page.verticalScrollBar() if isinstance(page, QtWidgets.QScrollArea) else None
        extra = sb.sizeHint().width() if sb is not None and sb.maximum() > 0 else 0
        self._log_wrap.setContentsMargins(4, 0, 20 + extra, 0)

    # ---- 补丁页 -----------------------------------------------------------
    def _build_patches_tab(self) -> QtWidgets.QWidget:
        page, lay = self._page(
            "打补丁", "解除 Antigravity（反重力）的地区 / 资格限制。原文件会自动备份，随时可还原。")

        # 状态总览卡片
        hero = _card()
        hl = QtWidgets.QHBoxLayout(hero)
        hl.setContentsMargins(34, 28, 34, 28)
        hl.setSpacing(22)
        self.hero_icon = StateIcon()
        hl.addWidget(self.hero_icon)
        ht = QtWidgets.QVBoxLayout()
        ht.setSpacing(4)
        self.hero_title = _label("正在检测…", "heroTitle")
        self.hero_desc = _label("正在查找本机安装的反重力组件", "muted", wrap=True)
        ht.addWidget(self.hero_title)
        ht.addWidget(self.hero_desc)
        hl.addLayout(ht, 1)
        self.btn_restore_all = _btn("全部还原", None,
                                    lambda: self._do_restore(self._found_targets()))
        self.btn_restore_all.setMinimumHeight(48)
        self.btn_patch_all = _btn("一键打补丁", "hero",
                                  lambda: self._do_patch(self._found_targets()))
        self.btn_patch_all.setMinimumHeight(48)
        hl.addWidget(self.btn_restore_all)
        hl.addWidget(self.btn_patch_all)
        lay.addWidget(hero)

        # 组件列表卡片
        comp = _card()
        cl = QtWidgets.QVBoxLayout(comp)
        cl.setContentsMargins(34, 22, 34, 12)
        cl.setSpacing(0)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(_label("组件状态", "sectionTitle"))
        top.addStretch(1)
        self.btn_rescan = _btn("\u21bb  重新检测", "ghost", self.rescan)
        top.addWidget(self.btn_rescan)
        cl.addLayout(top)
        cl.addSpacing(8)
        for target in manager.TARGETS:
            cl.addWidget(_divider())
            row = QtWidgets.QWidget()
            rl = QtWidgets.QHBoxLayout(row)
            rl.setContentsMargins(0, 16, 0, 16)
            rl.setSpacing(20)
            tv = QtWidgets.QVBoxLayout()
            tv.setSpacing(3)
            tv.addWidget(_label(manager.SPEC[target]["name"], "appName"))
            path = _label(EM_DASH, "appPath")
            path.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            path.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            tv.addWidget(path)
            rl.addLayout(tv, 1)
            badge = Badge()
            badge.set_status(None)
            rl.addWidget(badge, 0, QtCore.Qt.AlignVCenter)
            act = _btn("打补丁", None)
            act.setFixedWidth(104)
            act.clicked.connect(lambda _=False, t=target: self._row_action(t))
            rl.addWidget(act, 0, QtCore.Qt.AlignVCenter)
            cl.addWidget(row)
            self._rows[target] = (path, badge, act)
        lay.addWidget(comp)

        # 设置卡片
        st = _card()
        sl = QtWidgets.QVBoxLayout(st)
        sl.setContentsMargins(34, 24, 34, 24)
        sl.setSpacing(14)
        sl.addWidget(_label("设置", "sectionTitle"))
        self.chk_autofix = QtWidgets.QCheckBox("反重力更新后，打开本软件时自动重新打补丁（推荐）")
        self.chk_autofix.setChecked(True)
        sl.addWidget(self.chk_autofix)
        if IS_MACOS:
            sl.addWidget(_label("macOS 的库校验已自动处理，无需额外设置。", "muted", wrap=True))
        self.chk_disable_lv = None

        self.chk_custom = QtWidgets.QCheckBox("手动指定安装路径（自动检测不到时使用）")
        sl.addWidget(self.chk_custom)
        adv = QtWidgets.QWidget()
        adv.setVisible(False)
        self.chk_custom.toggled.connect(adv.setVisible)
        form = QtWidgets.QFormLayout(adv)
        form.setContentsMargins(30, 4, 0, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        for target in manager.TARGETS:
            edit = QtWidgets.QLineEdit()
            edit.setPlaceholderText("留空 = 自动检测")
            browse = _btn("选择…", None, lambda _=False, e=edit: self._browse_into(e))
            roww = QtWidgets.QWidget()
            rl = QtWidgets.QHBoxLayout(roww)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            rl.addWidget(edit, 1)
            rl.addWidget(browse)
            form.addRow(manager.SPEC[target]["name"], roww)
            self._path_edits[target] = edit
        sl.addWidget(adv)
        lay.addWidget(st)
        lay.addStretch(1)

        self._patch_buttons = [self.btn_rescan, self.btn_patch_all, self.btn_restore_all] + \
            [r[2] for r in self._rows.values()]
        return page

    def _browse_into(self, edit: QtWidgets.QLineEdit) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择可执行文件")
        if path:
            edit.setText(path)

    def _found_targets(self) -> list[str]:
        found = [t for t in manager.TARGETS if self._last_paths.get(t)]
        return found or list(manager.TARGETS)

    def _row_action(self, target: str) -> None:
        if self._last_status.get(target) == "patched":
            self._do_restore([target])
        else:
            self._do_patch([target])

    # ---- 账号页 -----------------------------------------------------------
    def _build_accounts_tab(self) -> QtWidgets.QWidget:
        if IS_WINDOWS:
            sub = "保存多个 Google 登录档案，一键切换，并查看配额。"
        elif IS_MACOS:
            sub = "为反重力创建相互隔离的应用档案，可同时登录多个 Google 账号。"
        else:
            sub = "使用谷歌登录写入凭据文件。档案切换与配额查看仅支持 Windows。"
        page, lay = self._page("账号管理", sub)

        card = _card()
        cl = QtWidgets.QVBoxLayout(card)
        cl.setContentsMargins(34, 24, 34, 24)
        cl.setSpacing(14)

        def toolbar(specs) -> QtWidgets.QHBoxLayout:
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(10)
            for label, slot, oid in specs:
                if label is None:
                    row.addStretch(1)
                    continue
                b = _btn(label, oid, slot)
                row.addWidget(b)
                self._acct_buttons.append(b)
            return row

        if IS_WINDOWS:
            top = QtWidgets.QHBoxLayout()
            top.setSpacing(12)
            top.addWidget(_label("作用范围", "sectionTitle"))
            self.scope = QtWidgets.QComboBox()
            self.scope.addItem("CLI + 应用 + 扩展", "cli-app")
            self.scope.addItem("IDE", "ide")
            self.scope.setMinimumWidth(220)
            self.scope.currentIndexChanged.connect(self.refresh_accounts)
            top.addWidget(self.scope)
            top.addStretch(1)
            self.acct_current = _label("当前账号：" + EM_DASH, "muted")
            top.addWidget(self.acct_current)
            cl.addLayout(top)
            cl.addWidget(_divider())
            self.acct_list = QtWidgets.QListWidget()
            self.acct_list.setMinimumHeight(240)
            cl.addWidget(self.acct_list, 1)
            cl.addWidget(_divider())
            cl.addLayout(toolbar((
                ("谷歌登录", self.acct_login, None),
                ("保存当前登录…", self.acct_save, None),
                ("刷新配额", self.acct_usage, None),
                (None, None, None),
                ("重命名…", self.acct_rename, "ghost"),
                ("登出", self.acct_logout, "ghost"),
                ("删除", self.acct_remove, "danger"),
                ("切换到此账号", self.acct_switch, "primary"),
            )))
        elif IS_MACOS:
            top = QtWidgets.QHBoxLayout()
            top.addWidget(_label("应用档案", "sectionTitle"))
            top.addStretch(1)
            b = _btn("\u21bb  刷新", "ghost", self.refresh_accounts)
            self._acct_buttons.append(b)
            top.addWidget(b)
            cl.addLayout(top)
            cl.addWidget(_divider())
            self.acct_list = QtWidgets.QListWidget()
            self.acct_list.setMinimumHeight(240)
            cl.addWidget(self.acct_list, 1)
            cl.addWidget(_divider())
            cl.addLayout(toolbar((
                ("修复", self.mac_repair, None),
                (None, None, None),
                ("打开", self.mac_open, None),
                ("新建档案…", self.mac_create, "primary"),
            )))
        else:
            cl.addWidget(_label("登录后凭据会写入本机的经典凭据文件。", "muted", wrap=True))
            row = toolbar((("谷歌登录", self.acct_login, "primary"), (None, None, None)))
            cl.addLayout(row)
            self.acct_list = None
        lay.addWidget(card)
        lay.addStretch(1)
        return page

    # ---- 使用帮助页 -------------------------------------------------------
    def _build_help_tab(self) -> QtWidgets.QWidget:
        page, lay = self._page("使用帮助", "三步完成，遇到问题先看下面的常见问题。")

        steps_row = QtWidgets.QHBoxLayout()
        steps_row.setSpacing(20)
        steps = [
            ("1", "一键打补丁", "软件会先自动关闭反重力，再写入补丁，不用自己结束进程。"),
            ("2", "确认状态", "组件状态显示绿色「已打补丁」即成功，重新打开反重力即可。"),
            ("3", "需要时还原", "点「全部还原」，从自动备份恢复原始文件。"),
        ]
        for n, title, desc in steps:
            c = _card()
            v = QtWidgets.QVBoxLayout(c)
            v.setContentsMargins(28, 26, 28, 26)
            v.setSpacing(8)
            badge = QtWidgets.QLabel(n)
            badge.setFixedSize(34, 34)
            badge.setAlignment(QtCore.Qt.AlignCenter)
            badge.setStyleSheet(
                f"background:rgba(255,106,0,0.12);color:{ACCENT};border-radius:17px;font-weight:700;")
            v.addWidget(badge)
            v.addSpacing(4)
            v.addWidget(_label(title, "sectionTitle"))
            v.addWidget(_label(desc, "muted", wrap=True))
            v.addStretch(1)
            steps_row.addWidget(c, 1)
        lay.addLayout(steps_row)

        faq = _card()
        fl = QtWidgets.QVBoxLayout(faq)
        fl.setContentsMargins(34, 24, 34, 14)
        fl.setSpacing(0)
        fl.addWidget(_label("常见问题", "sectionTitle"))
        fl.addSpacing(10)
        faqs = [
            ("反重力更新后又不行了？",
             "重新打开本软件即可。默认开启「更新后自动重新打补丁」，检测到被覆盖会自动重打；"
             "也可以随时手动点「一键打补丁」。"),
            ("提示没有权限 / 写入失败？",
             "Windows：右键「以管理员身份运行」。macOS：在「系统设置 → 隐私与安全性 → App 管理」"
             "中允许本软件，然后重启本软件再试。"),
            ("杀毒软件或系统拦截？",
             "补丁会修改程序文件，可能被误报。添加信任或选择「仍要运行」即可。"),
            ("会影响账号或扣费吗？",
             "只处理本地的地区 / 资格校验，不碰服务器鉴权，也不解锁付费功能。"
             "原文件自动备份为 *.agybak，可随时还原。"),
        ]
        for i, (q, a) in enumerate(faqs):
            if i:
                fl.addWidget(_divider())
            item = QtWidgets.QWidget()
            il = QtWidgets.QVBoxLayout(item)
            il.setContentsMargins(0, 14, 0, 14)
            il.setSpacing(6)
            il.addWidget(_label(q, "appName", wrap=True))
            il.addWidget(_label(a, "muted", wrap=True))
            fl.addWidget(item)
        lay.addWidget(faq)
        lay.addStretch(1)
        return page

    # ---- 日志 -------------------------------------------------------------
    def _build_log(self) -> QtWidgets.QWidget:
        card = _card()
        v = QtWidgets.QVBoxLayout(card)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        head = QtWidgets.QHBoxLayout()
        head.setContentsMargins(34, 12, 22, 10)
        head.addWidget(_label("运行日志", "sectionTitle"))
        head.addStretch(1)
        self.btn_log_toggle = _btn("展开", "ghost", lambda: self._toggle_log())
        clear = _btn("清空", "ghost")
        head.addWidget(clear)
        head.addWidget(self.btn_log_toggle)
        v.addLayout(head)
        v.addWidget(_divider())
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setFixedHeight(120)
        clear.clicked.connect(self.log.clear)
        v.addWidget(self.log)
        self.log.setVisible(False)  # 默认收起，执行操作时自动展开
        return card

    def _toggle_log(self, show: bool | None = None) -> None:
        vis = (not self.log.isVisible()) if show is None else show
        self.log.setVisible(vis)
        self.btn_log_toggle.setText("收起" if vis else "展开")

    def _append_log(self, text: str) -> None:
        self.log.moveCursor(QtGui.QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QtGui.QTextCursor.End)

    # ---- 通用 -------------------------------------------------------------
    def _overrides(self) -> dict[str, str | None]:
        return {t: (e.text().strip() or None) for t, e in self._path_edits.items()}

    def _set_busy(self, busy: bool) -> None:
        for b in self._patch_buttons + self._acct_buttons:
            b.setEnabled(not busy)
        if not busy:
            self._refresh_row_buttons()
        if busy:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        else:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _refresh_row_buttons(self) -> None:
        busy = self._worker is not None and self._worker.isRunning()
        for target, (_path, _badge, act) in self._rows.items():
            st = self._last_status.get(target)
            found = bool(self._last_paths.get(target))
            if st == "patched":
                act.setText("还原")
                act.setObjectName("")
            else:
                act.setText("打补丁")
                act.setObjectName("")
            act.setStyle(act.style())
            act.setEnabled(found and not busy)
        any_found = any(self._last_paths.get(t) for t in manager.TARGETS)
        if self._last_paths and not busy:
            self.btn_patch_all.setEnabled(any_found)
            self.btn_restore_all.setEnabled(any_found)

    def _run_async(self, fn: Callable[[], int], after: Callable[[], None] | None = None) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._append_log("\n[忙] 还有操作正在进行\n")
            return
        self._set_busy(True)
        worker = Worker(fn, self)
        self._worker = worker
        worker.output.connect(self._append_log)

        def _finished(rc: int, err: str) -> None:
            if err:
                self._append_log(f"\n[错误] {err}\n")
            self._append_log(f"\n[完成，返回码 {rc}]\n")
            self._worker = None
            self._set_busy(False)
            if after:
                after()

        worker.done.connect(_finished)
        worker.start()

    # ---- 状态总览 ---------------------------------------------------------
    def _update_hero(self) -> None:
        found = [t for t in manager.TARGETS if self._last_paths.get(t)]
        need = [t for t in found if self._last_status.get(t) != "patched"]
        if not found:
            self.hero_icon.set_state("#8a919f", "#f2f3f5", "?")
            self.hero_title.setText("没有检测到反重力")
            self.hero_desc.setText("请先安装 Antigravity；装在非默认位置时，可在下方「设置」里手动指定路径。")
            self.btn_patch_all.setText("一键打补丁")
        elif not need:
            self.hero_icon.set_state("#1a7f37", "#e7f5ec", "\u2713")
            self.hero_title.setText("全部已打补丁")
            self.hero_desc.setText(f"已检测到 {len(found)} 个组件，全部处理完成，可正常使用。")
            self.btn_patch_all.setText("重新打补丁")
        else:
            self.hero_icon.set_state("#c25100", "#fff1e6", "!")
            self.hero_title.setText(f"有 {len(need)} 个组件需要打补丁")
            self.hero_desc.setText("点「一键打补丁」即可，会先自动关闭反重力。")
            self.btn_patch_all.setText("一键打补丁")

    def rescan(self) -> None:
        overrides = self._overrides()

        def work() -> int:
            paths, status = manager.scan(overrides)
            self.scan_ready.emit(paths, status)
            return 0

        self._append_log("正在扫描…\n")
        self._run_async(work)

    def _needs_refix(self, paths: dict, status: dict) -> list[str]:
        out = []
        for t in manager.TARGETS:
            p, s = paths.get(t), status.get(t)
            if p and s == "unpatched":
                with contextlib.suppress(Exception):
                    if os.path.exists(p + manager.BAK):
                        out.append(t)
        return out

    @QtCore.Slot(object, object)
    def _apply_scan_ui(self, paths: dict, status: dict) -> None:
        self._last_paths, self._last_status = dict(paths), dict(status)
        for target, (path_lbl, badge, _act) in self._rows.items():
            p = paths.get(target)
            badge.set_status(status.get(target, "unknown"))
            path_lbl.setText(_middle_elide(p) if p else "未安装或未找到")
            path_lbl.setToolTip(p or "")
        self._update_hero()
        self._refresh_row_buttons()

        # 反重力更新后自动重打（每次程序运行最多自动一次，避免循环）
        if (getattr(self, "chk_autofix", None) and self.chk_autofix.isChecked()
                and not self._autofixing and not self._autofix_attempted):
            refix = self._needs_refix(paths, status)
            if refix:
                self._autofix_attempted = True
                self._autofixing = True
                names = "、".join(manager.SPEC[t]["name"] for t in refix)
                self._toggle_log(True)
                self._append_log(f"\n检测到反重力已更新，正在自动重新打补丁：{names}\n")
                self._run_async(
                    lambda: self._patch_job(refix, self._overrides(), False),
                    after=self._after_autofix)

    def _after_autofix(self) -> None:
        self._autofixing = False
        self.rescan()

    # ---- 打补丁 / 还原 ----------------------------------------------------
    def _patch_job(self, targets: list[str], overrides: dict, disable_lv: bool) -> int:
        _kill_antigravity()
        time.sleep(0.8)
        # macOS 上 Antigravity 属于 Electron 应用，打补丁后重新签名会触发库校验，
        # 必须一并关闭库校验，否则打补丁失败；这里自动处理，用户无需勾选。
        return manager.run("patch", targets, overrides,
                           macos_disable_library_validation=disable_lv or IS_MACOS)

    def _do_patch(self, targets: list[str]) -> None:
        if not targets:
            self._append_log("[提示] 请先选择要操作的应用\n")
            return
        overrides = self._overrides()
        disable_lv = bool(self.chk_disable_lv and self.chk_disable_lv.isChecked())
        names = "、".join(manager.SPEC[t]["name"] for t in targets)
        if QtWidgets.QMessageBox.question(
                self, "打补丁",
                f"将先关闭反重力（Antigravity）程序，再给以下目标打补丁：\n\n{names}\n\n继续吗？"
        ) != QtWidgets.QMessageBox.Yes:
            return
        self.log.clear()
        self._toggle_log(True)
        self._append_log(f"=== 打补丁：{names} ===\n")
        self._run_async(lambda: self._patch_job(targets, overrides, disable_lv),
                        after=self.rescan)

    def _do_restore(self, targets: list[str]) -> None:
        if not targets:
            self._append_log("[提示] 请先选择要操作的应用\n")
            return
        overrides = self._overrides()
        names = "、".join(manager.SPEC[t]["name"] for t in targets)
        self._toggle_log(True)
        self._append_log(f"\n=== 还原：{names} ===\n")
        self._run_async(lambda: manager.run("restore", targets, overrides),
                        after=self.rescan)

    # ---- 账号：Windows ----------------------------------------------------
    def refresh_accounts(self) -> None:
        if IS_WINDOWS:
            scope = self.scope.currentData()
            try:
                cur = manager.current_account(scope)
            except Exception:
                cur = None
            self.acct_current.setText("当前账号：" + (cur or EM_DASH))
            self.acct_list.clear()
            try:
                for name in manager.profile_names(scope):
                    marker = "   " + DOT if name == cur else ""
                    self.acct_list.addItem(f"{name}{marker}")
            except Exception as exc:
                self._append_log(f"[错误] 读取档案失败：{exc}\n")
        elif IS_MACOS:
            self._run_async(lambda: manager.run_accounts(["app", "list"], self._overrides()))

    def _selected_acct(self) -> str | None:
        if not self.acct_list:
            return None
        item = self.acct_list.currentItem()
        return item.text().split("   " + DOT)[0].strip() if item else None

    def _win_scope(self) -> str:
        return self.scope.currentData()

    def acct_usage(self) -> None:
        self._run_async(lambda: manager.run_accounts([self._win_scope(), "usage"], self._overrides()))

    def acct_save(self) -> None:
        name, ok = QtWidgets.QInputDialog.getText(self, "保存当前登录", "档案名称：")
        if ok and name.strip():
            self._run_async(
                lambda: manager.run_accounts([self._win_scope(), "save", name.strip()], self._overrides()),
                after=self.refresh_accounts)

    def acct_switch(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[提示] 请先在列表里选择一个档案\n")
            return
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "use", name], self._overrides()),
            after=self.refresh_accounts)

    def acct_rename(self) -> None:
        old = self._selected_acct()
        if not old:
            self._append_log("[提示] 请先在列表里选择一个档案\n")
            return
        new, ok = QtWidgets.QInputDialog.getText(self, "重命名档案", f"“{old}”的新名称：")
        if ok and new.strip():
            self._run_async(
                lambda: manager.run_accounts([self._win_scope(), "rename", old, new.strip()], self._overrides()),
                after=self.refresh_accounts)

    def acct_remove(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[提示] 请先在列表里选择一个档案\n")
            return
        if QtWidgets.QMessageBox.question(
                self, "删除档案", f"确定删除已保存的档案“{name}”吗？") != QtWidgets.QMessageBox.Yes:
            return
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "rm", name], self._overrides()),
            after=self.refresh_accounts)

    def acct_logout(self) -> None:
        if QtWidgets.QMessageBox.question(
                self, "登出", "确定要登出当前本地会话吗？") != QtWidgets.QMessageBox.Yes:
            return
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "logout"], self._overrides()),
            after=self.refresh_accounts)

    def acct_login(self) -> None:
        self._append_log("\n=== 谷歌登录 ===\n（将打开浏览器窗口）\n")
        self._run_async(
            lambda: manager.run_accounts(
                ["cli-app", "login"], self._overrides(),
                login={"open_browser": True, "port": 0, "timeout": manager._LOGIN_TIMEOUT}),
            after=self.refresh_accounts)

    # ---- 账号：macOS ------------------------------------------------------
    def mac_create(self) -> None:
        name, ok = QtWidgets.QInputDialog.getText(self, "新建档案", "档案名称：")
        if ok and name.strip():
            self._run_async(
                lambda: manager.run_accounts(["app", "create", name.strip()], self._overrides()),
                after=self.refresh_accounts)

    def mac_open(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[提示] 请先在列表里选择一个档案\n")
            return
        self._run_async(lambda: manager.run_accounts(["app", "open", name], self._overrides()))

    def mac_repair(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[提示] 请先在列表里选择一个档案\n")
            return
        self._run_async(
            lambda: manager.run_accounts(["app", "repair", name], self._overrides()),
            after=self.refresh_accounts)


def _load_fonts() -> None:
    for path in sorted(glob.glob(_resource_path(os.path.join("assets", "fonts", "*.ttf")))):
        QtGui.QFontDatabase.addApplicationFont(path)


def _unlock_enabled() -> bool:
    return bool(_UNLOCK_SALT) and bool(_UNLOCK_HASH)


def _verify_password(pw: str) -> bool:
    """校验口令是否与保存的哈希一致（PBKDF2-SHA256，常量时间比较）。"""
    if not _unlock_enabled():
        return True
    try:
        salt = bytes.fromhex(_UNLOCK_SALT)
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, _UNLOCK_ITERS)
        return hmac.compare_digest(dk.hex(), _UNLOCK_HASH)
    except Exception:
        return False


def _require_unlock() -> bool:
    """未设口令则直接放行；否则弹出解锁窗口，最多 5 次，取消或超次则拒绝。"""
    if not _unlock_enabled():
        return True
    return UnlockDialog().exec() == QtWidgets.QDialog.Accepted


def main() -> int:
    QtCore.QCoreApplication.setOrganizationName("agy-manager")
    QtCore.QCoreApplication.setApplicationName(APP_NAME)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    _load_fonts()
    app.setFont(QtGui.QFont("MiSans", 11))
    app.setStyleSheet(APP_QSS)
    if not _require_unlock():
        return 0
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
