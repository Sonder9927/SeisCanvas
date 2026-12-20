# ADR-0009：v0.1.0 Release Candidate 的持久化、Publication Style 与缓存决策

- 日期：2026-12-18
- 状态：已实现并验证的 RC 决策；原始 design baseline 未修改
- 验证：[`docs/validation/v0.1.0/archive/RELEASE-CANDIDATE.md`](../validation/v0.1.0/archive/RELEASE-CANDIDATE.md)
- 前置：[`ADR-0008`](ADR-0008-ui-refinement.md)

## 1. Custom CPT 是工程资产，而非会话变量

工程持久化目录为 `<project>/.seiscanvas/colormaps/`；每个接受的 CPT 以原始
字节的 SHA-256 命名为 `<sha256>.cpt`，旁带 `<sha256>.json`（名称、原文件名、
id、schema）。`colormap.cpt_id` 保存这个完整 64 位十六进制 id；路径仅作为旧
`colormap.cpt_path` 的兼容信息保留（若二者都有，id 是权威引用）。

- 导入仍先做既有 normalized-palette 去重，再做 name conflict 检查；冲突
  不覆盖。去重结果对 persisted library 同样生效，服务重启后能从 store 重建。
- 未保存的空工程使用内存 store，避免把 CPT 写进启动 cwd；Save As 把当前
  store 复制到目标工程，open 切换至该工程自己的 store。
- 旧工程打开时把可读的 `cpt_path` 内容迁移进 store 并加上 id；迁移不覆盖
  不可读/缺失文件。`cpt_id` 在 store 中缺失或损坏时返回显式 `cpt_missing`，
  不回退到同名 builtin 或旧路径。这样工程可复现，也不会静默换色标。

## 2. Publication Style 是一个由 config 派生的显式对象

`render/publication.py::PublicationStyle.from_settings(config.style)` 集中
保存字号、线宽、刻度、网格、色条几何、剖面线宽等；默认值以 18 cm 物理图件
上的 pt 为准，不随 preview DPI 或 UI 主题缩放。字体解析先试用户请求，再按
Helvetica → Arial → Liberation Sans → DejaVu Sans，并把 requested/resolved/
substituted 写入 metadata。Helvetica/U+2192 缺字的问题通过使用可用的
`A–A′` 标题记号解决，并删去地图标题中重复的 representation 文案。

`layout.width_cm` 仍是唯一物理宽度存储；`layout.width_unit` 是 Inspector 的
显示单位（cm/inch），避免浮点换算漂移。高度仍由投影/剖面真实纵横比推导。
默认背景保持白色；UI Light/Dark/System 不影响图件。

导出时在局部 Matplotlib `rc_context` 设置 `pdf.fonttype=42`、
`svg.fonttype=none` 和 SVG 字体 fallback；不改变全局默认。连续地形/模型
栅格在矢量文件里作为 image 嵌入（减少无意义 quad path），文字/坐标框/
线/符号仍是矢量/可编辑文本。出版风格不是 AGU 强制规范，默认值可编辑。

## 3. 缓存只复用科学输入相同的结果

`ProjectState` 有两级 process-local 缓存：

1. **MapPreparation LRU（≤4）**：键包含除 `colormap/style/layout/export` 外
   的完整 config（模型、视图级层、切片、reference、mask、插值等）+ base_dir。
   颜色/文字/图件宽度变化重算 color scale，但不重采样值、mask 或 reference；
   级层或任何科学配置变化是 miss。
2. **相同 config 的最后 render**：key 为 state revision + data signature +
   base_dir；同 revision 的重复 preview 返回同一结果，revision 更新即 miss。

数据签名变化清空缓存，open 重新加载、Save As 搬迁目录时清空。缓存保存的是
共享 model 的切片数组（240² 时约 0.447 MiB/prep），不会把多个完整模型复制。
缓存命中只是性能优化；测试比较 cached/fresh 的数组（NaN-aware）、科学
metadata 和 PNG SHA-256，证明无科学或视觉变化。`render_export_bytes` 可接受
同一 preparation，但 preview/export 仍共享同一 builder。

## 4. 非目标与边界

不修改科学公式/数据规范、默认色标方向、RdBu、插值/参考/掩膜算法、导出
格式/版本。未加真实数据、插件、批处理或新功能。实际可用性仍受原始 Design
的真实数据集、完整 CPT/`seis` 资源、Windows/Linux 验证等 pending 约束；
本轮没有 push、tag、发布或上传。性能结论仅为 macOS arm64 上列明合成
workload 的测量，不外推到真实大体量或跨平台。
