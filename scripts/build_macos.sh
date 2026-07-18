#!/usr/bin/env bash
set -euo pipefail

CONDA_ENVIRONMENT="${CONDA_ENVIRONMENT:-pt}"
APP_NAME="豆绘"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "macOS 打包脚本只能在 macOS 上运行。" >&2
    exit 1
fi
if ! conda run -n "$CONDA_ENVIRONMENT" python -c \
    "import PyInstaller; print('PyInstaller', PyInstaller.__version__)"; then
    echo "环境 '$CONDA_ENVIRONMENT' 中没有可用的 PyInstaller。" >&2
    exit 1
fi

BUILD_ROOT="$PROJECT_ROOT/build/pyinstaller/macos"
ICONSET="$BUILD_ROOT/DouHui.iconset"
ICON_FILE="$BUILD_ROOT/DouHui.icns"
case "$ICONSET" in
    "$PROJECT_ROOT"/build/pyinstaller/macos/*) ;;
    *) echo "Refusing to clean an icon path outside the build directory." >&2; exit 1 ;;
esac
rm -rf -- "$ICONSET"
mkdir -p "$ICONSET"

SOURCE_ICON="$PROJECT_ROOT/src/pindou/assets/app_icon.png"
for size in 16 32 128 256 512; do
    double_size=$((size * 2))
    sips -z "$size" "$size" "$SOURCE_ICON" \
        --out "$ICONSET/icon_${size}x${size}.png" >/dev/null
    sips -z "$double_size" "$double_size" "$SOURCE_ICON" \
        --out "$ICONSET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$ICON_FILE"

EXCLUDE_MODULES=(
    scipy pytest setuptools pip IPython tkinter yaml matplotlib pandas PyQt5 PyQt6
    PIL.AvifImagePlugin PIL._avif reportlab.graphics reportlab.platypus
    PySide6.Qt3DAnimation PySide6.Qt3DCore PySide6.Qt3DExtras
    PySide6.Qt3DInput PySide6.Qt3DLogic PySide6.Qt3DRender
    PySide6.QtBluetooth PySide6.QtCharts PySide6.QtDataVisualization
    PySide6.QtDesigner PySide6.QtGraphs PySide6.QtHelp PySide6.QtLocation
    PySide6.QtMultimedia PySide6.QtMultimediaWidgets PySide6.QtNetwork PySide6.QtNetworkAuth
    PySide6.QtNfc PySide6.QtOpenGL PySide6.QtOpenGLWidgets PySide6.QtPdf
    PySide6.QtPdfWidgets PySide6.QtPositioning PySide6.QtPrintSupport
    PySide6.QtQml PySide6.QtQuick PySide6.QtQuick3D PySide6.QtQuickWidgets
    PySide6.QtRemoteObjects PySide6.QtScxml PySide6.QtSensors
    PySide6.QtSerialBus PySide6.QtSerialPort PySide6.QtSpatialAudio
    PySide6.QtSql PySide6.QtStateMachine PySide6.QtSvg PySide6.QtSvgWidgets
    PySide6.QtTest PySide6.QtTextToSpeech PySide6.QtUiTools
    PySide6.QtWebChannel PySide6.QtWebEngineCore PySide6.QtWebEngineQuick
    PySide6.QtWebEngineWidgets PySide6.QtWebSockets PySide6.QtXml
    PySide6.QtXmlPatterns
)

PYINSTALLER_ARGS=(
    --noconfirm --clean --windowed --onedir --strip --optimize 2
    --name "$APP_NAME"
    --osx-bundle-identifier com.douhui.app
    --paths "$PROJECT_ROOT/src"
    --additional-hooks-dir "$PROJECT_ROOT/packaging/hooks"
    --distpath "$PROJECT_ROOT/dist/macos"
    --workpath "$BUILD_ROOT"
    --specpath "$BUILD_ROOT"
    --icon "$ICON_FILE"
    --add-data "$PROJECT_ROOT/src/pindou/palettes/color_system_mapping.json:pindou/palettes"
    --add-data "$SOURCE_ICON:pindou/assets"
)
for module in "${EXCLUDE_MODULES[@]}"; do
    PYINSTALLER_ARGS+=(--exclude-module "$module")
done

conda run --no-capture-output -n "$CONDA_ENVIRONMENT" \
    python -m PyInstaller "${PYINSTALLER_ARGS[@]}" launcher.py

APP="$PROJECT_ROOT/dist/macos/$APP_NAME.app"
if [[ ! -d "$APP" ]]; then
    echo "打包结束但没有找到应用：$APP" >&2
    exit 1
fi

# Ad-hoc signing keeps the local app bundle internally consistent. Distribution
# through other machines can replace this with an Apple Developer ID signature.
codesign --force --deep --sign - "$APP"
APP_SIZE="$(du -sh "$APP" | awk '{print $1}')"
echo "macOS 应用打包完成：$APP ($APP_SIZE)"
