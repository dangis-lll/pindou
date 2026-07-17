# 拼豆工作台

Windows 本地拼豆图纸生成、编辑与制作辅助软件。当前主流程为图片生成、网格编辑、项目保存和整色制作。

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

## Windows 打包

`pt` 环境已安装 PyInstaller 时运行：

```powershell
.\build.ps1
```

输出目录为 `dist\PindouWorkbench`。

## 当前能力

- 五品牌完整跨品牌启动表：MARD/COCO/PANPAN/MiXiaoWo 各 291 色，MANMAN 289 个无冲突色号；保留来源和验证状态。
- 色彩系统始终使用所选品牌的完整色表作为候选池；没有厂商明确白名单的数据时，不提供按顺序截断的 24/48 等伪套装。
- 色彩系统、底板画布、图案分辨率和 2.6/5.0 mm 豆子尺寸集中在图纸生成界面。
- 底板画布表示最终成品的横纵格数，图案分辨率表示图片生成的像素格数，两者相互独立。
- 候选方案保留在内存中，可反复点击查看并在底板画布上拖动；采用方案时只保留与底板重合的部分。
- 画布明确区分“自由制作”和“调整生成结果”：前者允许画笔直接修改当前图纸，后者只允许移动候选，采用前不会碰当前图纸；采用后仍需主动切回自由制作才可绘制。
- 调整并应用底板尺寸不会重新生成候选；当前图纸以左上角为原点裁剪或在右侧、底部补空格。
- JPG、PNG、WebP 输入与 JSON/CSV 图纸导入；后台并行生成“还原、干净、省豆”三种方案。
- 三种生成方案显示真实图纸缩略图、豆数、用色、孤点和最终平均 ΔE；生成期间若图案分辨率、图片参数或色彩系统变化会丢弃过期结果。
- OKLab KD-Tree + CIEDE2000 精排、加权感知色设施选址、Floyd-Steinberg/Atkinson 抖动和连通域清理。
- “还原/干净/省豆”均从所选品牌的完整色表中按图片内容自动选色，不再提供独立的最大用色数设置。
- 下拉框、数字框和滑杆不响应滚轮改值；滚轮会继续滚动其所在的参数页面。
- 裁剪、旋转、镜像、亮度/对比度/饱和度/色温、边界背景移除，以及“裁剪铺满”或“完整显示（空白补边）”两种比例适配方式。
- 单 Item 批量绘制网格，支持缩放、平移、画笔、橡皮、填充、吸管、直线、矩形、拖动框选、复制粘贴、移动、翻转和换色；工具按钮会随窗口宽度自动换行。
- `.pindou` 项目保存、自动恢复副本、色板快照和最多 100 条编辑历史摘要；切换项目、色板或图纸结构时安全隔离撤销栈。
- `.pindou` 内含项目 JSON、原图、色板快照和图纸缩略图；切换品牌或套装时按 CIEDE2000 自动迁移已有图纸颜色。
- 制作模式按颜色高亮、切换、闪烁、仅显示当前色、下一颗/整行引导、迷你地图、逐颗/整色完成与进度恢复。
- 一键清理孤立区域和合并少量使用色。
- 导出预览/带色号 PNG、分页图纸 PDF 和可编辑图纸 JSON/CSV。
- 所有导出通过后台任务执行，不阻塞画布操作。
- 浅色/深色主题。

完整目标与后续实现范围见 [SOFTWARE_SPEC.md](SOFTWARE_SPEC.md)。

## 生成性能基准

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "src"
conda run -n pt python benchmarks\generation_benchmark.py
conda run -n pt python benchmarks\canvas_benchmark.py --size 500
conda run -n pt python benchmarks\project_benchmark.py --size 500
```

当前开发机的随机 500×500 基准：干净 24 色约 5.3 秒；全图画布冷绘制约 0.03 秒、缓存重绘约 0.001 秒；项目保存约 0.69 秒、读取约 0.44 秒。生成和导出任务均在后台线程运行。
