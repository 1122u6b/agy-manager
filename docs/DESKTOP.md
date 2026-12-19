# agy-manager desktop app (Windows & macOS)

A graphical front-end for `agy-manager`. It is a thin window on top of
`manager.py` and reuses the **exact same code paths** as the CLI/TUI
(`scan`, `run`, `run_accounts`), so behaviour is identical — only the controls
are buttons instead of terminal commands.

| File | Purpose |
| --- | --- |
| `gui.py` | PySide6 (Qt) desktop window. Entry point of the packaged app. |
| `requirements-gui.txt` | GUI-only dependency (`PySide6`). The CLI still needs nothing. |
| `packaging/agy-manager.spec` | PyInstaller recipe → `.exe` (Windows) / `.app` (macOS). |
| `.github/workflows/build-desktop.yml` | CI that builds both and attaches them to a Release. |

The GUI has two tabs:

- **Patches** — a table of the four targets (CLI / App / IDE / Extension) with
  live status, plus *Patch / Restore selected* and *Patch / Restore all*
  buttons, an optional macOS "disable library validation" switch, and optional
  manual path overrides.
- **Accounts** — platform-aware: Windows profile switching + quota, macOS
  isolated desktop profiles, Linux Google sign-in.

All long operations run on a background thread; their output streams into the
**Output** panel at the bottom.

---

## Run from source (any OS)

```bash
pip install -r requirements-gui.txt
python gui.py
```

---

## Automatic builds with GitHub Actions (recommended)

The workflow `.github/workflows/build-desktop.yml` builds on real Windows and
macOS runners (PyInstaller cannot cross-compile, so this is the simplest way to
get all three binaries without owning both machines).

**To cut a release:**

```bash
git tag v1.0.0
git push origin v1.0.0
```

The run builds three bundles and attaches them to a GitHub Release named after
the tag:

- `agy-manager-windows-x64.zip` → `agy-manager.exe`
- `agy-manager-macos-arm64.zip` → `agy-manager.app` (Apple Silicon)
- `agy-manager-macos-x64.zip` → `agy-manager.app` (Intel)

You can also trigger it by hand from the **Actions** tab (**Run workflow**); then
the bundles appear as workflow *artifacts* instead of a Release.

---

## Build locally (one OS at a time)

PyInstaller produces a binary only for the OS it runs on.

**Windows** (PowerShell):

```powershell
pip install -r requirements-gui.txt pyinstaller
pyinstaller packaging/agy-manager.spec --noconfirm
# -> dist\agy-manager.exe
```

**macOS**:

```bash
pip install -r requirements-gui.txt pyinstaller
pyinstaller packaging/agy-manager.spec --noconfirm
# -> dist/agy-manager.app
```

---

## macOS signing & Gatekeeper

The CI ad-hoc signs the `.app` so it is internally consistent, but an ad-hoc
signed app downloaded from the internet is still flagged by Gatekeeper. Users
open it the first time with **right-click → Open**, or you clear quarantine:

```bash
xattr -dr com.apple.quarantine /Applications/agy-manager.app
```

For a double-click-clean app, notarize it with an Apple Developer account
(Developer ID certificate + `xcrun notarytool`). That requires signing secrets
in the repo and is out of scope for the default workflow.

> Note: the app itself re-signs the *Antigravity* binaries it patches (that is
> what `manager.py` already does on macOS). That is unrelated to signing this
> GUI bundle.

---

## Custom icon (optional)

Drop an icon next to the spec and it is picked up automatically:

- `packaging/agy-manager.ico` — Windows
- `packaging/agy-manager.icns` — macOS
