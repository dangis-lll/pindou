# 拼豆工作台

Windows 本地拼豆图纸生成、编辑与制作辅助软件。当前已打通材料配置、图片生成、网格编辑、项目保存和整色制作主流程。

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
- 品牌内 24/48/72/96/120/144/221/全色数量套装采用明确色号白名单；当前启动套装按开源表顺序生成，不冒充厂商官方零售套装。
- 当前色板支持新增、编辑和删除颜色；色号改名时迁移库存，删除已用颜色时按 CIEDE2000 自动替换图纸。
- 多库存方案，库存数量/预留/包装/备注可编辑并自动保存到 SQLite，支持多选批量设置；支持色板 JSON/CSV 和库存 CSV 交换。
- 预设/自定义底板、多底板组合、2.6/5.0 mm 豆子尺寸及自定义底板名称。
- JPG、PNG、WebP 输入与 JSON/CSV 图纸导入；后台并行生成“还原、干净、省豆”三种方案。
- 三种生成方案显示真实图纸缩略图、豆数、用色、缺货、孤点和最终平均 ΔE；生成期间若底板或色板变化会丢弃过期结果。
- OKLab KD-Tree + CIEDE2000 精排、加权感知色设施选址、Floyd–Steinberg/Atkinson 抖动、连通域清理和严格库存分配。
- “还原/干净/省豆”均严格执行最大颜色数；限色目标同时考虑感知误差、新颜色启用成本、少量色和库存缺口，最终平均 ΔE 按成品图纸重算。
- 裁剪、旋转、镜像、亮度/对比度/饱和度/色温、边界背景移除，以及与网格严格对齐的半透明参考图。
- 单 Item 批量绘制网格，支持缩放、平移、画笔、橡皮、填充、吸管、直线、矩形、框选、复制粘贴、移动、翻转和换色。
- `.pindou` 项目保存、自动恢复副本、色板快照和最多 100 条编辑历史摘要；切换项目/色板/底板时安全隔离撤销栈。
- `.pindou` 内含项目 JSON、原图、色板快照和图纸缩略图；切换品牌或套装时按 CIEDE2000 自动迁移已有图纸颜色。
- 制作模式按颜色高亮、切换、闪烁、仅显示当前色、下一颗/整行引导、迷你地图、逐颗/整色完成与进度恢复。
- 一键清理孤立区域、合并少量使用色，并按实际剩余库存自动修复缺货色。
- 导出预览/带色号 PNG、嵌入中文字体的分底板 PDF、用量采购 CSV/XLSX 和可编辑图纸 JSON/CSV；采购表按包装规格计算采购包数与颗数，并正确识别项目自有预留。
- 所有导出通过后台任务执行，不阻塞画布操作。
- 浅色/深色主题。

完整目标与后续实现范围见 [SOFTWARE_SPEC.md](SOFTWARE_SPEC.md)。

## 生成性能基准

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "src"
conda run -n pt python benchmarks\generation_benchmark.py
conda run -n pt python benchmarks\generation_benchmark.py --mode strict --sizes 500
conda run -n pt python benchmarks\canvas_benchmark.py --size 500
conda run -n pt python benchmarks\project_benchmark.py --size 500
```

当前开发机的随机 500×500 基准：干净 24 色约 5.3 秒，严格库存 24 色约 2.3 秒；全图画布冷绘制约 0.03 秒、缓存重绘约 0.001 秒；项目保存约 0.69 秒、读取约 0.44 秒。生成和导出任务均在后台线程运行。
