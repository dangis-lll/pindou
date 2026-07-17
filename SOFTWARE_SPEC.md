# 拼豆桌面软件实现规格

## 1. 目标

开发一个 Windows 本地拼豆工作台，完成“库存与底板配置 → 自动/手动生成图纸 → 编辑保存 → 按颜色辅助制作”的完整流程。使用 Python + Qt，无登录、付费和云服务，所有图片与项目均在本地处理。不用管版权，开源权限的问题，这个软件是我自己用的。

## 2. 技术选型

- Python 3.11+；开发和运行优先使用仓库约定的 conda `pt` 环境。
- GUI：PySide6。主窗口使用三 Tab；画布使用 `QGraphicsView + QGraphicsScene`，网格由单个自定义 `QGraphicsItem.paint()` 批量绘制，禁止每颗豆创建一个 Item。
- 图像：NumPy、Pillow、OpenCV；KD-Tree 使用 `scipy.spatial.cKDTree`。
- 后台任务：`QThreadPool + QRunnable`，生成、导出和缩略图计算不得阻塞 UI。
- 本地数据：SQLite 保存库存、底板和最近项目；项目文件使用 `.pindou` ZIP，内部包含 `project.json`、原图、缩略图和色板快照。
- 导出：Pillow/Qt 输出 PNG，`QPdfWriter` 输出 PDF，标准库 `csv` 输出用量表；如 `pt` 已有 openpyxl，再增加 XLSX。
- 测试：pytest、pytest-qt；打包：PyInstaller。
- 首次实现前先检查 `pt` 已安装版本，不主动升级或重装依赖。

## 3. Tab 1：材料与基础设置

### 色板

- 内置并可切换 MARD、COCO、MANMAN、PANPAN、MiXiaoWo。
- 支持品牌内色号套装，例如 24/48/72/96/120/144/221/291 色；套装本质是色号白名单。
- 色板记录：`brand/code/name/display_hex/lab/oklab/series/source/version/verified`。
- 支持导入、导出和编辑 JSON/CSV 色板；跨品牌近似色单独保存，并记录 Delta E 与置信度。

### 库存

- 每个色号记录现有颗数、每包颗数、预留颗数、备注；支持搜索、批量修改和 CSV 导入导出。
- 可建立多个库存方案，如“工作室”“随身盒”。
- 图纸生成可选择：忽略库存、仅用有库存色、严格不超库存、允许缺货并生成采购清单。
- 项目可预留库存；完成制作时确认扣减，取消项目时释放预留，避免重复扣减。

### 底板

- 预设 29×29、32×32、50×50、64×64，并支持自定义行列、豆子尺寸 2.6/5.0 mm、底板名称。
- 支持多底板横纵拼接，记录板间边界；图纸画布显示单板边界和每 10 格定位线。

## 4. Tab 2：图纸生成与编辑

### 输入与项目

- 新建空白图纸，或导入 JPG/PNG/WebP、已有 `.pindou`、图纸 JSON/CSV。
- 图片导入支持裁剪、旋转、镜像、透明背景、亮度/对比度/饱和度/色温调整和主体去背景。
- 设置目标格数、底板组合、色板套装、最大颜色数及库存策略。

### 生成方式

“图片类型”和“生成目标”是两个独立选项：

- 图片类型：自动、卡通/动漫、照片、真人、Logo/线稿、原生像素画。
- 生成目标：还原、干净、省豆。
  - 还原：优先颜色与渐变准确，可使用更多颜色和抖动。
  - 干净：保护轮廓，关闭或弱化抖动，清除孤岛与杂色。
  - 省豆：限制颜色种类，优先库存充足色，避免只用少量的新色号。
- 一次可并行生成三个目标预览，显示总豆数、用色数、缺货数、孤岛数和感知色差，用户选择一个进入编辑。

### 图像算法管线

1. 读取并按 EXIF 校正，转 sRGB/Alpha；可选本地 AI 抠图，基础模式使用边界洪水填充。
2. 预处理：照片/真人使用双边或轻高斯滤波；卡通保边平滑；像素画不平滑。
3. 网格采样：卡通取格内主导色，照片取面积平均，像素画使用最近邻。禁止直接用双线性缩小作为最终采样结果。
4. 色板匹配：先在 OKLab 中用 KD-Tree 取候选色，再用 CIEDE2000 精排；色板值启动时预计算并缓存。
5. 限色/省豆：在真实可用豆色中做加权 K-Medoids/贪心设施选址，代价同时考虑 Delta E、启用新色成本、库存缺口和稀有小用量色。
6. 抖动：照片使用可调强度 Floyd-Steinberg 蛇形扫描，真人可用 Atkinson，卡通/线稿默认关闭，快速模式可用 Bayer。
7. 后处理：8 邻域多数投票、BFS 连通域去小孤岛、相近色合并；跨强边缘不合并，保护黑色轮廓、眼睛和高饱和点缀色。
8. 输出 `PatternGrid`，每格只保存色板 ID 或空值；同时生成统计、缺货、采购与结构风险信息。

### 编辑器

- 工具：画笔、橡皮、填充、吸管、直线、矩形、框选、移动、复制粘贴、镜像、全局换色、连通区换色。
- 支持参考图层透明叠加、图纸层、撤销/重做、自动保存、缩放/平移、网格/色号/底板边界开关。
- 色板面板显示常用色、已用色和全部色；每色显示库存、已用量和缺口。
- 智能检查：一键处理孤立豆、小区域、仅使用少量的颜色及库存不足颜色，但操作前必须预览并可撤销。
- 保存 `.pindou`；导出无标注预览 PNG、带色号图纸 PNG/PDF、分底板 PDF、CSV/XLSX 用量与采购清单。

## 5. Tab 3：制作模式

- 从已保存图纸进入；顶部显示上一色、当前色块/色号/颗数/序号、下一色。
- 默认将当前色所有豆高亮，其他颜色降低亮度；可切换描边、高亮闪烁、只显示当前色。
- 颜色顺序支持按色号、颜色族、用量、用户自定义排序；支持跳转任意颜色。
- 鼠标滚轮缩放、拖拽平移、适应窗口、100%、小地图和当前位置复位；显示底板边界与定位线。
- 支持逐颗、框选或整色标记完成；显示当前色进度和项目总进度，关闭后可恢复现场。
- 支持高亮下一颗/下一行的引导模式，以及键盘快捷键切色、完成、缩放和复位。
- 完成项目后生成实际用量确认页，用户确认后扣减库存。

## 6. 桌面界面

- 顶部固定三个 Tab：`材料与底板`、`生成与编辑`、`制作模式`。
- Tab 1 使用左侧类别导航 + 中央表格 + 右侧详情。
- Tab 2 使用左侧输入与算法预设、中央大画布、右侧色板/统计/智能检查；编辑工具为画布上方紧凑工具栏。
- Tab 3 使用顶部大尺寸换色控制、中央全屏画布、右侧颜色队列与进度；进入后隐藏无关设置。
- 支持高 DPI、窗口缩放和浅色/深色主题。参考截图只借鉴“上一色/下一色、当前色统计、整色高亮、缩放制作”的交互，不复刻其视觉样式。

## 7. 核心数据对象

- `Palette / PaletteColor / PaletteSet`
- `Inventory / InventoryItem / InventoryReservation`
- `BoardSpec / BoardLayout`
- `PatternProject / PatternGrid / PatternCell`
- `GenerationProfile / GenerationResult`
- `EditCommand`：所有编辑操作走命令栈，支持撤销重做。
- `BuildSession / BuildProgress`

网格、统计和库存计算不得依赖 Qt，放入纯 Python `core` 层，GUI 只负责调用和展示。

## 8. 建议目录

```text
src/pindou/
  app.py
  ui/                 # 三个 Tab、对话框、主题
  canvas/             # 批量网格绘制、编辑交互、制作高亮
  core/
    models.py
    generator.py
    sampling.py
    color_space.py
    quantization.py
    dithering.py
    cleanup.py
    inventory.py
    statistics.py
  persistence/        # SQLite、.pindou、迁移
  exporters/          # PNG/PDF/CSV/XLSX
  palettes/           # 独立维护的色板数据和校验脚本
tests/
```

## 9. 参考实现与数据来源

- 五品牌映射、主导色/BFS/洪水填充参考：<https://github.com/Zippland/perler-beads>，重点文件 `src/app/colorSystemMapping.json`、`src/app/page.tsx`。
- OKLab、KD-Tree、双边滤波、抖动与多策略参考：<https://github.com/a31521424/pixel-to-beads>，重点文件 `src/renderStrategies.js`、`src/app.js`。
- CIE-Lab、色差容差和 8 邻域清理参考：<https://github.com/Clyde323/pixel-beads-generator>，重点文件 `app.py`。
- 桌面编辑能力、项目模型和导出参考：<https://github.com/Jett-Wu/Perler_Beads_Generator>，重点文件 `src/imageToBeads.ts`、`src/WorkspaceCanvas.tsx`、`src/exporters.ts`、`src/usage.ts`。
- 量化与抖动算法目录参考：<https://github.com/ibezkrovnyi/image-quantization>；CIEDE2000 参考：<https://github.com/markusn/color-diff>；抖动矩阵参考：<https://github.com/makew0rld/dither>。
- 高质量 OKLab K-Means/WuQuant 参考：<https://github.com/IanManske/quantette>。MIT/Apache-2.0。
- 实体色卡最终应独立收集并校验；开源跨品牌表只作为启动数据。保存来源、版本和验证状态，修复重复色号后才能发布。

## 10. 完成标准

- 三个 Tab 数据贯通，可离线完成完整流程并恢复历史项目。
- 10～300 格图纸交互流畅，500×500 可生成、保存和制作；生成期间 UI 不冻结。
- 同一输入和配置生成结果可复现；严格库存模式不得生成超库存图纸。
- 项目保存再打开后，图纸、编辑历史摘要、库存预留和制作进度一致。
- 所有自动清理均可预览、撤销；导出统计与实际网格计数一致。

