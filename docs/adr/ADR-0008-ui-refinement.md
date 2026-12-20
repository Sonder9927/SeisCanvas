# ADR-0008：v0.1.0 UI-Refinement 的实现决策

- 日期：2026-12-18
- 状态：实施决策；原始科学基线未修改
- 版本：0.1.0 development candidate
- 依据：`docs/design/SeisCanvas-v0.1.0-Design.md` 与
  `docs/archive/prompts/SeisCanvas-v0.1.0-UI-Refinement-Prompt.md`
- 验证：[`docs/validation/v0.1.0/archive/UI-REFINEMENT.md`](../validation/v0.1.0/archive/UI-REFINEMENT.md)

## 1. 通用模型能力与用户语言

模型视图能力只由已加载数据的坐标/层级/元数据推导：

- `level_axis == "depth"` → 深度模型，显示深度控制并允许垂直剖面/分屏；
- `level_axis == "period"` → 周期模型，显示周期控制，只允许地图；
- 没有层级轴 → 二维模型，隐藏层级控制并禁用剖面。

`frontend/src/labels.ts` 将内部枚举映射为中文用户标签（范围、统计域、掩膜、参考
区域等）。模型列表名称、ID、拓扑、轴和来源来自 `ProjectResponse.models`，
没有 TPWT/FFT/MCMC/ANT 的分支。导入面板只把格式/列映射/单位/表示形式当作
输入解释，不通过模型名推断类别。新增合成测试用任意名称和列名（`lon, lat,
period, c`）验证该原则；真实数据验收范围不变。

## 2. 双侧栏与固定视口

工作区改为真正的横向 flex 布局：左右面板保留用户宽度，中央面板 `flex:1`；
面板内部独立纵向滚动，页面 `html/body/#app` 固定 100dvh 且 `overflow:hidden`。
左右均可从各自标题栏折叠；折叠后保留 36px 的窄轨与带图标/竖排文字的展开按钮，
点击后回到原宽度和原 Inspector 标签。折叠状态、宽度和主题/预览模式保存在本机
`localStorage` 的 `seiscanvas.*` 布局偏好中，不进入工程 TOML。

`ResizeObserver` 驱动的现有 `MapPreview` fit 会在侧栏、工具条或窗口尺寸变化后
重算；缩放/平移、pointer→projection→lon/lat 查询及剖面选点语义不变。标题栏和
快速工具条不滚动整页。1024×768 作为可选补查无页面溢出（工具条会换行，此时推荐
先用标题栏中的折叠按钮腾出画布），但 v0.1.0 不承诺移动端/窄屏布局。

## 3. 深度/周期滑块和高频预览

`LevelControl` 以**原生层索引**为离散滑块步进（1..N；真实坐标值写入端点、
当前值和 `aria-valuetext`；非等距 MCMC 深度实测 0→10→20→40…→70），不把均匀
索引伪装成物理刻度。左右步进按钮到相邻的原生层；数字输入框允许范围内的任意
物理值，由服务端既有线性采样路径产生插值层。越界/空值不提交，保留可编辑文本
并显示可恢复错误（“恢复”或改到有效值）；原生 input 的键盘方向键用于相邻
层步进，不在全局劫持文本编辑按键。

拖动时每个 input 立即写配置值；`queueApply` 仍以 320 ms 防抖保留最后快照，
`mutateConfig` 的 `history:"replace"` 把连续拖动合并为一个 undo 步骤。旧预览
一直保留到新预览返回；现有 revision/sequence 守卫阻止过期响应覆盖最新状态。
层级改变不会重置 profile 端点，切换模型/变量按新模型的真实层级重新取值。

新增状态栏“实时预览 / 手动应用”切换：默认实时；手动模式下编辑只变更草稿并
显示“待应用”，不发送 `/api/project` 或 `/api/render/preview`，直到用户点顶栏
“应用”（保存/导出前若 dirty 仍按其既有语义先 apply）。切换回实时且存在
pending 时才应用。`autoApply` 和主题/布局一样是本地偏好，不写入科学工程。

## 4. Inspector 与 design tokens

统一 UI token 在 `frontend/src/styles.css`：中性灰蓝、单一低饱和蓝色强调色、
Light/Dark 语义变量、30–36px 控件、4/8/12/16 间距、5–8px 圆角、统一 focus
环。色彩对比：浅色 muted/panel 5.09:1、input 5.23:1；深色 5.72:1 / 6.12:1。
不使用远程字体/图标/CDN；表格与图件样式由原来的 Matplotlib 配置驱动，UI
主题不影响图件背景、色标、数据或字体。

Inspector 采用标题+分段标签+任务分组：色标方案/数值范围/色条/自定义色标/
范围详情，地图、数据、样式、导出统一元素。开关用真实 checkbox（视觉为 switch），
按状态显示范围上下限、中心/对称等设置；关闭色条不破坏其保存值；上传 CPT 使用
隐藏的带标签 file input + 按钮样式 label，保留真实解析/校验/去重并显示文件名和
提示。色标菜单显示真实色带 swatch和当前可用的已导入 CPT，不展示未提供的 `seis`
为有效选项；只有引用缺失色标时显示可操作警告。移除“白名单来源/未核实项/
colorbrewer:…/current_slice”等常驻工程文案，保留在设计/验证文档中。

顶部标题栏分为品牌/版本、工程名与保存状态、撤销重做/文件/应用/导出/主题；
无重复版本 chip。命名与隐藏状态不改变原操作语义（撤销/重做 title 仍保留）。

## 5. 不改变的内容与验证边界

未修改 Python 科学计算、数据类、TOML schema、默认 RdBu、图件布局引擎、导出
编码、wheel 依赖/分发。未新增真实数据；所有 ANT/深度/2D 测试数据由现有合成
数据临时重命名派生，未写回 `tests/fixtures/synthetic`。真实数据、完整
CPT、Windows/Linux 仍按原 Definition of Done 保留 pending；本轮只做 UI 专项。
