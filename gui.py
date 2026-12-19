#!/usr/bin/env python3
"""agy-manager 桌面图形界面。

在 ``manager.py`` 之上套一层 PySide6 (Qt) 窗口，复用命令行/TUI 完全相同的
入口（``scan`` / ``run`` / ``run_accounts``），因此行为与命令行一致，只是把
命令变成了按钮。

开发时直接运行::

    pip install -r requirements-gui.txt
    python gui.py

打包版（PyInstaller）会调用本模块的 ``main()``。
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
from typing import Callable

from PySide6 import QtCore, QtGui, QtWidgets

import manager

APP_NAME = "agy-manager"
APP_SUBTITLE = "Antigravity 环境管理器"

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = not IS_WINDOWS and not IS_MACOS

EM_DASH = "\u2014"
DOT = "\u25cf"

# manager 内部用英文状态字符串；这里映射成中文显示（逻辑仍用英文）。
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
    "patched": "\u2713",
    "unpatched": "\u25cf",
    "unknown": "?",
    "not found": "\u00b7",
    "error": "!",
    manager.HOMEBREW_WRAPPER_STATUS: "!",
    manager.SHELL_WRAPPER_STATUS: "!",
}
# 状态徽章配色：(文字色, 背景色)
_STATUS_COLORS = {
    "patched": ("#0f7b3b", "#e4f5ea"),
    "unpatched": ("#8a5a00", "#fbf0da"),
    "unknown": ("#6d41c8", "#efe9fb"),
    "not found": ("#6b7280", "#eef0f2"),
    "error": ("#c0362c", "#fbe6e4"),
    manager.HOMEBREW_WRAPPER_STATUS: ("#8a5a00", "#fbf0da"),
    manager.SHELL_WRAPPER_STATUS: ("#8a5a00", "#fbf0da"),
}


def _zh(label: str) -> str:
    return STATUS_ZH.get(label, label)


# =============================================================================
# 样式表（现代浅色主题）
# =============================================================================
APP_QSS = """
* { font-family: "Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC",
    "Segoe UI", "Helvetica Neue", sans-serif; font-size: 13px; color: #1f2328; }

QMainWindow, QWidget#central { background: #f4f5f7; }

QLabel#title { font-size: 20px; font-weight: 700; color: #111317; }
QLabel#subtitle { font-size: 13px; color: #8a9099; }
QLabel#platformChip {
    padding: 4px 12px; border-radius: 11px;
    background: #e9eaf2; color: #4b4f66; font-weight: 600;
}

QTabWidget::pane { border: none; top: -1px; }
QTabBar::tab {
    background: transparent; padding: 8px 18px; margin-right: 4px;
    color: #6b7280; font-weight: 600; border: none;
    border-bottom: 2px solid transparent;
}
QTabBar::tab:selected { color: #4f46e5; border-bottom: 2px solid #4f46e5; }
QTabBar::tab:hover:!selected { color: #374151; }

QGroupBox {
    background: #ffffff; border: 1px solid #e4e7eb; border-radius: 12px;
    margin-top: 10px; padding: 14px 14px 12px 14px; font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin; subcontrol-position: top left;
    left: 14px; top: -2px; padding: 0 4px; color: #6b7280;
}

/* 卡片容器 */
QFrame#card {
    background: #ffffff; border: 1px solid #e4e7eb; border-radius: 12px;
}

QTableWidget {
    background: #ffffff; border: 1px solid #e4e7eb; border-radius: 10px;
    gridline-color: transparent; outline: none;
}
QTableWidget::item { padding: 6px 8px; border-bottom: 1px solid #f0f1f3; }
QTableWidget::item:selected { background: #eef2ff; color: #1f2328; }
QHeaderView::section {
    background: #f7f8fa; color: #6b7280; font-weight: 600;
    padding: 8px; border: none; border-bottom: 1px solid #e4e7eb;
}
QTableCornerButton::section { background: #f7f8fa; border: none; }

QListWidget {
    background: #ffffff; border: 1px solid #e4e7eb; border-radius: 10px;
    outline: none; padding: 4px;
}
QListWidget::item { padding: 8px 10px; border-radius: 6px; }
QListWidget::item:selected { background: #eef2ff; color: #3730a3; }
QListWidget::item:hover:!selected { background: #f6f7f9; }

QPushButton {
    background: #ffffff; border: 1px solid #d6dae0; border-radius: 8px;
    padding: 8px 14px; color: #374151; font-weight: 600;
}
QPushButton:hover { background: #f3f4f6; border-color: #c3c9d1; }
QPushButton:pressed { background: #e8eaed; }
QPushButton:disabled { color: #b0b6bd; background: #f6f7f8; border-color: #e7e9ec; }

QPushButton#primary {
    background: #4f46e5; border: 1px solid #4f46e5; color: #ffffff;
}
QPushButton#primary:hover { background: #4338ca; border-color: #4338ca; }
QPushButton#primary:pressed { background: #3730a3; }
QPushButton#danger { color: #c0362c; border-color: #eccbc8; }
QPushButton#danger:hover { background: #fbe6e4; }

QLineEdit, QComboBox {
    background: #ffffff; border: 1px solid #d6dae0; border-radius: 7px;
    padding: 7px 9px; selection-background-color: #4f46e5;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid #4f46e5; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    border: 1px solid #e4e7eb; border-radius: 8px; background: #ffffff;
    selection-background-color: #eef2ff; selection-color: #3730a3; outline: none;
}

QCheckBox { spacing: 8px; color: #374151; }
QCheckBox::indicator {
    width: 17px; height: 17px; border: 1px solid #c3c9d1; border-radius: 5px;
    background: #ffffff;
}
QCheckBox::indicator:checked {
    background: #4f46e5; border-color: #4f46e5;
    image: none;
}

/* 终端风日志面板 */
QPlainTextEdit#log {
    background: #0f1320; color: #d6dbe6; border: 1px solid #1b2030;
    border-radius: 10px; padding: 10px;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas",
        "Menlo", "Noto Sans Mono CJK SC", monospace; font-size: 12px;
    selection-background-color: #3b4254;
}

QStatusBar { color: #8a9099; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #cfd4da; border-radius: 5px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: #b6bcc4; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #cfd4da; border-radius: 5px; min-width: 28px; }
"""


# =============================================================================
# 把子线程里的 stdout 转发到界面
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
    """在后台线程执行一次阻塞的 manager 调用，并把输出流式送回界面。"""

    output = QtCore.Signal(str)
    done = QtCore.Signal(int, str)  # 返回码, 错误信息（无错误为 ""）

    def __init__(self, fn: Callable[[], int], parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        rc = 1
        err = ""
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
        self.resize(960, 760)
        self._worker: Worker | None = None
        self._path_edits: dict[str, QtWidgets.QLineEdit] = {}

        central = QtWidgets.QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        root.addWidget(self._build_header())

        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self._build_patches_tab(), "  补丁  ")
        tabs.addTab(self._build_accounts_tab(), "  账号  ")
        root.addWidget(tabs, 3)

        root.addWidget(self._build_log(), 2)

        self.statusBar().showMessage(f"当前系统：{self._platform_label()}")
        QtCore.QTimer.singleShot(150, self.rescan)
        if IS_WINDOWS:
            QtCore.QTimer.singleShot(300, self.refresh_accounts)

    # ---- 头部 -------------------------------------------------------------
    def _platform_label(self) -> str:
        return "Windows" if IS_WINDOWS else ("macOS" if IS_MACOS else "Linux")

    def _build_header(self) -> QtWidgets.QWidget:
        box = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(box)
        lay.setContentsMargins(2, 2, 2, 0)
        lay.setSpacing(10)
        title = QtWidgets.QLabel(APP_NAME)
        title.setObjectName("title")
        lay.addWidget(title)
        sub = QtWidgets.QLabel(APP_SUBTITLE)
        sub.setObjectName("subtitle")
        lay.addWidget(sub)
        lay.addStretch(1)
        chip = QtWidgets.QLabel(self._platform_label())
        chip.setObjectName("platformChip")
        lay.addWidget(chip)
        return box

    # ---- 补丁页 -----------------------------------------------------------
    def _build_patches_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)
        lay.setContentsMargins(2, 10, 2, 2)
        lay.setSpacing(12)

        self.table = QtWidgets.QTableWidget(len(manager.TARGETS), 3)
        self.table.setHorizontalHeaderLabels(["应用", "状态", "路径"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setMinimumHeight(190)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        hh.setHighlightSections(False)
        for row, target in enumerate(manager.TARGETS):
            name = QtWidgets.QTableWidgetItem("  " + manager.SPEC[target]["name"])
            name.setData(QtCore.Qt.UserRole, target)
            f = name.font()
            f.setWeight(QtGui.QFont.DemiBold)
            name.setFont(f)
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem("\u2026"))
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(""))
        lay.addWidget(self.table, 1)

        # 操作按钮
        btns = QtWidgets.QHBoxLayout()
        btns.setSpacing(8)
        self.btn_rescan = QtWidgets.QPushButton("重新扫描")
        self.btn_rescan.clicked.connect(self.rescan)
        self.btn_patch_sel = QtWidgets.QPushButton("打补丁（选中）")
        self.btn_patch_sel.clicked.connect(lambda: self._do_patch(self._selected_targets()))
        self.btn_restore_sel = QtWidgets.QPushButton("还原（选中）")
        self.btn_restore_sel.clicked.connect(lambda: self._do_restore(self._selected_targets()))
        self.btn_patch_all = QtWidgets.QPushButton("一键打补丁")
        self.btn_patch_all.setObjectName("primary")
        self.btn_patch_all.clicked.connect(lambda: self._do_patch(list(manager.TARGETS)))
        self.btn_restore_all = QtWidgets.QPushButton("一键还原")
        self.btn_restore_all.clicked.connect(lambda: self._do_restore(list(manager.TARGETS)))
        for b in (self.btn_rescan, self.btn_patch_sel, self.btn_restore_sel):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(self.btn_patch_all)
        btns.addWidget(self.btn_restore_all)
        lay.addLayout(btns)

        if IS_MACOS:
            self.chk_disable_lv = QtWidgets.QCheckBox(
                "macOS：关闭库校验（部分 Electron IDE 版本需要）")
            lay.addWidget(self.chk_disable_lv)
        else:
            self.chk_disable_lv = None

        # 自定义路径（可选）
        adv = QtWidgets.QGroupBox("自定义路径（可选，覆盖自动检测）")
        adv.setCheckable(True)
        adv.setChecked(False)
        form = QtWidgets.QFormLayout(adv)
        form.setSpacing(8)
        for target in manager.TARGETS:
            edit = QtWidgets.QLineEdit()
            edit.setPlaceholderText(f"自动检测 {manager.SPEC[target]['name']}")
            browse = QtWidgets.QPushButton("浏览…")
            browse.setFixedWidth(64)
            browse.clicked.connect(lambda _=False, e=edit: self._browse_into(e))
            roww = QtWidgets.QWidget()
            rl = QtWidgets.QHBoxLayout(roww)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(6)
            rl.addWidget(edit, 1)
            rl.addWidget(browse)
            form.addRow(manager.SPEC[target]["name"], roww)
            self._path_edits[target] = edit
        lay.addWidget(adv)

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
        lay.setContentsMargins(2, 10, 2, 2)
        lay.setSpacing(10)
        self._acct_buttons: list[QtWidgets.QPushButton] = []

        if IS_WINDOWS:
            top = QtWidgets.QHBoxLayout()
            top.addWidget(QtWidgets.QLabel("作用域："))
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
            grid.setSpacing(8)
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
            lay.addWidget(QtWidgets.QLabel(
                "macOS：隔离的桌面应用档案 —— 可同时登录多个 Google 账号运行。"))
            self.acct_list = QtWidgets.QListWidget()
            lay.addWidget(self.acct_list, 1)
            grid = QtWidgets.QHBoxLayout()
            grid.setSpacing(8)
            specs = (
                ("刷新列表", self.refresh_accounts, None),
                ("新建档案…", self.mac_create, "primary"),
                ("打开", self.mac_open, None),
                ("修复", self.mac_repair, None),
            )
            for label, slot, oid in specs:
                b = QtWidgets.QPushButton(label)
                if oid:
                    b.setObjectName(oid)
                b.clicked.connect(slot)
                grid.addWidget(b)
                self._acct_buttons.append(b)
            grid.addStretch(1)
            lay.addLayout(grid)
        else:  # Linux
            card = QtWidgets.QFrame()
            card.setObjectName("card")
            cl = QtWidgets.QVBoxLayout(card)
            cl.setContentsMargins(16, 16, 16, 16)
            cl.addWidget(QtWidgets.QLabel(
                "Linux：使用谷歌登录写入经典凭据文件。\n"
                "档案切换与配额监控仅支持 Windows。"))
            b = QtWidgets.QPushButton("谷歌登录")
            b.setObjectName("primary")
            b.clicked.connect(self.acct_login)
            cl.addWidget(b, 0, QtCore.Qt.AlignLeft)
            self._acct_buttons.append(b)
            self.acct_list = None
            lay.addWidget(card)
            lay.addStretch(1)
        return tab

    # ---- 日志 -------------------------------------------------------------
    def _build_log(self) -> QtWidgets.QWidget:
        box = QtWidgets.QGroupBox("输出日志")
        lay = QtWidgets.QVBoxLayout(box)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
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

    # ---- 路径覆盖 ---------------------------------------------------------
    def _overrides(self) -> dict[str, str | None]:
        out: dict[str, str | None] = {}
        for target, edit in self._path_edits.items():
            val = edit.text().strip()
            out[target] = val or None
        return out

    def _selected_targets(self) -> list[str]:
        targets: list[str] = []
        for item in self.table.selectedItems():
            if item.column() == 0:
                targets.append(item.data(QtCore.Qt.UserRole))
        return [t for t in manager.TARGETS if t in set(targets)]

    # ---- 忙碌状态 ---------------------------------------------------------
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

    # ---- 补丁 / 还原 ------------------------------------------------------
    def rescan(self) -> None:
        overrides = self._overrides()

        def work() -> int:
            paths, status = manager.scan(overrides)
            self.scan_ready.emit(paths, status)
            return 0

        self._append_log("正在扫描…\n")
        self._run_async(work)

    @QtCore.Slot(object, object)
    def _apply_scan_ui(self, paths: dict, status: dict) -> None:
        for row, target in enumerate(manager.TARGETS):
            label = status.get(target, "unknown")
            text = f"  {_STATUS_ICON.get(label, '?')}  {_zh(label)}  "
            cell = QtWidgets.QTableWidgetItem(text)
            fg, bg = _STATUS_COLORS.get(label, ("#1f2328", "#eef0f2"))
            cell.setForeground(QtGui.QBrush(QtGui.QColor(fg)))
            cell.setBackground(QtGui.QBrush(QtGui.QColor(bg)))
            cell.setTextAlignment(QtCore.Qt.AlignCenter)
            font = cell.font()
            font.setBold(True)
            cell.setFont(font)
            self.table.setItem(row, 1, cell)
            loc = QtWidgets.QTableWidgetItem("  " + (paths.get(target) or EM_DASH))
            if not paths.get(target):
                loc.setForeground(QtGui.QBrush(QtGui.QColor("#9aa0a8")))
            self.table.setItem(row, 2, loc)

    def _do_patch(self, targets: list[str]) -> None:
        if not targets:
            self._append_log("[提示] 请先选择要操作的应用\n")
            return
        overrides = self._overrides()
        disable_lv = bool(self.chk_disable_lv and self.chk_disable_lv.isChecked())
        names = "、".join(manager.SPEC[t]["name"] for t in targets)
        if QtWidgets.QMessageBox.question(
                self, "打补丁", f"确定给这些目标打补丁吗？\n\n{names}") != QtWidgets.QMessageBox.Yes:
            return
        self._append_log(f"\n=== 打补丁：{names} ===\n")
        self._run_async(
            lambda: manager.run("patch", targets, overrides,
                                macos_disable_library_validation=disable_lv),
            after=self.rescan)

    def _do_restore(self, targets: list[str]) -> None:
        if not targets:
            self._append_log("[提示] 请先选择要操作的应用\n")
            return
        overrides = self._overrides()
        names = "、".join(manager.SPEC[t]["name"] for t in targets)
        self._append_log(f"\n=== 还原：{names} ===\n")
        self._run_async(
            lambda: manager.run("restore", targets, overrides),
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
        if not item:
            return None
        return item.text().split("   " + DOT)[0].strip()

    def _win_scope(self) -> str:
        return self.scope.currentData()

    def acct_usage(self) -> None:
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "usage"], self._overrides()))

    def acct_save(self) -> None:
        name, ok = QtWidgets.QInputDialog.getText(self, "保存当前登录", "档案名称：")
        if ok and name.strip():
            self._run_async(
                lambda: manager.run_accounts([self._win_scope(), "save", name.strip()],
                                             self._overrides()),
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
                lambda: manager.run_accounts([self._win_scope(), "rename", old, new.strip()],
                                             self._overrides()),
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

    # ---- 账号：macOS 桌面档案 --------------------------------------------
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


def main() -> int:
    QtCore.QCoreApplication.setOrganizationName("agy-manager")
    QtCore.QCoreApplication.setApplicationName(APP_NAME)
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
