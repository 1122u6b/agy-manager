#!/usr/bin/env python3
"""agy-manager 桌面图形界面（小米 HyperOS 毛玻璃风格）。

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

APP_NAME = "agy-manager"
APP_SUBTITLE = "Antigravity 环境管理器"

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
# 样式表（小米 HyperOS · 毛玻璃）
# =============================================================================
MI_ORANGE = "#ff6a00"

APP_QSS = """
* {
    font-family: "MiSans", "MiSans VF", "PingFang SC", "HarmonyOS Sans SC",
        "Microsoft YaHei UI", "Noto Sans CJK SC", "Segoe UI", sans-serif;
    font-size: 16px; color: #1b1d22;
}

QLabel#title { font-family: "MiSans Semibold", "MiSans"; font-size: 26px;
    font-weight: 600; color: #15171c; }
QLabel#subtitle { font-size: 16px; color: #9096a0; }
QLabel#platformChip {
    padding: 6px 16px; border-radius: 15px;
    background: rgba(255,255,255,0.7); color: #5a6070; font-weight: 600;
    border: 1px solid rgba(255,255,255,0.8);
}
QLabel#sectionNote { color: #727784; font-size: 16px; }

/* 顶部胶囊标签 */
QTabWidget::pane {
    background: rgba(255,255,255,0.68);
    border: 1px solid rgba(255,255,255,0.75);
    border-radius: 22px; top: 6px;
}
QTabBar::tab {
    background: rgba(255,255,255,0.55); color: #6b7280;
    padding: 9px 26px; margin-right: 8px; border-radius: 16px;
    font-weight: 600; border: 1px solid rgba(255,255,255,0.6);
}
QTabBar::tab:selected { background: %(orange)s; color: #ffffff; border-color: %(orange)s; }
QTabBar::tab:hover:!selected { background: rgba(255,255,255,0.85); color: #3a3f4a; }

QFrame#glass, QFrame#card {
    background: rgba(255,255,255,0.72);
    border: 1px solid rgba(255,255,255,0.8); border-radius: 20px;
}

QTableWidget {
    background: rgba(255,255,255,0.55); border: 1px solid rgba(255,255,255,0.7);
    border-radius: 16px; gridline-color: transparent; outline: none;
}
QTableWidget::item { padding: 10px 10px; border-bottom: 1px solid rgba(0,0,0,0.05); }
QTableWidget::item:selected { background: rgba(255,106,0,0.10); color: #1b1d22; }
QHeaderView::section {
    background: transparent; color: #8a9099; font-weight: 600;
    padding: 10px; border: none; border-bottom: 1px solid rgba(0,0,0,0.07);
}
QTableCornerButton::section { background: transparent; border: none; }

QListWidget {
    background: rgba(255,255,255,0.55); border: 1px solid rgba(255,255,255,0.7);
    border-radius: 16px; outline: none; padding: 6px;
}
QListWidget::item { padding: 11px 12px; border-radius: 12px; }
QListWidget::item:selected { background: rgba(255,106,0,0.14); color: #c2470a; }
QListWidget::item:hover:!selected { background: rgba(255,255,255,0.7); }

QPushButton {
    background: rgba(255,255,255,0.85); border: 1px solid rgba(0,0,0,0.08);
    border-radius: 14px; padding: 11px 20px; color: #2b2f38; font-weight: 600;
}
QPushButton:hover { background: #ffffff; border-color: rgba(0,0,0,0.14); }
QPushButton:pressed { background: #f0f1f4; }
QPushButton:disabled { color: #b6bbc2; background: rgba(255,255,255,0.5); }

QPushButton#primary {
    background: %(orange)s; border: 1px solid %(orange)s; color: #ffffff;
    padding: 11px 22px;
}
QPushButton#primary:hover { background: #ff7d1f; border-color: #ff7d1f; }
QPushButton#primary:pressed { background: #e85f00; }
QPushButton#danger { color: #e5484d; border-color: rgba(229,72,77,0.35); }
QPushButton#danger:hover { background: rgba(229,72,77,0.1); }

QLineEdit, QComboBox {
    background: rgba(255,255,255,0.9); border: 1px solid rgba(0,0,0,0.1);
    border-radius: 12px; padding: 10px 12px; selection-background-color: %(orange)s;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid %(orange)s; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox QAbstractItemView {
    border: 1px solid rgba(0,0,0,0.1); border-radius: 14px; background: #ffffff;
    selection-background-color: rgba(255,106,0,0.12); selection-color: #c2470a;
    outline: none; padding: 4px;
}

QCheckBox { spacing: 10px; color: #3a3f4a; }
QCheckBox::indicator {
    width: 20px; height: 20px; border: 1px solid #c3c9d1; border-radius: 6px;
    background: #ffffff;
}
QCheckBox::indicator:checked { background: %(orange)s; border-color: %(orange)s; }

QPlainTextEdit#log {
    background: rgba(22,24,32,0.9); color: #d7dbe6;
    border: 1px solid rgba(255,255,255,0.12); border-radius: 18px; padding: 14px;
    font-family: "JetBrains Mono", "Cascadia Code", "Consolas", "Menlo",
        "Noto Sans Mono CJK SC", monospace; font-size: 15px;
    selection-background-color: #3b4254;
}

QGroupBox {
    background: transparent; border: none; margin-top: 8px;
    font-weight: 600; color: #6b7280;
}
QGroupBox::title { subcontrol-origin: margin; left: 4px; padding: 0 4px; }

QStatusBar { color: #8a9099; background: transparent; }
QScrollArea { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 3px; }
QScrollBar::handle:vertical { background: rgba(0,0,0,0.18); border-radius: 6px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: rgba(0,0,0,0.28); }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 3px; }
QScrollBar::handle:horizontal { background: rgba(0,0,0,0.18); border-radius: 6px; min-width: 30px; }
""" % {"orange": MI_ORANGE}


# =============================================================================
# 毛玻璃弥散光背景
# =============================================================================
class GlassBackground(QtWidgets.QWidget):
    def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        r = self.rect()
        base = QtGui.QLinearGradient(0, 0, 0, r.height())
        base.setColorAt(0.0, QtGui.QColor("#eef1f7"))
        base.setColorAt(1.0, QtGui.QColor("#e6eaf2"))
        p.fillRect(r, base)
        w, h = r.width(), r.height()
        blobs = [
            (w * 0.12, h * 0.05, max(w, h) * 0.55, QtGui.QColor(255, 150, 70, 70)),
            (w * 0.95, h * 0.18, max(w, h) * 0.6, QtGui.QColor(120, 155, 255, 60)),
            (w * 0.80, h * 1.0, max(w, h) * 0.65, QtGui.QColor(180, 130, 255, 55)),
            (w * 0.30, h * 0.95, max(w, h) * 0.5, QtGui.QColor(90, 210, 200, 45)),
        ]
        for cx, cy, rad, col in blobs:
            rg = QtGui.QRadialGradient(cx, cy, rad)
            rg.setColorAt(0.0, col)
            edge = QtGui.QColor(col)
            edge.setAlpha(0)
            rg.setColorAt(1.0, edge)
            p.fillRect(r, rg)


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
        self.setWindowTitle(f"{APP_NAME} \u00b7 {APP_SUBTITLE}")
        self.resize(1060, 900)
        self.setMinimumSize(900, 720)
        self._worker: Worker | None = None
        self._path_edits: dict[str, QtWidgets.QLineEdit] = {}
        self._autofixing = False
        self._autofix_attempted = False

        central = GlassBackground()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(14)

        root.addWidget(self._build_header())

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_patches_tab(), "  补丁  ")
        self.tabs.addTab(self._build_accounts_tab(), "  账号  ")
        self.tabs.addTab(self._build_help_tab(), "  使用帮助  ")
        root.addWidget(self.tabs, 3)

        root.addWidget(self._build_log(), 2)

        self.statusBar().showMessage(f"当前系统：{self._platform_label()}")
        QtCore.QTimer.singleShot(150, self.rescan)
        if IS_WINDOWS:
            QtCore.QTimer.singleShot(300, self.refresh_accounts)

    def _platform_label(self) -> str:
        return "Windows" if IS_WINDOWS else ("macOS" if IS_MACOS else "Linux")

    # ---- 头部 -------------------------------------------------------------
    def _build_header(self) -> QtWidgets.QWidget:
        box = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(box)
        lay.setContentsMargins(6, 2, 6, 0)
        lay.setSpacing(12)
        title = QtWidgets.QLabel(APP_NAME)
        title.setObjectName("title")
        lay.addWidget(title)
        sub = QtWidgets.QLabel(APP_SUBTITLE)
        sub.setObjectName("subtitle")
        sub.setAlignment(QtCore.Qt.AlignBottom)
        lay.addWidget(sub)
        lay.addStretch(1)
        chip = QtWidgets.QLabel(self._platform_label())
        chip.setObjectName("platformChip")
        lay.addWidget(chip)
        return box

    # ---- 补丁页 -----------------------------------------------------------
    def _build_patches_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        tab_lay = QtWidgets.QVBoxLayout(tab)
        tab_lay.setContentsMargins(0, 0, 0, 0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        scroll.viewport().setStyleSheet("background:transparent;")
        tab_lay.addWidget(scroll)
        content = QtWidgets.QWidget()
        content.setStyleSheet("background:transparent;")
        lay = QtWidgets.QVBoxLayout(content)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(14)
        scroll.setWidget(content)

        self.table = QtWidgets.QTableWidget(len(manager.TARGETS), 3)
        self.table.setHorizontalHeaderLabels(["应用", "状态", "路径"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(54)
        self.table.horizontalHeader().setFixedHeight(44)
        self.table.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self.table.setFixedHeight(len(manager.TARGETS) * 54 + 48)
        self.table.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Fixed)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(QtCore.Qt.NoFocus)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.Fixed)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        hh.setHighlightSections(False)
        self.table.setColumnWidth(1, 165)
        for row, target in enumerate(manager.TARGETS):
            name = QtWidgets.QTableWidgetItem("  " + manager.SPEC[target]["name"])
            name.setData(QtCore.Qt.UserRole, target)
            f = name.font()
            f.setWeight(QtGui.QFont.DemiBold)
            name.setFont(f)
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(""))
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(""))
        pal = self.table.palette()
        pal.setColor(QtGui.QPalette.Highlight, QtGui.QColor(255, 106, 0, 36))
        pal.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor("#1b1d22"))
        self.table.setPalette(pal)
        lay.addWidget(self.table)

        btns = QtWidgets.QHBoxLayout()
        btns.setSpacing(10)
        self.btn_rescan = QtWidgets.QPushButton("重新扫描")
        self.btn_rescan.clicked.connect(self.rescan)
        self.btn_restore_sel = QtWidgets.QPushButton("还原（选中）")
        self.btn_restore_sel.clicked.connect(lambda: self._do_restore(self._selected_targets()))
        self.btn_restore_all = QtWidgets.QPushButton("一键还原")
        self.btn_restore_all.clicked.connect(lambda: self._do_restore(list(manager.TARGETS)))
        self.btn_patch_sel = QtWidgets.QPushButton("打补丁（选中）")
        self.btn_patch_sel.clicked.connect(lambda: self._do_patch(self._selected_targets()))
        self.btn_patch_all = QtWidgets.QPushButton("一键打补丁")
        self.btn_patch_all.setObjectName("primary")
        self.btn_patch_all.clicked.connect(lambda: self._do_patch(list(manager.TARGETS)))
        for b in (self.btn_rescan, self.btn_restore_sel, self.btn_restore_all):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(self.btn_patch_sel)
        btns.addWidget(self.btn_patch_all)
        lay.addLayout(btns)

        self.chk_autofix = QtWidgets.QCheckBox("反重力更新后，打开软件自动重新打补丁")
        self.chk_autofix.setChecked(True)
        lay.addWidget(self.chk_autofix)

        if IS_MACOS:
            lv_tip = QtWidgets.QLabel(
                "macOS：已自动处理库校验（Electron 应用必需），无需手动设置")
            lv_tip.setStyleSheet("color:#8a9099;")
            lay.addWidget(lv_tip)
        self.chk_disable_lv = None

        adv = QtWidgets.QGroupBox("自定义路径（可选，覆盖自动检测）")
        adv.setCheckable(True)
        adv.setChecked(False)
        adv_outer = QtWidgets.QVBoxLayout(adv)
        adv_outer.setContentsMargins(0, 6, 0, 0)
        adv_inner = QtWidgets.QWidget()
        adv_inner.setVisible(False)
        adv.toggled.connect(adv_inner.setVisible)
        adv_outer.addWidget(adv_inner)
        form = QtWidgets.QFormLayout(adv_inner)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(10)
        for target in manager.TARGETS:
            edit = QtWidgets.QLineEdit()
            edit.setPlaceholderText(f"自动检测 {manager.SPEC[target]['name']}")
            browse = QtWidgets.QPushButton("浏览…")
            browse.setFixedWidth(78)
            browse.clicked.connect(lambda _=False, e=edit: self._browse_into(e))
            roww = QtWidgets.QWidget()
            rl = QtWidgets.QHBoxLayout(roww)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            rl.addWidget(edit, 1)
            rl.addWidget(browse)
            form.addRow(manager.SPEC[target]["name"], roww)
            self._path_edits[target] = edit
        lay.addWidget(adv)
        lay.addStretch(1)

        self._patch_buttons = [
            self.btn_rescan, self.btn_patch_sel, self.btn_restore_sel,
            self.btn_patch_all, self.btn_restore_all,
        ]
        return tab

    def _browse_into(self, edit: QtWidgets.QLineEdit) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择可执行文件")
        if path:
            edit.setText(path)

    # ---- 账号页 -----------------------------------------------------------
    def _build_accounts_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)
        lay.setContentsMargins(18, 18, 18, 18)
        lay.setSpacing(12)
        self._acct_buttons: list[QtWidgets.QPushButton] = []

        if IS_WINDOWS:
            top = QtWidgets.QHBoxLayout()
            lbl = QtWidgets.QLabel("作用域：")
            top.addWidget(lbl)
            self.scope = QtWidgets.QComboBox()
            self.scope.addItem("CLI + 应用 + 扩展", "cli-app")
            self.scope.addItem("IDE", "ide")
            self.scope.currentIndexChanged.connect(self.refresh_accounts)
            top.addWidget(self.scope)
            top.addStretch(1)
            lay.addLayout(top)

            self.acct_current = QtWidgets.QLabel("当前账号：" + EM_DASH)
            lay.addWidget(self.acct_current)
            self.acct_list = QtWidgets.QListWidget()
            lay.addWidget(self.acct_list, 1)

            grid = QtWidgets.QHBoxLayout()
            grid.setSpacing(10)
            specs = (
                ("刷新 / 配额", self.acct_usage, None),
                ("保存当前登录…", self.acct_save, None),
                ("切换到…", self.acct_switch, "primary"),
                ("重命名…", self.acct_rename, None),
                ("删除", self.acct_remove, "danger"),
                ("登出", self.acct_logout, None),
                ("谷歌登录", self.acct_login, None),
            )
            for label, slot, oid in specs:
                b = QtWidgets.QPushButton(label)
                if oid:
                    b.setObjectName(oid)
                b.clicked.connect(slot)
                grid.addWidget(b)
                self._acct_buttons.append(b)
            lay.addLayout(grid)
        elif IS_MACOS:
            note = QtWidgets.QLabel("macOS：隔离的桌面应用档案 —— 可同时登录多个 Google 账号运行。")
            note.setObjectName("sectionNote")
            lay.addWidget(note)
            self.acct_list = QtWidgets.QListWidget()
            lay.addWidget(self.acct_list, 1)
            grid = QtWidgets.QHBoxLayout()
            grid.setSpacing(10)
            specs = (("刷新列表", self.refresh_accounts, None),
                     ("新建档案…", self.mac_create, "primary"),
                     ("打开", self.mac_open, None), ("修复", self.mac_repair, None))
            for label, slot, oid in specs:
                b = QtWidgets.QPushButton(label)
                if oid:
                    b.setObjectName(oid)
                b.clicked.connect(slot)
                grid.addWidget(b)
                self._acct_buttons.append(b)
            grid.addStretch(1)
            lay.addLayout(grid)
        else:
            note = QtWidgets.QLabel(
                "Linux：使用谷歌登录写入经典凭据文件。\n档案切换与配额监控仅支持 Windows。")
            note.setObjectName("sectionNote")
            lay.addWidget(note)
            b = QtWidgets.QPushButton("谷歌登录")
            b.setObjectName("primary")
            b.clicked.connect(self.acct_login)
            lay.addWidget(b, 0, QtCore.Qt.AlignLeft)
            self._acct_buttons.append(b)
            self.acct_list = None
            lay.addStretch(1)
        return tab

    # ---- 使用帮助页 -------------------------------------------------------
    def _build_help_tab(self) -> QtWidgets.QWidget:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(inner)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)

        lay.addWidget(self._help_heading("三步上手"))
        steps = [
            ("1", "打补丁", "点「一键打补丁」。软件会<b>先自动关闭反重力</b>（Antigravity）"
                  "的程序和后台进程，再写入补丁——你不用自己去任务管理器结束进程。"),
            ("2", "完成", "状态变为绿色「已打补丁」即成功。重新打开反重力即可正常跳转浏览器登录。"),
            ("3", "还原", "想恢复原状时点「一键还原」，会从自动备份（*.agybak）还原原始文件。"),
        ]
        for n, title, desc in steps:
            lay.addWidget(self._help_step(n, title, desc))

        lay.addSpacing(6)
        lay.addWidget(self._help_heading("常见问题"))
        faqs = [
            ("反重力更新后又不行了怎么办？",
             "重新打开本软件即可——默认开启「更新后自动重新打补丁」，"
             "检测到被更新覆盖会自动重打一次。也可随时手动点「一键打补丁」。"),
            ("提示没有权限 / 写入失败？",
             "Windows 右键以管理员身份运行；macOS 在「系统设置 → 隐私与安全性 → App 管理」"
             "里允许本软件修改应用，改完重启软件再试。"),
            ("杀毒软件 / SmartScreen 报警？",
             "补丁工具会修改程序文件，可能被误报。本软件开源、可自行编译，"
             "添加信任或点「仍要运行」即可。"),
            ("会影响账号或扣费吗？",
             "补丁只处理本地的「地域/资格」校验，不触碰服务器鉴权，也不解锁付费功能。"
             "原文件自动备份为 *.agybak，可随时一键还原。"),
        ]
        for q, a in faqs:
            lay.addWidget(self._help_faq(q, a))
        lay.addStretch(1)

        scroll.setWidget(inner)
        return scroll

    def _help_heading(self, text: str) -> QtWidgets.QLabel:
        lbl = QtWidgets.QLabel(text)
        lbl.setStyleSheet('font-family:"MiSans Semibold","MiSans";font-size:19px;'
                          'font-weight:600;color:#15171c;')
        return lbl

    def _help_step(self, num: str, title: str, desc: str) -> QtWidgets.QFrame:
        card = QtWidgets.QFrame()
        card.setObjectName("card")
        lay = QtWidgets.QHBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(16)
        badge = QtWidgets.QLabel(num)
        badge.setFixedSize(40, 40)
        badge.setAlignment(QtCore.Qt.AlignCenter)
        badge.setStyleSheet(
            f"background:{MI_ORANGE};color:#fff;border-radius:20px;"
            f'font-family:"MiSans Semibold";font-size:19px;font-weight:600;')
        lay.addWidget(badge, 0, QtCore.Qt.AlignTop)
        box = QtWidgets.QVBoxLayout()
        box.setSpacing(4)
        t = QtWidgets.QLabel(title)
        t.setStyleSheet('font-family:"MiSans Semibold","MiSans";font-size:17px;'
                        'font-weight:600;color:#15171c;')
        d = QtWidgets.QLabel(desc)
        d.setWordWrap(True)
        d.setStyleSheet("color:#4a4f59;font-size:16px;line-height:150%;")
        box.addWidget(t)
        box.addWidget(d)
        lay.addLayout(box, 1)
        return card

    def _help_faq(self, q: str, a: str) -> QtWidgets.QFrame:
        card = QtWidgets.QFrame()
        card.setObjectName("card")
        lay = QtWidgets.QVBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(6)
        qq = QtWidgets.QLabel("Q  " + q)
        qq.setWordWrap(True)
        qq.setStyleSheet('font-family:"MiSans Semibold","MiSans";font-size:16px;'
                         'font-weight:600;color:#15171c;')
        aa = QtWidgets.QLabel(a)
        aa.setWordWrap(True)
        aa.setStyleSheet("color:#4a4f59;font-size:16px;")
        lay.addWidget(qq)
        lay.addWidget(aa)
        return card

    # ---- 日志 -------------------------------------------------------------
    def _build_log(self) -> QtWidgets.QWidget:
        box = QtWidgets.QGroupBox("输出日志")
        lay = QtWidgets.QVBoxLayout(box)
        lay.setContentsMargins(2, 12, 2, 2)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setMaximumHeight(230)
        lay.addWidget(self.log)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        clear = QtWidgets.QPushButton("清空")
        clear.clicked.connect(self.log.clear)
        row.addWidget(clear)
        lay.addLayout(row)
        return box

    def _append_log(self, text: str) -> None:
        self.log.moveCursor(QtGui.QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QtGui.QTextCursor.End)

    # ---- 通用 -------------------------------------------------------------
    def _overrides(self) -> dict[str, str | None]:
        return {t: (e.text().strip() or None) for t, e in self._path_edits.items()}

    def _selected_targets(self) -> list[str]:
        targets = [item.data(QtCore.Qt.UserRole)
                   for item in self.table.selectedItems() if item.column() == 0]
        return [t for t in manager.TARGETS if t in set(targets)]

    def _set_busy(self, busy: bool) -> None:
        for b in getattr(self, "_patch_buttons", []):
            b.setEnabled(not busy)
        for b in getattr(self, "_acct_buttons", []):
            b.setEnabled(not busy)
        if busy:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        else:
            QtWidgets.QApplication.restoreOverrideCursor()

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
            self._set_busy(False)
            self._worker = None
            if after:
                after()

        worker.done.connect(_finished)
        worker.start()

    # ---- 扫描 -------------------------------------------------------------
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
        for row, target in enumerate(manager.TARGETS):
            label = status.get(target, "unknown")
            fg = _STATUS_COLORS.get(label, ("#1b1d22", ""))[0]
            cell = QtWidgets.QTableWidgetItem(f"{_STATUS_ICON.get(label, '?')}  {_zh(label)}")
            cell.setTextAlignment(QtCore.Qt.AlignCenter)
            cell.setForeground(QtGui.QBrush(QtGui.QColor(fg)))
            fnt = cell.font()
            fnt.setBold(True)
            cell.setFont(fnt)
            self.table.setItem(row, 1, cell)
            loc = QtWidgets.QTableWidgetItem("  " + (paths.get(target) or EM_DASH))
            if not paths.get(target):
                loc.setForeground(QtGui.QBrush(QtGui.QColor("#9aa0a8")))
            self.table.setItem(row, 2, loc)

        # 反重力更新后自动重打（每次程序运行最多自动一次，避免循环）
        if (getattr(self, "chk_autofix", None) and self.chk_autofix.isChecked()
                and not self._autofixing and not self._autofix_attempted):
            refix = self._needs_refix(paths, status)
            if refix:
                self._autofix_attempted = True
                self._autofixing = True
                names = "、".join(manager.SPEC[t]["name"] for t in refix)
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
        self._append_log(f"=== 打补丁：{names} ===\n")
        self._run_async(lambda: self._patch_job(targets, overrides, disable_lv),
                        after=self.rescan)

    def _do_restore(self, targets: list[str]) -> None:
        if not targets:
            self._append_log("[提示] 请先选择要操作的应用\n")
            return
        overrides = self._overrides()
        names = "、".join(manager.SPEC[t]["name"] for t in targets)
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
    """未设口令则直接放行；否则弹窗要求输入，最多 5 次，取消或超次则拒绝。"""
    if not _unlock_enabled():
        return True
    for remaining in range(5, 0, -1):
        pw, ok = QtWidgets.QInputDialog.getText(
            None, f"解锁 {APP_NAME}", "请输入启动口令：",
            QtWidgets.QLineEdit.Password)
        if not ok:
            return False  # 用户点了取消
        if _verify_password(pw):
            return True
        if remaining - 1 > 0:
            QtWidgets.QMessageBox.warning(
                None, "口令错误", f"口令不正确，还可以再试 {remaining - 1} 次。")
    QtWidgets.QMessageBox.critical(
        None, "已锁定", "口令错误次数过多，软件将退出。")
    return False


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
