# 豆绘

Windows 本地拼豆图纸生成、编辑与制作辅助软件。当前主流程为图片生成、网格编辑、按需导出和整色制作。

## 启动

在 PowerShell 中进入项目目录，运行：

```powershell
.\run.ps1
```

也可以直接运行：

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "src"
conda run -n pt python -m pindou.app
```

## 测试

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "src"
conda run -n pt python -m pytest -q
```

## 打包

两个脚本都要求目标平台的 conda `pt` 环境已安装 PyInstaller。PyInstaller
不能跨平台生成应用，因此 Windows 和 macOS 产物需要分别在对应系统上构建。

Windows 生成单个 EXE：

```powershell
.\build.ps1
# 或直接调用，并指定其他 conda 环境/UPX 目录
.\scripts\build_windows.ps1 -CondaEnvironment pt -UpxDirectory C:\tools\upx
```

输出为 `dist\windows\DouHui.exe`。脚本检测到 PATH 中的 UPX 时会自动
启用；没有 UPX 仍可正常构建，并使用 PyInstaller 单文件内置压缩。

macOS 生成常规 `.app` 应用包：

```bash
chmod +x scripts/build_macos.sh
./scripts/build_macos.sh
# 使用其他 conda 环境：CONDA_ENVIRONMENT=myenv ./scripts/build_macos.sh
```

输出为 `dist/macos/豆绘.app`。脚本会从 1024 px PNG 生成 `.icns`，
构建后进行本机 ad-hoc 签名；对外分发时仍应使用 Apple Developer ID 正式签名和公证。

打包配置只携带实际使用的色表与 PNG 图标，排除未使用的 Qt/QML/WebEngine、开发测试
模块和 SciPy。macOS 额外剥离本地二进制符号；Windows 不再手工打入整套 MKL DLL。

## 当前能力

- 五品牌完整跨品牌启动表：MARD/COCO/PANPAN/MiXiaoWo 各 291 色，MANMAN 289 个无冲突色号；保留来源和验证状态。
- 色彩系统始终使用所选品牌的完整色表作为候选池；没有厂商明确白名单的数据时，不提供按顺序截断的 24/48 等伪套装。
- 色彩系统、图纸尺寸和 2.6/5.0 mm 豆子尺寸集中在图纸生成界面；图纸尺寸就是生成结果的横纵格数。
- 导入图片后默认锁定原图比例并自动计算图案宽高；修改任一边会联动另一边，也可解锁后独立设置。
- 生成结果保留在内存中，可反复点击预览；采用时直接以生成结果替换当前图纸。
- 画布明确区分“自由制作”和“预览生成结果”：前者允许编辑当前图纸，后者只允许拖动画布浏览，采用前不会碰当前图纸。
- JPG、PNG、WebP 输入与 JSON/CSV 图纸导入；后台生成单一的还原图纸。
- 生成结果显示真实图纸缩略图、豆数、用色、孤点和最终平均 ΔE；生成期间若图纸尺寸、图片参数或色彩系统变化会丢弃过期结果。
- NumPy 分块 OKLab 近邻 + CIEDE2000 精排、Floyd-Steinberg/Atkinson 抖动和连通域清理。
- 还原算法从所选品牌的完整色表中按图片内容自动选色，不提供独立的最大用色数设置。
- 下拉框、数字框和滑杆不响应滚轮改值；滚轮会继续滚动其所在的参数页面。
- 裁剪、旋转、镜像、亮度/对比度/饱和度/色温、边界背景移除，以及“裁剪铺满”或“完整显示（空白补边）”两种比例适配方式。
- 单 Item 批量绘制网格，支持缩放、平移、画笔、橡皮、填充、吸管、直线、矩形、框选移动、翻转和全局换色。框选、直线、矩形与移动均提供拖动实时预览，当前工具持续高亮并显示常驻用法说明。
- 当前内容保存在内存中，支持导出预览 PNG、坐标模板 PNG/PDF 和可编辑图纸 JSON。
- 切换品牌时按 CIEDE2000 自动迁移已有图纸颜色，编辑操作支持撤销和重做。
- 制作模式按颜色高亮、切换、闪烁、仅显示当前色、下一颗/整行引导、迷你地图、逐颗/整色完成与进度恢复。
- 一键清理孤立区域和合并少量使用色。
- 图纸画布外围显示左上角原点的 X/Y 坐标，每 10 格标记 0、10、20、30…并与十格引导线对齐。
- 导出预览 PNG、带色号和坐标的图纸模板 PNG、分页图纸模板 PDF，以及可编辑图纸 JSON。
- 所有导出通过后台任务执行，不阻塞画布操作。
- 浅色/深色主题。

完整目标与后续实现范围见 [SOFTWARE_SPEC.md](SOFTWARE_SPEC.md)。

## 生成性能基准

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "src"
conda run -n pt python benchmarks\generation_benchmark.py
conda run -n pt python benchmarks\canvas_benchmark.py --size 500
```

生成和导出任务均在后台线程运行；可使用上述脚本测量当前环境的生成和画布性能。
