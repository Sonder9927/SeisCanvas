# SeisCanvas Validation Index

**v0.1.0 final acceptance entry:**
[`v0.1.0/RELEASE-VALIDATION.md`](v0.1.0/RELEASE-VALIDATION.md). Start there for
the final audit, regression results, clean-wheel installation, artifact
contents/checksums and remaining limits.

## v0.1.0

- [Release Validation — final acceptance entry](v0.1.0/RELEASE-VALIDATION.md) —
  final release-candidate audit, tests, clean-install proof and distribution
  checks.
- [v0.1.0 validation index](v0.1.0/README.md) — current entry plus the complete
  historical map.
- [Synthetic data & examples organization](v0.1.0/SYNTHETIC-DATA-ORGANIZATION.md) —
  final reference audit, fixture generation, three curated examples and package
  boundary (2026-12-20).
- [Post-final validation archive](v0.1.0/archive/post-final/README.md) —
  geographic resources, CLI UX, Final Polish, split colorbar, terrain/fault
  colors and geographic-default styling.
- [FV-1 → FV-5 final-validation phase](v0.1.0/FINAL-VALIDATION.md) — the
  2026-12-18 milestone report, retained as dated history (not the current
  acceptance entry).
- [v0.1.0 archive](v0.1.0/archive/) — Stage 0–5, UI refinement, release
  candidate, dual color scale and minimal-configuration process reports.
- [v0.1.0 evidence assets](v0.1.0/assets/) — selected screenshots,
  publication samples and machine-readable evidence. The full image corpus is
  in Git; only the selected release evidence is archived here.

## Finding what you need

| Question | Start here |
|---|---|
| Is v0.1.0 ready for release? What changed and what is unverified? | [RELEASE-VALIDATION.md](v0.1.0/RELEASE-VALIDATION.md) |
| How do I run or configure the workbench? | [User guide](../user-guide/README.md) · [中文指南](../user-guide/README.zh-CN.md) · [AI guide](../ai/CONFIGURATION.md) |
| Why was a design choice made? | [ADR index](../adr/README.md) · [design baseline](../design/SeisCanvas-v0.1.0-Design.md) |
| What happened in an earlier stage? | [v0.1.0 archive](v0.1.0/README.md) |
| What is current end-user/project behaviour? | [README](../README.md) · [architecture](../ARCHITECTURE.md) · [CHANGELOG](../../CHANGELOG.md) |

## Archive convention

- Historical reports keep their original date, scope and conclusions. They are
  evidence for the time they were written, not current acceptance criteria.
- Superseded limitations are not silently erased: the current final entry
  records which earlier limits were addressed and which remain.
- Evidence assets are grouped by topic under
  [`v0.1.0/assets/`](v0.1.0/assets/); the complete historical screenshot corpus
  is intentionally excluded from the sdist to keep the source package small.
- New validation reports belong under `docs/validation/<version>/`.
