from PyInstaller.utils.hooks import check_requirement
from PyInstaller.utils.hooks.qt import ensure_single_qt_bindings_package, pyside6_library_info


ensure_single_qt_bindings_package("PySide6")

hiddenimports = []
if pyside6_library_info.version is not None:
    hiddenimports = ["shiboken6", "inspect"]
    if check_requirement("PySide6 >= 6.4.0"):
        hiddenimports.append("PySide6.support.deprecated")

# The canvas uses Qt's raster paint engine and never creates an OpenGL context,
# so the large software OpenGL fallback is not part of the runtime payload.
binaries = []
