# 拼豆桌面软件实现规格

## 1. 目标

开发一个 Windows 本地拼豆工作台，完成“导入图片 → 配置并生成图纸 → 编辑保存 → 按颜色辅助制作”的完整流程。使用 Python + Qt，无登录、付费和云服务，所有图片与项目均在本地处理。不用管版权，开源权限的问题，这个软件是我自己用的。

## 2. 技术选型

- Python 3.11+；开发和运行优先使用仓库约定的 conda `pt` 环境。
- GUI：PySide6。主窗口使用“图纸生成与编辑”“制作模式”两个 Tab；画布使用 `QGraphicsView + QGraphicsScene`，网格由单个自定义 `QGraphicsItem.paint()` 批量绘制，禁止每颗豆创建一个 Item。
- 图像：NumPy、Pillow、OpenCV；KD-Tree 使用 `scipy.spatial.cKDTree`。
- 后台任务：`QThreadPool + QRunnable`，生成、导出和缩略图计算不得阻塞 UI。
- 本地数据：SQLite 保存最近项目；项目文件使用 `.pindou` ZIP，内部包含 `project.json`、原图、缩略图和色板快照。
- 导出：Pillow/Qt 输出 PNG，ReportLab 输出 PDF，标准库 `csv` 输出可编辑图纸。
- 测试：pytest、pytest-qt；打包：PyInstaller。
- 首次实现前先检查 `pt` 已安装版本，不主动升级或重装依赖。

## 3. Tab 1：图纸生成与编辑

### 色板

- 内置并可切换 MARD、COCO、MANMAN、PANPAN、MiXiaoWo。
- 默认使用品牌完整色表。只有取得厂商套装的明确色号白名单后才能增加套装，不得通过色表顺序截取前 N 色构造套装。
- 色板记录：`brand/code/name/display_hex/lab/oklab/series/source/version/verified`。
- 色彩系统决定完整候选颜色池，生成算法针对当前图片自动选色；界面不提供独立的最大用色数。

### 输入与项目

- 新建空白图纸，或导入 JPG/PNG/WebP、已有 `.pindou`、图纸 JSON/CSV。
- 图片导入支持裁剪、旋转、镜像、透明背景、亮度/对比度/饱和度/色温调整和主体去背景。
- 尺寸分为“底板画布（格）”与“图案分辨率（格）”：前者表示最终成品的横纵格数，后者表示从图片生成的像素格数；豆子尺寸用于换算成品物理尺寸。
- 候选方案作为独立图案保存在内存中，可从方案列表反复打开，并通过拖动或 X/Y 数值改变其在底板上的位置。
- 画布提供互斥的“自由制作”和“调整生成结果”模式。自由制作允许编辑当前图纸；调整生成结果只允许定位内存候选，并禁用画笔、色板和智能修改操作。采用方案后不得自动进入可绘制状态。
- 采用候选方案时，将图案按当前位置合成到底板，只保留相交区域；底板外区域被裁剪，未覆盖区域保持空格。
- 修改图案分辨率或其他生成参数不得立即清空当前图纸或已有候选；启动下一批生成时才替换候选列表。
- 应用新的底板尺寸不得重新生成候选。已采用的当前图纸以左上角为原点，缩小时裁剪右侧和底部，放大时在右侧和底部补空格。
- 图片比例与图纸比例不一致时由用户明确选择“裁剪铺满”或“完整显示（空白补边）”；导入后可按原图比例自动调整图纸高度。

### 生成方式

“图片类型”和“生成目标”是两个独立选项：

- 图片类型：自动、卡通/动漫、照片、真人、Logo/线稿、原生像素画。
- 生成目标：还原、干净、省豆。
  - 还原：优先颜色与渐变准确，可使用更多颜色和抖动。
  - 干净：保护轮廓，关闭或弱化抖动，清除孤岛与杂色。
  - 省豆：提高启用新颜色和少量色的代价，但不设置固定色数上限。
- 一次可并行生成三个目标预览，显示总豆数、用色数、孤岛数和感知色差，用户选择一个进入编辑。

### 图像算法管线

1. 读取并按 EXIF 校正，转 sRGB/Alpha；可选本地 AI 抠图，基础模式使用边界洪水填充。
2. 预处理：照片/真人使用双边或轻高斯滤波；卡通保边平滑；像素画不平滑。
3. 网格采样：卡通取格内主导色，照片取面积平均，像素画使用最近邻。禁止直接用双线性缩小作为最终采样结果。
4. 色板匹配：先在 OKLab 中用 KD-Tree 取候选色，再用 CIEDE2000 精排；色板值启动时预计算并缓存。
5. 限色/省豆：在候选豆色中做加权 K-Medoids/贪心设施选址，代价考虑 Delta E、启用新色成本和稀有小用量色。
6. 抖动：照片使用可调强度 Floyd-Steinberg 蛇形扫描，真人可用 Atkinson，卡通/线稿默认关闭，快速模式可用 Bayer。
7. 后处理：8 邻域多数投票、BFS 连通域去小孤岛、相近色合并；跨强边缘不合并，保护黑色轮廓、眼睛和高饱和点缀色。
8. 输出 `PatternGrid`，每格只保存色板 ID 或空值；同时生成用色和结构风险统计。

### 编辑器

- 工具：画笔、橡皮、填充、吸管、直线、矩形、拖动框选、移动、复制粘贴、镜像、全局换色、连通区换色。工具栏必须按可用宽度换行，不得压缩或隐藏按钮文字。
- 支持参考图层透明叠加、图纸层、撤销/重做、自动保存、缩放/平移、网格/色号/定位线开关。
- 色板面板显示已用色和全部候选色，并显示每色已用量。
- 智能检查：一键处理孤立豆、小区域和仅使用少量的颜色，操作前必须预览并可撤销。
- 保存 `.pindou`；导出无标注预览 PNG、带色号图纸 PNG、分页 PDF 和 JSON/CSV 可编辑图纸。

## 4. Tab 2：制作模式

- 从已保存图纸进入；顶部显示上一色、当前色块/色号/颗数/序号、下一色。
- 默认将当前色所有豆高亮，其他颜色降低亮度；可切换描边、高亮闪烁、只显示当前色。
- 颜色顺序支持按色号、颜色族、用量、用户自定义排序；支持跳转任意颜色。
- 鼠标滚轮缩放、拖拽平移、适应窗口、100%、小地图和当前位置复位；显示网格与定位线。
- 支持逐颗、框选或整色标记完成；显示当前色进度和项目总进度，关闭后可恢复现场。
- 支持高亮下一颗/下一行的引导模式，以及键盘快捷键切色、完成、缩放和复位。

## 5. 桌面界面

- 顶部固定两个 Tab：`图纸生成与编辑`、`制作模式`。
- Tab 1 使用左侧可滚动生成参数、中央大画布、右侧色板/统计/智能检查；编辑工具为画布上方紧凑工具栏。
- Tab 2 使用顶部大尺寸换色控制、中央全屏画布、右侧颜色队列与进度；进入后隐藏无关设置。
- 支持高 DPI、窗口缩放和浅色/深色主题。参考截图只借鉴“上一色/下一色、当前色统计、整色高亮、缩放制作”的交互，不复刻其视觉样式。

## 6. 核心数据对象

- `Palette / PaletteColor / PaletteSet`
- `BoardSpec`
- `PatternProject / PatternGrid / PatternCell`
- `GenerationProfile / GenerationResult`
- `EditCommand`：所有编辑操作走命令栈，支持撤销重做。
- `BuildSession / BuildProgress`

网格和统计计算不得依赖 Qt，放入纯 Python `core` 层，GUI 只负责调用和展示。

## 7. 建议目录

```text
src/pindou/
  app.py
  ui/                 # 两个 Tab、对话框、主题
  canvas/             # 批量网格绘制、编辑交互、制作高亮
  core/
    models.py
    generator.py
    sampling.py
    color_space.py
    quantization.py
    dithering.py
    cleanup.py
    statistics.py
  persistence/        # SQLite、.pindou、迁移
  exporters/          # PNG/PDF/JSON/CSV
  palettes/           # 独立维护的色板数据和校验脚本
tests/
```

## 8. 参考实现与数据来源

- 五品牌映射、主导色/BFS/洪水填充参考：<https://github.com/Zippland/perler-beads>，重点文件 `src/app/colorSystemMapping.json`、`src/app/page.tsx`。
- OKLab、KD-Tree、双边滤波、抖动与多策略参考：<https://github.com/a31521424/pixel-to-beads>，重点文件 `src/renderStrategies.js`、`src/app.js`。
- CIE-Lab、色差容差和 8 邻域清理参考：<https://github.com/Clyde323/pixel-beads-generator>，重点文件 `app.py`。
- 桌面编辑能力、项目模型和导出参考：<https://github.com/Jett-Wu/Perler_Beads_Generator>，重点文件 `src/imageToBeads.ts`、`src/WorkspaceCanvas.tsx`、`src/exporters.ts`、`src/usage.ts`。
- 量化与抖动算法目录参考：<https://github.com/ibezkrovnyi/image-quantization>；CIEDE2000 参考：<https://github.com/markusn/color-diff>；抖动矩阵参考：<https://github.com/makew0rld/dither>。
- 高质量 OKLab K-Means/WuQuant 参考：<https://github.com/IanManske/quantette>。MIT/Apache-2.0。
- 实体色卡最终应独立收集并校验；开源跨品牌表只作为启动数据。保存来源、版本和验证状态，修复重复色号后才能发布。

## 9. 完成标准

- 两个 Tab 数据贯通，可离线完成完整流程并恢复历史项目。
- 10～300 格图纸交互流畅，500×500 可生成、保存和制作；生成期间 UI 不冻结。
- 同一输入和配置生成结果可复现；生成期间图案分辨率或图片适配参数变化后不得接收该批过期结果，已经完成并保存在候选列表中的方案仍可查看和采用。
- 项目保存再打开后，图纸、编辑历史摘要和制作进度一致。
- 所有自动清理均可预览、撤销；导出统计与实际网格计数一致。

