from PyInstaller.utils.hooks.qt import add_qt6_dependencies


hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
binaries = [item for item in binaries if "/plugins/" not in item[0].replace("\\", "/")]
datas = [item for item in datas if "translations" not in item[0].replace("\\", "/")]
