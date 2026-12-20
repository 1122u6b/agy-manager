#!/bin/bash
# =============================================================================
#  反重力管理器 · Mac 一键打包脚本
#  用法：把本文件下载到「下载」文件夹后，在「终端」里粘贴下面这行并回车：
#        bash ~/Downloads/setup-agy-mac.txt
#  脚本会自动：下载最新代码 → 让你设置启动口令 → 打包成带图标的 App
#            → 安装到「应用程序」→ 生成一个可发给别人的 DMG 安装包。
#  全程不用懂代码，按提示操作即可。
# =============================================================================
set -e

RED=$'\033[31m'; GRN=$'\033[32m'; YEL=$'\033[33m'; BLD=$'\033[1m'; RST=$'\033[0m'
say()  { echo "${GRN}${BLD}▶ $*${RST}"; }
warn() { echo "${YEL}  $*${RST}"; }
die()  { echo "${RED}${BLD}✗ $*${RST}"; exit 1; }

APP_DISPLAY="反重力管理器"
BUILD="$HOME/Downloads/agy-build"
SRC="$BUILD/src"
OUT="$HOME/Downloads"
TARBALL_URL="https://codeload.github.com/1122u6b/agy-manager/tar.gz/refs/heads/main"

echo ""
echo "${BLD}============================================${RST}"
echo "${BLD}   反重力管理器 · Mac 打包程序${RST}"
echo "${BLD}============================================${RST}"
echo ""

# --- 0) 基础检查 -------------------------------------------------------------
[ "$(uname)" = "Darwin" ] || die "这个脚本只能在 Mac 上运行。"
command -v python3 >/dev/null 2>&1 || die "没检测到 python3。请先从 https://www.python.org 安装 Python 3，再重跑本脚本。"
command -v curl >/dev/null 2>&1 || die "没检测到 curl（Mac 一般自带，异常请联系开发者）。"
PYV=$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')
say "使用 Python $PYV"

# --- 1) 下载最新代码 ---------------------------------------------------------
say "下载最新代码…"
rm -rf "$BUILD"
mkdir -p "$SRC"
# 网络不稳也能重试；tar.gz 为单文件下载，比 git 更稳
curl -fL --retry 5 --retry-delay 2 --retry-all-errors \
     -o "$BUILD/agy.tar.gz" "$TARBALL_URL" \
  || die "下载代码失败，请检查网络后重试。"
tar -xzf "$BUILD/agy.tar.gz" -C "$SRC" --strip-components=1 \
  || die "解压代码失败。"
[ -f "$SRC/gui.py" ] && [ -f "$SRC/packaging/agy-manager.spec" ] \
  || die "下载的代码不完整。"
say "代码就绪"

# --- 2) 准备打包环境（独立虚拟环境，不污染系统）------------------------------
say "准备打包环境（首次较慢，请耐心等待）…"
VENV="$BUILD/venv"
python3 -m venv "$VENV" || die "创建虚拟环境失败。"
# shellcheck disable=SC1091
source "$VENV/bin/activate"
python -m pip install --upgrade pip >/dev/null 2>&1 || true
python -m pip install "PySide6>=6.6" pyinstaller >/dev/null \
  || die "安装打包依赖失败（PySide6 / pyinstaller），请检查网络后重试。"
say "打包环境就绪"

# --- 3) 设置启动口令（明文只在你本机输入，不会上传、不写进文件）--------------
echo ""
echo "${BLD}----- 设置启动口令 -----${RST}"
warn "这一步给软件设一个开机口令，别人没有口令打不开（防止被转发到外部）。"
warn "输入时屏幕不显示字符，是正常的；直接回车留空 = 不设口令。"
( cd "$SRC" && python set_password.py ) || die "设置口令失败。"

# --- 4) 打包 -----------------------------------------------------------------
say "开始打包（约 1~3 分钟）…"
( cd "$SRC" && pyinstaller packaging/agy-manager.spec --noconfirm --clean ) \
  || die "打包失败。请把终端里红色的报错截图发给开发者。"
RAW_APP="$SRC/dist/agy-manager.app"
[ -d "$RAW_APP" ] || die "没有生成 App，打包可能未完成。"

# 改成中文名、清除隔离标记（让本机可双击直接打开）
APP="$SRC/dist/${APP_DISPLAY}.app"
rm -rf "$APP"
mv "$RAW_APP" "$APP"
xattr -cr "$APP" 2>/dev/null || true
say "App 打包完成：${APP_DISPLAY}.app"

# --- 5) 安装到「应用程序」----------------------------------------------------
TARGET="/Applications/${APP_DISPLAY}.app"
say "安装到「应用程序」…"
rm -rf "$TARGET" 2>/dev/null || true
if ditto "$APP" "$TARGET" 2>/dev/null; then
  xattr -cr "$TARGET" 2>/dev/null || true
  INSTALLED="$TARGET"
  say "已安装到「应用程序」，启动台 / 应用程序里就能看到「${APP_DISPLAY}」"
else
  # /Applications 没权限时，退回安装到桌面
  DESK="$HOME/Desktop/${APP_DISPLAY}.app"
  rm -rf "$DESK" 2>/dev/null || true
  ditto "$APP" "$DESK"
  xattr -cr "$DESK" 2>/dev/null || true
  INSTALLED="$DESK"
  warn "没有「应用程序」写入权限，已安装到桌面：$DESK"
  warn "你可以手动把它拖进「应用程序」。"
fi

# --- 6) 生成可发给别人的 DMG 安装包 ------------------------------------------
say "生成 DMG 安装包（用来发给其他电脑）…"
STAGE="$BUILD/dmg"
rm -rf "$STAGE"; mkdir -p "$STAGE"
ditto "$APP" "$STAGE/${APP_DISPLAY}.app"
ln -s /Applications "$STAGE/应用程序"
DMG="$OUT/${APP_DISPLAY}.dmg"
rm -f "$DMG" 2>/dev/null || true
hdiutil create -volname "$APP_DISPLAY" -srcfolder "$STAGE" \
  -ov -format UDZO "$DMG" >/dev/null \
  || die "生成 DMG 失败。"
say "DMG 已生成：$DMG"

# --- 完成 --------------------------------------------------------------------
echo ""
echo "${GRN}${BLD}============================================${RST}"
echo "${GRN}${BLD}   ✓ 全部完成！${RST}"
echo "${GRN}${BLD}============================================${RST}"
echo ""
echo "${BLD}你自己这台 Mac：${RST}"
echo "  直接在「启动台 / 应用程序」里双击「${APP_DISPLAY}」即可打开。"
echo ""
echo "${BLD}发给其他 Mac：${RST}"
echo "  把这个 DMG 发过去 →  ${BLD}$DMG${RST}"
echo "  对方双击 DMG，把「${APP_DISPLAY}」拖进「应用程序」。"
echo "  ${YEL}首次打开：右键点图标 →「打开」→ 再点「打开」（只需一次）。${RST}"
echo ""
echo "想改口令：重跑本脚本即可。"
echo ""
