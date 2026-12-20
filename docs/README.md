# SeisCanvas Documentation

Start with the [project README](../README.md) for positioning, screenshots and
installation. This page is the map for the rest of the documentation.

## For users

| Document | English | 简体中文 |
|---|---|---|
| Interactive workbench guide | [User guide](user-guide/README.md) | [用户指南](user-guide/README.zh-CN.md) |
| Curated runnable examples | [examples index](../examples/README.md) | [同左](../examples/README.md) |
| Column/file templates | [Data templates](user-guide/DATA-TEMPLATES.md) | same files |
| Minimal TOML examples | [docs/ai/minimal-configuration](../docs/ai/minimal-configuration/README.md) | same examples |
| AI-assisted configuration | [AI configuration guide](ai/CONFIGURATION.md) | [AI 配置指南](ai/CONFIGURATION.zh-CN.md) |
| v0.1.0 release notes | [Release notes](release-notes/v0.1.0.md) | [发布说明](release-notes/v0.1.0.zh-CN.md) |

Configuration is a validated `seiscanvas.toml` (schema v1). The browser UI stays
bilingual; terminal messages are English by design.

## For maintainers

- [Architecture](ARCHITECTURE.md) — runtime, rendering, resources, state and
  safety invariants.
- [Development guide](DEVELOPMENT.md) — environment, commands, test layout and
  review rules.
- [Release and distribution guide](RELEASE.md) — final checks, packaging,
  checksums and the manual publication gate.
- [Frozen v0.1.0 design baseline](design/SeisCanvas-v0.1.0-Design.md) — its
  SHA-256 is `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`.
- [Design index](design/README.md) · [ADR decision index](adr/README.md) ·
  [development prompt archive](archive/prompts/README.md)
- [CHANGELOG](../CHANGELOG.md).

## Validation and evidence

**Current acceptance entry:** [v0.1.0 release validation](validation/v0.1.0/RELEASE-VALIDATION.md).

- [v0.1.0 validation index](validation/v0.1.0/README.md) — final milestones,
  historical phase reports, evidence assets.
- [Synthetic data & examples organization](validation/v0.1.0/SYNTHETIC-DATA-ORGANIZATION.md) —
  final fixture/reference audit, on-demand deterministic data and the three examples.
- [All validation versions](validation/README.md) — top-level validation index
  and archival convention.
- [Post-final validation archive](validation/v0.1.0/archive/post-final/README.md)
  — geographic resources, CLI UX, final polish, split colorbar, terrain/fault
  colors and geographic styling reports.
- [FV-1 → FV-5 phase report](validation/v0.1.0/FINAL-VALIDATION.md) — earlier
  final-validation milestone, retained as history.
- [Validation assets](validation/v0.1.0/assets/) — screenshots, publication
  samples and machine-readable evidence. The historical image corpus is kept
  in Git but deliberately excluded from the source distribution.

The current facts are summarized in the
[release validation report](validation/v0.1.0/RELEASE-VALIDATION.md); older
reports are dated evidence and are not rewritten. The unmodified design
baseline is the source of truth for scientific definitions, not for release
status.
