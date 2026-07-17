$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$existingExe = Join-Path $PSScriptRoot "dist\PindouWorkbench\PindouWorkbench.exe"
if (Test-Path -LiteralPath $existingExe) {
    $resolvedExe = (Resolve-Path -LiteralPath $existingExe).Path
    $running = Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -eq $resolvedExe }
    if ($running) {
        throw "PindouWorkbench 正在运行，请先关闭程序后再打包。进程：$($running.ProcessId -join ', ')"
    }
}
$ptPrefix = ((conda env list --json | ConvertFrom-Json).envs | Where-Object { (Split-Path -Leaf $_) -eq "pt" } | Select-Object -First 1)
if (-not $ptPrefix) { throw "Cannot locate conda environment: pt" }
conda run --no-capture-output -n pt pyinstaller `
    --noconfirm `
    --windowed `
    --name "PindouWorkbench" `
    --paths "src" `
    --add-data "src\pindou\palettes\color_system_mapping.json;pindou\palettes" `
    --add-binary "$ptPrefix\Library\bin\mkl_core.2.dll;." `
    --add-binary "$ptPrefix\Library\bin\mkl_intel_thread.2.dll;." `
    --add-binary "$ptPrefix\Library\bin\mkl_rt.2.dll;." `
    --add-binary "$ptPrefix\Library\bin\libiomp5md.dll;." `
    --add-binary "$ptPrefix\Library\bin\mkl_avx2.2.dll;." `
    --add-binary "$ptPrefix\Library\bin\mkl_def.2.dll;." `
    --add-binary "$ptPrefix\Library\bin\mkl_vml_avx2.2.dll;." `
    --add-binary "$ptPrefix\Library\bin\mkl_vml_def.2.dll;." `
    --exclude-module "PyQt6" `
    --exclude-module "PyQt5" `
    --exclude-module "IPython" `
    --exclude-module "matplotlib" `
    --exclude-module "torch" `
    --exclude-module "torchvision" `
    --exclude-module "torchaudio" `
    --exclude-module "tensorflow" `
    --exclude-module "pandas" `
    --exclude-module "pyarrow" `
    --exclude-module "numba" `
    --exclude-module "llvmlite" `
    --exclude-module "sklearn" `
    --exclude-module "skimage" `
    --exclude-module "datasets" `
    --exclude-module "transformers" `
    --exclude-module "plotly" `
    --exclude-module "statsmodels" `
    --exclude-module "cv2" `
    --exclude-module "h5py" `
    --exclude-module "hydra" `
    --exclude-module "pytest" `
    --exclude-module "onnxruntime" `
    --exclude-module "timm" `
    --exclude-module "av" `
    "launcher.py"

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}
Write-Host "Build complete: $PSScriptRoot\dist\PindouWorkbench\PindouWorkbench.exe"
