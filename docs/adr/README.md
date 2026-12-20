# SeisCanvas Architecture Decision Records

本目录统一保存 v0.1.0 的架构/实现决策（ADR），是 [`docs/design`](../design/README.md)
之外独立的决策索引。原始规范基线仍是
[`SeisCanvas-v0.1.0-Design.md`](../design/SeisCanvas-v0.1.0-Design.md)
（SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`，
不改写）；验证证据在 [`docs/validation/v0.1.0`](../validation/v0.1.0/README.md)，
最终验收入口是 [`RELEASE-VALIDATION.md`](../validation/v0.1.0/RELEASE-VALIDATION.md)（FV 的 [`FINAL-VALIDATION.md`](../validation/v0.1.0/FINAL-VALIDATION.md) 保留为历史阶段报告）。

所有列出的 ADR 都保留、未删除；它们分别记录各自范围的实施决定和验证边界。
表中的状态是作出该决定时的历史范围，当前发布判定以
[`RELEASE-VALIDATION.md`](../validation/v0.1.0/RELEASE-VALIDATION.md) 为准；后续
决策只追加新的 ADR，不覆盖原 baseline 或旧 ADR 的历史结论。

| ADR | 决策主题 | 状态/范围 |
|---|---|---|
| [ADR-0001](ADR-0001-stage0-skeleton.md) | Stage 0 骨架、CLI/API 与关键链路 | Accepted；Stage 0 |
| [ADR-0002](ADR-0002-stage1-data-engine.md) | Stage 1 数据引擎、参考速度、插值与掩膜 | Accepted；Stage 1 |
| [ADR-0003](ADR-0003-stage2-renderer.md) | Stage 2 地图/剖面绘图、色标与地理资源 | Accepted；Stage 2 |
| [ADR-0004](ADR-0004-stage3-workbench.md) | Stage 3 Web 工作台、保存/恢复、交互与导出 | Accepted；Stage 3 |
| [ADR-0005](ADR-0005-stage4-release.md) | Stage 4 发布加固、性能与发布判定 | Accepted as development-candidate；真实数据/跨平台 pending |
| [ADR-0006](ADR-0006-stage5-synthetic-validation.md) | Stage 5 合成模型综合验收与优化 | 合成验收通过；真实数据 pending |
| [ADR-0007](ADR-0007-stage5-final-review.md) | 参考来源、剖面掩膜、色条位置与规范化 CPT 去重 | 最终预发布复核决定 |
| [ADR-0008](ADR-0008-ui-refinement.md) | v0.1.0 UI-Refinement 的界面、通用模型与字段决策 | 已实现；合成/浏览器证据 |
| [ADR-0009](ADR-0009-release-candidate.md) | CPT 持久化、Publication Style、进程缓存 | 已实现并验证的 RC 决定 |
| [ADR-0010](ADR-0010-dual-color-scale.md) | 垂直剖面双色标：固定深度 / Moho | 已实现并验证的 DS-1→DS-5 决定 |
| [ADR-0011](ADR-0011-final-validation.md) | Final Validation 的缓存文件身份与窄幅 Publication Style 修复 | 已实现并验证的 FV 决定；范围冻结 |
| [ADR-0012](ADR-0012-minimal-configuration.md) | 极简路径配置、可信元数据默认、Web 容错与 AI 配置指南；有意改变缺省 view 语义 | 已实现并验证的 MC 决定；v0.1.0 |
| [ADR-0013](ADR-0013-geographic-resources.md) | 内置 Natural Earth 1:50m、ETOPO 2022 区域自动下载、共享缓存与 Inspector 地理图层 | 已实现并验证的 GR 决定；v0.1.0 |
| [ADR-0014](ADR-0014-cli-terminal-ux.md) | 英文 Rich CLI、启动状态、q/r/o/h 快捷键、安全重载、网页 revision 通知与最终仅预览同步补充 | 已实现并验证的 CLI-UX 决定；v0.1.0 |

## 相关入口

- [设计文档索引](../design/README.md) · [最终验收报告](../validation/v0.1.0/RELEASE-VALIDATION.md)
- [v0.1.0 验证索引（最终验收入口 + 过程/阶段报告归档）](../validation/v0.1.0/README.md)
- [历史开发 Prompt 归档](../archive/prompts/README.md)
- [架构说明](../ARCHITECTURE.md)
