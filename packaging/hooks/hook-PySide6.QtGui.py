import os
import sys

from PyInstaller.utils.hooks.qt import add_qt6_dependencies


hiddenimports, binaries, datas = add_qt6_dependencies(__file__)

if sys.platform == "win32":
    platform_plugins = {"qwindows.dll"}
elif sys.platform == "darwin":
    platform_plugins = {"libqcocoa.dylib"}
else:
    platform_plugins = {"libqxcb.so"}


def keep_binary(item):
    source = item[0].replace("\\", "/")
    if "/plugins/" not in source:
        return True
    return "/plugins/platforms/" in source and os.path.basename(source) in platform_plugins


binaries = [item for item in binaries if keep_binary(item)]
datas = [item for item in datas if "translations" not in item[0].replace("\\", "/")]
