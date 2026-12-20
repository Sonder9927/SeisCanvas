# SeisCanvas 设计文档索引

## 规范基线

- [SeisCanvas v0.1.0 — Design Specification](SeisCanvas-v0.1.0-Design.md)
  （规范基线；SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`）

该文件在本次工作开始时位于 `docs/SeisCanvas-v0.1.0-Design.md`，与任务给出的
`docs/design/...` 路径不一致。Stage 0 开始时仅将其移入 `docs/design/` 并保留
原始内容与哈希，没有修改需求、默认值或范围。基线内的状态行仍是设计交付时的
历史状态；实际实施与验收状态记录在最终验证报告、历轮 validation archive 和
ADR 中。

- [Minimal Configuration & AI Guidance（v0.1.0 增量设计）](SeisCanvas-v0.1.0-Minimal-Configuration-Design.md) —
  用户提供的 MC-0…MC-4 目标；实施状态/实际 schema 以 [AI 指南](../ai/CONFIGURATION.md)、
  [MINIMAL-CONFIGURATION 验证](../validation/v0.1.0/archive/MINIMAL-CONFIGURATION.md) 为准

## 索引

- [架构决策记录（ADR）索引](../adr/README.md) — 全部有效决策（ADR-0001…0014），按主题索引
- [Validation 索引](../validation/README.md) — 当前 v0.1.0 的最终验收入口
  [`RELEASE-VALIDATION.md`](../validation/v0.1.0/RELEASE-VALIDATION.md) 与阶段/过程报告归档
- [Stage 0 地理数据提供商核验与契约](GEO-PROVIDERS.md) — 研究记录，不是下载或缓存实现
- [历史开发 Prompt 归档](../archive/prompts/README.md) — 原任务输入，非规范

后续实现决策追加到 [`docs/adr/`](../adr/README.md)，新的验证报告放到
`docs/validation/<version>/`；不要改写这里的规范基线或旧 ADR 的历史结论。

## 使用、开发与发布文档

- [架构](../ARCHITECTURE.md)
- [用户指南](../user-guide/README.md) · [中文用户指南](../user-guide/README.zh-CN.md) · [数据模板](../user-guide/DATA-TEMPLATES.md)
- [文档总索引](../README.md) · [开发指南](../DEVELOPMENT.md) · [发布指南](../RELEASE.md) · [变更日志](../../CHANGELOG.md)
