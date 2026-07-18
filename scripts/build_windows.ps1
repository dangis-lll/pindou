param(
    [string]$CondaEnvironment = "pt",
    [string]$UpxDirectory = ""
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $ProjectRoot
$Output = Join-Path $ProjectRoot "dist\windows\DouHui.exe"

if (-not $IsWindows -and $PSVersionTable.PSEdition -eq "Core") {
    throw "This packaging script must be run on Windows."
}

if (Test-Path -LiteralPath $Output) {
    $ResolvedOutput = (Resolve-Path -LiteralPath $Output).Path
    $RunningBuilds = Get-CimInstance Win32_Process |
        Where-Object { $_.ExecutablePath -eq $ResolvedOutput }
    if ($RunningBuilds) {
        $ProcessIds = $RunningBuilds.ProcessId -join ", "
        throw "DouHui is running (PID: $ProcessIds). Close it before packaging."
    }
}

$CondaEnvironments = (conda env list --json | ConvertFrom-Json).envs
$CondaPrefix = $CondaEnvironments |
    Where-Object { (Split-Path -Leaf $_) -eq $CondaEnvironment } |
    Select-Object -First 1
if (-not $CondaPrefix) {
    throw "Conda environment '$CondaEnvironment' was not found. Use -CondaEnvironment to select one."
}

conda run -n $CondaEnvironment python -c "import PyInstaller; print('PyInstaller', PyInstaller.__version__)"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller is not available in conda environment '$CondaEnvironment'."
}

$ExcludeModules = @(
    "scipy", "pytest", "setuptools", "pip", "IPython", "tkinter", "yaml",
    "matplotlib", "pandas", "PyQt5", "PyQt6", "PIL.AvifImagePlugin", "PIL._avif",
    "reportlab.graphics", "reportlab.platypus",
    "PySide6.Qt3DAnimation", "PySide6.Qt3DCore", "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput", "PySide6.Qt3DLogic", "PySide6.Qt3DRender",
    "PySide6.QtBluetooth", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtDesigner", "PySide6.QtGraphs", "PySide6.QtHelp",
    "PySide6.QtLocation", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtNetwork",
    "PySide6.QtNetworkAuth", "PySide6.QtNfc", "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning", "PySide6.QtPrintSupport", "PySide6.QtQml",
    "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQuickWidgets",
    "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSensors",
    "PySide6.QtSerialBus", "PySide6.QtSerialPort", "PySide6.QtSpatialAudio",
    "PySide6.QtSql", "PySide6.QtStateMachine", "PySide6.QtSvg",
    "PySide6.QtSvgWidgets", "PySide6.QtTest", "PySide6.QtTextToSpeech",
    "PySide6.QtUiTools", "PySide6.QtWebChannel", "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick", "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets", "PySide6.QtXml", "PySide6.QtXmlPatterns"
)

$PyInstallerArguments = @(
    "--noconfirm", "--clean", "--windowed", "--onefile", "--optimize", "2",
    "--name", "DouHui",
    "--paths", (Join-Path $ProjectRoot "src"),
    "--additional-hooks-dir", (Join-Path $ProjectRoot "packaging\hooks"),
    "--distpath", (Join-Path $ProjectRoot "dist\windows"),
    "--workpath", (Join-Path $ProjectRoot "build\pyinstaller\windows"),
    "--specpath", (Join-Path $ProjectRoot "build\pyinstaller\windows"),
    "--icon", (Join-Path $ProjectRoot "src\pindou\assets\app_icon.ico"),
    "--add-data", "$(Join-Path $ProjectRoot 'src\pindou\palettes\color_system_mapping.json');pindou\palettes",
    "--add-data", "$(Join-Path $ProjectRoot 'src\pindou\assets\app_icon.png');pindou\assets"
)
foreach ($Module in $ExcludeModules) {
    $PyInstallerArguments += @("--exclude-module", $Module)
}

if (-not $UpxDirectory) {
    $UpxCommand = Get-Command upx -ErrorAction SilentlyContinue
    if ($UpxCommand) {
        $UpxDirectory = Split-Path -Parent $UpxCommand.Source
    }
}
if ($UpxDirectory) {
    if (-not (Test-Path -LiteralPath (Join-Path $UpxDirectory "upx.exe"))) {
        throw "upx.exe was not found in the selected UPX directory: $UpxDirectory"
    }
    $PyInstallerArguments += @("--upx-dir", $UpxDirectory)
    Write-Host "UPX enabled: $UpxDirectory"
} else {
    Write-Host "UPX not found; using PyInstaller's built-in one-file compression."
}

conda run --no-capture-output -n $CondaEnvironment python -m PyInstaller @PyInstallerArguments "launcher.py"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE."
}

if (-not (Test-Path -LiteralPath $Output)) {
    throw "Build finished without the expected output: $Output"
}
$SizeMb = [math]::Round((Get-Item -LiteralPath $Output).Length / 1MB, 1)
Write-Host "Windows one-file build complete: $Output ($SizeMb MB)"
