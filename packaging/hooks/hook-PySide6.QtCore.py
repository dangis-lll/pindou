from PyInstaller.utils.hooks.qt import add_qt6_dependencies


hiddenimports, binaries, datas = add_qt6_dependencies(__file__)

# No QTranslator is installed by the application. Native file dialogs are
# provided by the operating system, so bundling every Qt translation is waste.
datas = [item for item in datas if "translations" not in item[0].replace("\\", "/")]
