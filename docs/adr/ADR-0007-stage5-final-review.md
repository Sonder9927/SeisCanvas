# ADR-0007：Stage 5 最终预发布复核的参考来源、掩膜与色条决策

- 状态：2026-12-18 最终预发布复核记录（accepted for this review）
- 版本：0.1.0 development candidate
- 规范基线：[`SeisCanvas-v0.1.0-Design.md`](../design/SeisCanvas-v0.1.0-Design.md)
  （哈希不变 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`）

本 ADR 记录用户对 Stage 5 合成验收进行最终复核时发现的缺口和实现选择。
只补充原设计已经要求的行为，不改变科学定义、默认色标或数据。

## 1. 垂直剖面的显示掩膜与“有效样本”含义

Stage 5 报告中“9 个深度 × 201 样本全 1809 个值有限”描述的是
`vertical_section()` 的原生采样结果，**不是最终绘制数据**。现有的
`build_section_figure()` 已经在 `pcolormesh` 之前调用与地图相同的
`_display_mask()` / `_target_mask()`，按 `station_hull` 屏蔽凸包外的列。
复核在真实 Stage 5 FFT 配置上确认：

- 原生 `vertical_section`：9×201 全部有限（1809）；
- 最终 `QuadMesh`：184 个允许列 × 9 = **1656 finite / 153 masked**；
- 201 列中的首尾各 8/9 列位于台站凸包外，包含两个剖面端点；与独立
  Shapely 凸包 `intersects_xy` 算出的 184 列完全一致；
- 地图目标网格的 17,424 个有限像元也与同一个独立凸包完全一致；
- 把显示掩膜改成 `full` 后最终剖面为 1809/1809。

因此**不需要改采样数学或掩膜算法**。本次改动是在
`SectionInfo` 中如实暴露 `mask_method_requested/used/reason`、
`mask_station_layer`、`raw_valid_samples`、`valid_samples`、`masked_samples`，
并新增独立测试和更正报告措辞。

## 2. 外部与内嵌参考速度

`ReferenceSettings` 以可选、向后兼容的字段扩展 `method="explicit"` 的
显式来源：

- `path`：外部参考文件；支持带头部的 CSV/TSV/空白表（`depth`/`period`
  列 + `vs_reference` 等值列）、无头部的一列值或两列（level,value）表，
  以及 1 维参考变量的 NetCDF；
- `variable`：文件名中的值列/NetCDF 变量名；缺省按
  `<target-variable>_reference`、`<target-variable>`、`reference` 依次匹配；
  单独使用 `variable`（没有 `path`）表示读取模型 NetCDF 源文件中的内嵌
  1 维变量（例如 `vs_reference(depth)`）；
- `units`、`level_units`：表文件的显式值单位和层级单位；NetCDF 可从变量/
  坐标的 CF `units` 属性读取。**从不根据文件名或数值猜测单位**。

层级在单位转换后必须与模型原生 depth/period 层逐项匹配；数值单位必须可
转换为目标速度单位（相对模型的内嵌/外部显式参考按已有的绝对 km/s 约定）。
显式来源的参考值、层级和来源说明进入 `ReferenceProfile` notes，不变成
普通模型变量。`Save As` 的路径 rebase 也覆盖模型级和变量级 reference path。

未扩展为 UI 表单字段：UI 的 `参考速度` 表单仍编辑 inline 规则；外部/内嵌
来源通过保存的 TOML 配置。表格模型内的独立内嵌参考列不属于本版范围；
多文件 NetCDF 的参考变量合并只做共同的逐层一致性校验，未用真实数据验证。

## 3. 色条位置

`ColormapSettings.colorbar_position` 新增，默认 `"right"`（保持旧几何不变），
可选 `"right" | "left" | "top" | "bottom"`。`left/right` 为竖排，
`top/bottom` 为横排；构建地图和剖面共用同一布局几何辅助函数。默认的右侧
几何和所有科学值不变；只改变摆放与相应留白。刻度/标签侧和轴标签位置随
位置调整，`_colorbar_layout` 有画布内边界检查。前端 `色标` 面板提供选择，
选择后仍走同一个 PUT config → preview 路径。

## 4. CPT 重复检测和命名冲突

1. 规范化签名比较：将 CPT 的定义域归一化到 [0,1] 后比较全部 stops 的
   位置/颜色、离散标志、B/F/N 特殊颜色；对内置色标在 0…1 的 256 个采样
   （加 CPT 端点/分段位置）逐色比较。只有实际颜色证据一致才报告重复；
   不做文件名/哈希或模糊近似判断。
2. 重复查找先与内置白名单比较，再与当前本地服务会话中已经接受的 CPT
   比较。找到重复时不新增注册项；`/api/colormaps/import` 返回
   `deduplicated=true`、`duplicate_of` 和规范 descriptor。
3. 名字冲突（如自定义 CPT 名为 `RdBu` 但颜色不同）返回
   `colormap_name_conflict`，不替换内置/已导入颜色。相同名字且签名相同
   在冲突检查之前按重复处理。
4. `Colormaps` 注册表是本机服务进程内内存状态，不写入科学数据或配置；
   服务重启后的跨会话 CPT 重复检索不属于本版承诺（与内置重复仍可重新
   识别）。CPT 颜色条显示、反转、哈希和原有严格解析语义未变。

前端上传 CPT 后调用该 import 端点：用户 CPT 与内置证明相同时自动使用
内置色标；与先前 CPT 相同时使用规范名称但仍保留本次上传的本地 path
（避免跨临时工程引用旧路径）；不同内容的同名 CPT 被拒绝并显示原因。

## 5. 缩放/平移后的坐标与选点

复核未发现新算法错误。浏览器 `getBoundingClientRect()` 已包含 CSS
`translate/scale`，pointer 坐标据此映射到自然图像像素；查询 API 和
`section.start/end` 用同一点位结果。最终 E2E 在放大 1.5625 并拖动平移后
重新查询同一自然点位，经纬度与原查询一致（差 < 0.02°、像元差 < 1 px），
随后 Split 中缩放/平移后的 A/A′ 选择结果与 section endpoint 逐位一致。
不为此改变事件或坐标算法，只补真实浏览器断言和报告证据。
