#!/usr/bin/env python3
"""Desktop GUI front-end for agy-manager.

A thin PySide6 window on top of ``manager.py``. It reuses the exact same
entry points the command-line tool uses (``scan``, ``run``, ``run_accounts``)
so behaviour matches the CLI/TUI; the GUI only drives them from buttons and
shows their textual output in a log panel.

Run directly for development::

    pip install -r requirements-gui.txt
    python gui.py

Packaged builds (PyInstaller) launch this module's ``main()``.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import threading
from typing import Any, Callable

from PySide6 import QtCore, QtGui, QtWidgets

import manager

APP_NAME = "agy-manager"
APP_SUBTITLE = "Antigravity environment manager"

# Map manager status strings to display colours (light/dark friendly).
_STATUS_COLOR = {
    "patched": "#1a7f37",
    "unpatched": "#9a6700",
    "unknown": "#8250df",
    "not found": "#6e7781",
    "error": "#cf222e",
    manager.HOMEBREW_WRAPPER_STATUS: "#9a6700",
    manager.SHELL_WRAPPER_STATUS: "#9a6700",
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

IS_WINDOWS = os.name == "nt"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = not IS_WINDOWS and not IS_MACOS


# =============================================================================
# stdout capture -> Qt
# =============================================================================
class _EmitStream(io.TextIOBase):
    """A text stream whose writes are forwarded to a callback (line buffered-ish)."""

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
    """Runs a blocking manager call off the UI thread.

    stdout/stderr are redirected for the duration of the call and streamed to
    the log via the ``output`` signal. Only one worker runs at a time (the UI
    disables action buttons while busy), so process-global stdout redirection
    is safe here.
    """

    output = QtCore.Signal(str)
    done = QtCore.Signal(int, str)  # return code, error message ("" if ok)

    def __init__(self, fn: Callable[[], int], parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401 - QThread entry point
        rc = 1
        err = ""
        stream = _EmitStream(self.output.emit)
        try:
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                result = self._fn()
            rc = int(result) if isinstance(result, int) else 0
        except Exception as exc:  # pragma: no cover - surfaced in the UI
            err = f"{type(exc).__name__}: {exc}"
            rc = 1
        self.done.emit(rc, err)


# =============================================================================
# Main window
# =============================================================================
EM_DASH = "\u2014"
DOT = "\u25cf"


class MainWindow(QtWidgets.QMainWindow):
    scan_ready = QtCore.Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.scan_ready.connect(self._apply_scan_ui)
        self.setWindowTitle(f"{APP_NAME} \u2014 {APP_SUBTITLE}")
        self.resize(900, 680)
        self._worker: Worker | None = None
        self._path_edits: dict[str, QtWidgets.QLineEdit] = {}

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        root.addWidget(self._build_header())

        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self._build_patches_tab(), "Patches")
        tabs.addTab(self._build_accounts_tab(), "Accounts")
        root.addWidget(tabs, 1)

        root.addWidget(self._build_log(), 1)

        self.statusBar().showMessage(f"Platform: {self._platform_label()}")
        QtCore.QTimer.singleShot(150, self.rescan)
        if IS_WINDOWS:
            # Reads credential manager synchronously; safe to run right away.
            QtCore.QTimer.singleShot(300, self.refresh_accounts)

    # ---- header -----------------------------------------------------------
    def _platform_label(self) -> str:
        if IS_WINDOWS:
            return "Windows"
        if IS_MACOS:
            return "macOS"
        return "Linux"

    def _build_header(self) -> QtWidgets.QWidget:
        box = QtWidgets.QWidget()
        lay = QtWidgets.QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        title = QtWidgets.QLabel(f"<b style='font-size:18px'>{APP_NAME}</b>"
                                 f"<span style='color:#6e7781'> &nbsp;{APP_SUBTITLE}</span>")
        lay.addWidget(title)
        lay.addStretch(1)
        chip = QtWidgets.QLabel(self._platform_label())
        chip.setStyleSheet(
            "padding:3px 10px;border-radius:9px;background:#dfe3e8;color:#24292f;font-weight:600;")
        lay.addWidget(chip)
        return box

    # ---- patches tab ------------------------------------------------------
    def _build_patches_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        self.table = QtWidgets.QTableWidget(len(manager.TARGETS), 3)
        self.table.setHorizontalHeaderLabels(["Application", "Status", "Location"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        for row, target in enumerate(manager.TARGETS):
            name = QtWidgets.QTableWidgetItem(manager.SPEC[target]["name"])
            name.setData(QtCore.Qt.UserRole, target)
            self.table.setItem(row, 0, name)
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem("\u2026"))
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(""))
        lay.addWidget(self.table, 1)

        # action buttons
        btns = QtWidgets.QHBoxLayout()
        self.btn_rescan = QtWidgets.QPushButton("Rescan")
        self.btn_rescan.clicked.connect(self.rescan)
        self.btn_patch_sel = QtWidgets.QPushButton("Patch selected")
        self.btn_patch_sel.clicked.connect(lambda: self._do_patch(self._selected_targets()))
        self.btn_restore_sel = QtWidgets.QPushButton("Restore selected")
        self.btn_restore_sel.clicked.connect(lambda: self._do_restore(self._selected_targets()))
        self.btn_patch_all = QtWidgets.QPushButton("Patch all")
        self.btn_patch_all.setStyleSheet("font-weight:600;")
        self.btn_patch_all.clicked.connect(lambda: self._do_patch(list(manager.TARGETS)))
        self.btn_restore_all = QtWidgets.QPushButton("Restore all")
        self.btn_restore_all.clicked.connect(lambda: self._do_restore(list(manager.TARGETS)))
        for b in (self.btn_rescan, self.btn_patch_sel, self.btn_restore_sel):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(self.btn_patch_all)
        btns.addWidget(self.btn_restore_all)
        lay.addLayout(btns)

        if IS_MACOS:
            self.chk_disable_lv = QtWidgets.QCheckBox(
                "Disable library validation on macOS (needed for some Electron IDE builds)")
            lay.addWidget(self.chk_disable_lv)
        else:
            self.chk_disable_lv = None

        # custom paths (optional)
        adv = QtWidgets.QGroupBox("Custom paths (optional \u2014 override autodetection)")
        adv.setCheckable(True)
        adv.setChecked(False)
        form = QtWidgets.QFormLayout(adv)
        for target in manager.TARGETS:
            edit = QtWidgets.QLineEdit()
            edit.setPlaceholderText(f"autodetect {manager.SPEC[target]['name']}")
            browse = QtWidgets.QPushButton("\u2026")
            browse.setFixedWidth(32)
            browse.clicked.connect(lambda _=False, e=edit: self._browse_into(e))
            roww = QtWidgets.QWidget()
            rl = QtWidgets.QHBoxLayout(roww)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.addWidget(edit, 1)
            rl.addWidget(browse)
            form.addRow(f"--path-{target}", roww)
            self._path_edits[target] = edit
        lay.addWidget(adv)

        self._patch_buttons = [
            self.btn_rescan, self.btn_patch_sel, self.btn_restore_sel,
            self.btn_patch_all, self.btn_restore_all,
        ]
        return tab

    def _browse_into(self, edit: QtWidgets.QLineEdit) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select executable")
        if path:
            edit.setText(path)

    # ---- accounts tab -----------------------------------------------------
    def _build_accounts_tab(self) -> QtWidgets.QWidget:
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        if IS_WINDOWS:
            top = QtWidgets.QHBoxLayout()
            top.addWidget(QtWidgets.QLabel("Scope:"))
            self.scope = QtWidgets.QComboBox()
            self.scope.addItem("CLI + App + Extension", "cli-app")
            self.scope.addItem("IDE", "ide")
            self.scope.currentIndexChanged.connect(self.refresh_accounts)
            top.addWidget(self.scope)
            top.addStretch(1)
            lay.addLayout(top)

            self.acct_current = QtWidgets.QLabel("Current: \u2014")
            lay.addWidget(self.acct_current)
            self.acct_list = QtWidgets.QListWidget()
            lay.addWidget(self.acct_list, 1)

            grid = QtWidgets.QHBoxLayout()
            for label, slot in (
                ("Refresh / usage", self.acct_usage),
                ("Save current as\u2026", self.acct_save),
                ("Switch to\u2026", self.acct_switch),
                ("Rename\u2026", self.acct_rename),
                ("Remove", self.acct_remove),
                ("Sign out", self.acct_logout),
                ("Sign in with Google", self.acct_login),
            ):
                b = QtWidgets.QPushButton(label)
                b.clicked.connect(slot)
                grid.addWidget(b)
                self._acct_buttons = getattr(self, "_acct_buttons", [])
                self._acct_buttons.append(b)
            lay.addLayout(grid)
        elif IS_MACOS:
            lay.addWidget(QtWidgets.QLabel(
                "macOS: isolated desktop app profiles (run multiple Google accounts at once)."))
            self.acct_list = QtWidgets.QListWidget()
            lay.addWidget(self.acct_list, 1)
            grid = QtWidgets.QHBoxLayout()
            self._acct_buttons = []
            for label, slot in (
                ("List", self.refresh_accounts),
                ("Create\u2026", self.mac_create),
                ("Open", self.mac_open),
                ("Repair", self.mac_repair),
            ):
                b = QtWidgets.QPushButton(label)
                b.clicked.connect(slot)
                grid.addWidget(b)
                self._acct_buttons.append(b)
            lay.addLayout(grid)
        else:  # Linux
            lay.addWidget(QtWidgets.QLabel(
                "Linux: sign in with Google to write the classic credential file.\n"
                "Profile switching and quota monitoring are Windows-only."))
            self.acct_list = None
            self._acct_buttons = []
            b = QtWidgets.QPushButton("Sign in with Google")
            b.clicked.connect(self.acct_login)
            lay.addWidget(b)
            self._acct_buttons.append(b)
            lay.addStretch(1)
        return tab

    # ---- log --------------------------------------------------------------
    def _build_log(self) -> QtWidgets.QWidget:
        box = QtWidgets.QGroupBox("Output")
        lay = QtWidgets.QVBoxLayout(box)
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        self.log.setFont(font)
        lay.addWidget(self.log)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        clear = QtWidgets.QPushButton("Clear")
        clear.clicked.connect(self.log.clear)
        row.addWidget(clear)
        lay.addLayout(row)
        return box

    def _append_log(self, text: str) -> None:
        self.log.moveCursor(QtGui.QTextCursor.End)
        self.log.insertPlainText(text)
        self.log.moveCursor(QtGui.QTextCursor.End)

    # ---- overrides --------------------------------------------------------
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
        # de-dup, keep TARGETS order
        return [t for t in manager.TARGETS if t in set(targets)]

    # ---- busy state -------------------------------------------------------
    def _set_busy(self, busy: bool) -> None:
        for b in getattr(self, "_patch_buttons", []):
            b.setEnabled(not busy)
        for b in getattr(self, "_acct_buttons", []):
            b.setEnabled(not busy)
        QtWidgets.QApplication.setOverrideCursor(
            QtCore.Qt.WaitCursor) if busy else QtWidgets.QApplication.restoreOverrideCursor()

    def _run_async(self, fn: Callable[[], int], after: Callable[[], None] | None = None) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._append_log("\n[busy] another operation is still running\n")
            return
        self._set_busy(True)
        worker = Worker(fn, self)
        self._worker = worker
        worker.output.connect(self._append_log)

        def _finished(rc: int, err: str) -> None:
            if err:
                self._append_log(f"\n[error] {err}\n")
            self._append_log(f"\n[exit code {rc}]\n")
            self._set_busy(False)
            self._worker = None
            if after:
                after()

        worker.done.connect(_finished)
        worker.start()

    # ---- patch/restore actions -------------------------------------------
    def rescan(self) -> None:
        overrides = self._overrides()

        def work() -> int:
            paths, status = manager.scan(overrides)
            # Emitting a signal from the worker thread is auto-queued onto the UI thread.
            self.scan_ready.emit(paths, status)
            return 0

        self._append_log("Scanning\u2026\n")
        # scan() is quick and returns data; run it in a worker to avoid any UI stall.
        self._run_async(work)

    @QtCore.Slot(object, object)
    def _apply_scan_ui(self, paths: dict, status: dict) -> None:
        for row, target in enumerate(manager.TARGETS):
            label = status.get(target, "unknown")
            cell = QtWidgets.QTableWidgetItem(f"{_STATUS_ICON.get(label, '?')} {label}")
            color = _STATUS_COLOR.get(label)
            if color:
                cell.setForeground(QtGui.QBrush(QtGui.QColor(color)))
            font = cell.font()
            font.setBold(label in ("patched", "error"))
            cell.setFont(font)
            self.table.setItem(row, 1, cell)
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(paths.get(target) or EM_DASH))

    def _do_patch(self, targets: list[str]) -> None:
        if not targets:
            self._append_log("[info] no target selected\n")
            return
        overrides = self._overrides()
        disable_lv = bool(self.chk_disable_lv and self.chk_disable_lv.isChecked())
        names = ", ".join(targets)
        if QtWidgets.QMessageBox.question(
                self, "Patch", f"Patch these targets?\n\n{names}") != QtWidgets.QMessageBox.Yes:
            return
        self._append_log(f"\n=== patch: {names} ===\n")
        self._run_async(
            lambda: manager.run("patch", targets, overrides,
                                macos_disable_library_validation=disable_lv),
            after=self.rescan)

    def _do_restore(self, targets: list[str]) -> None:
        if not targets:
            self._append_log("[info] no target selected\n")
            return
        overrides = self._overrides()
        names = ", ".join(targets)
        self._append_log(f"\n=== restore: {names} ===\n")
        self._run_async(
            lambda: manager.run("restore", targets, overrides),
            after=self.rescan)

    # ---- accounts: windows -----------------------------------------------
    def refresh_accounts(self) -> None:
        if IS_WINDOWS:
            scope = self.scope.currentData()
            try:
                cur = manager.current_account(scope)
            except Exception:
                cur = None
            self.acct_current.setText("Current: " + (cur or EM_DASH))
            self.acct_list.clear()
            try:
                for name in manager.profile_names(scope):
                    marker = " " + DOT if name == cur else ""
                    self.acct_list.addItem(f"{name}{marker}")
            except Exception as exc:
                self._append_log(f"[error] listing profiles: {exc}\n")
        elif IS_MACOS:
            self._run_async(lambda: manager.run_accounts(["app", "list"], self._overrides()))

    def _selected_acct(self) -> str | None:
        if not self.acct_list:
            return None
        item = self.acct_list.currentItem()
        if not item:
            return None
        return item.text().split(" " + DOT)[0].strip()

    def _win_scope(self) -> str:
        return self.scope.currentData()

    def acct_usage(self) -> None:
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "usage"], self._overrides()))

    def acct_save(self) -> None:
        name, ok = QtWidgets.QInputDialog.getText(self, "Save current login", "Profile name:")
        if ok and name.strip():
            self._run_async(
                lambda: manager.run_accounts([self._win_scope(), "save", name.strip()],
                                             self._overrides()),
                after=self.refresh_accounts)

    def acct_switch(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[info] select a profile first\n")
            return
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "use", name], self._overrides()),
            after=self.refresh_accounts)

    def acct_rename(self) -> None:
        old = self._selected_acct()
        if not old:
            self._append_log("[info] select a profile first\n")
            return
        new, ok = QtWidgets.QInputDialog.getText(self, "Rename profile", f"New name for '{old}':")
        if ok and new.strip():
            self._run_async(
                lambda: manager.run_accounts([self._win_scope(), "rename", old, new.strip()],
                                             self._overrides()),
                after=self.refresh_accounts)

    def acct_remove(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[info] select a profile first\n")
            return
        if QtWidgets.QMessageBox.question(
                self, "Remove profile", f"Remove saved profile '{name}'?") != QtWidgets.QMessageBox.Yes:
            return
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "rm", name], self._overrides()),
            after=self.refresh_accounts)

    def acct_logout(self) -> None:
        if QtWidgets.QMessageBox.question(
                self, "Sign out", "Sign out of the current local session?") != QtWidgets.QMessageBox.Yes:
            return
        self._run_async(
            lambda: manager.run_accounts([self._win_scope(), "logout"], self._overrides()),
            after=self.refresh_accounts)

    def acct_login(self) -> None:
        self._append_log("\n=== sign in with Google ===\n(a browser window will open)\n")
        self._run_async(
            lambda: manager.run_accounts(
                ["cli-app", "login"], self._overrides(),
                login={"open_browser": True, "port": 0, "timeout": manager._LOGIN_TIMEOUT}),
            after=self.refresh_accounts)

    # ---- accounts: macOS desktop profiles --------------------------------
    def mac_create(self) -> None:
        name, ok = QtWidgets.QInputDialog.getText(self, "Create profile", "Profile name:")
        if ok and name.strip():
            self._run_async(
                lambda: manager.run_accounts(["app", "create", name.strip()], self._overrides()),
                after=self.refresh_accounts)

    def mac_open(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[info] select a profile first\n")
            return
        self._run_async(lambda: manager.run_accounts(["app", "open", name], self._overrides()))

    def mac_repair(self) -> None:
        name = self._selected_acct()
        if not name:
            self._append_log("[info] select a profile first\n")
            return
        self._run_async(
            lambda: manager.run_accounts(["app", "repair", name], self._overrides()),
            after=self.refresh_accounts)


def main() -> int:
    QtCore.QCoreApplication.setOrganizationName("agy-manager")
    QtCore.QCoreApplication.setApplicationName(APP_NAME)
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
