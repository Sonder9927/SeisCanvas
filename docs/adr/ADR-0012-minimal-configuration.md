# ADR-0012：极简配置、元数据解析与 AI 配置指南

- 日期：2026-12-18
- 状态：已实现并由 MC-0…MC-4 的合成验收验证；v0.1.0，无内置 AI 服务
- 版本：0.1.0
- 前置：[ADR-0011](ADR-0011-final-validation.md)；验证：[MINIMAL-CONFIGURATION](../validation/v0.1.0/archive/MINIMAL-CONFIGURATION.md)
- 指南：[English](../ai/CONFIGURATION.md) · [简体中文](../ai/CONFIGURATION.zh-CN.md)

## 1. 背景与有意改变

用户准备工程的高门槛来自重复抄写模型 id/名称、格式、默认视图及大段显示默认值。本决策让
**同一个 v1 schema** 同时表达“极简初始工程”和“保存后的完整可复现工程”，不创建第二种
配置格式。原规范中“缺少 `view.model` 即空工程”的初始化语义被有意收窄：**没有 `[view]`
表**且存在模型的初始配置会安全自动初始化；只要 `[view]` 表存在（包括仅 `type = "map"` 的
清空选择状态），就不自动选模型。保存后的完整配置永远显式保留该状态。

`version` 缺省按 v1 处理，显式未知版本仍严格拒绝。极简模型的 `id`/`name` 可省略：
ID 取文件 stem，纯同名但不同路径时附加稳定的 8 位路径哈希；同名文件不产生 ID 冲突，
完全相同的重复路径被诊断。`project.name` 缺省取 TOML 文件名 stem。图层 ID 同样由
type 加路径 stem 确定性生成。显式 ID 或名称一旦存在就优先，保存后 ID 不再随路径变化。

## 2. 安全默认与科学边界

- **只从可信元数据取科学事实。** NetCDF 的一维坐标只有在 CF `standard_name`/`axis` 明确
  含义且单位存在时才用于极简解析；非标准坐标名通过现有 `axis_map` 显式声明。变量/坐标的
  单位、`positive`（深度方向）、`representation`、`crs` 及可用的 `depth_datum` 来自文件属性
  或显式 TOML。缺 CRS、缺深度方向、缺单位、速度类变量缺绝对/相对表示，均成为带模型和字段
  的未解决错误（元数据严格模式，见 §3）；不从数值范围、`z`、方法名或文件名猜测。未知单位的标量可保持 `unknown`
  按原量显示，但绝不转成异常。
- **只从已有默认取绘图参数。** 色标、Publication Style、布局、导出、插值、掩膜与剖面色标
  都继续由打包的 v1 `defaults.toml` / Pydantic 默认值决定；没有第二套默认系统。只有文件
  不能提供的声明才会被要求补写。CSV 需要明确 units/representation/crs/depth_positive；
  非标准表头用现有 `columns` 映射，`x/y/z/stlo/stla` 不自动当坐标。
- **自动视图**仅在 `[view]` 缺省时：按输入文件顺序选第一个可成功载入的模型及其第一个
  变量；只选模型的真实原生层，偶数取较低中位（数值不插值）；已知表示 absolute/relative
  时 mode 同它，未知时保持原量并警告；默认为 map。
- **自动区域**仅在 `map.region` 缺省时：从所选/首个可载入模型的有限经纬度分支计算
  floor/ceil 整数边界，至少留 1° 且加 5% span 的向上取整留白，跨 180° 使用连续经度
  （如 177…183）。自动结果写入当前内存配置，显式保存后成为项目状态；此后切换模型不
  覆盖它。空工程仍保留旧的 `[107, 117, 30, 40]`。
- **不静默丢错。** 多模型项目中某个模型不能载入时，Web 保留其他合法模型可切换，并把
  该模型的明确错误作为项目 warning 显示；CLI `validate` 始终严格，任何未解决模型都会
  非零退出。Web 在存在未解决模型时拒绝保存，防止把缺失科学声明保存成旧的默认值。
  内部标记只用于运行时；永不写入 TOML。

## 3. 元数据严格模式与旧完整 TOML 的兼容边界

元数据必需性**不是**由模型是否写了 `id`/`name` 决定的。含模型文档采用元数据严格规则，
除非它是旧完整文档（legacy-complete）：原 v1 完整文档表面显式包含 `version`、`[view]`
表及 `map.region`。旧完整文档对省略字段沿用原 schema 默认值（例如 `crs` 的 EPSG:4326、
`depth_positive` 的 down、`representation` 的 unknown），从而保持旧完整 TOML 向后兼容；
显式设置照旧优先。该判定**完全不读取模型 `id`/`name`**；只给极简/部分文档添加
`version = 1`、id 或 name 不会改变严格模式。缺这三项旧完整要素之一就采用严格规则，
因此极简路径配置无论是否写 id/name 都要通过单位、CRS、深度方向、速度类表示等检查。
未达到旧完整表面的旧部分配置若依赖这些隐式旧默认值，会按新设计显式失败；这是有意的
安全收紧，完整显式 TOML 不在此列。

回归覆盖：在带显式 `version`、`id`、`name` 的极简形状中分别去掉 units / crs /
depth_positive / representation，四者都必须报缺字段；反之，带显式 `version` + `[view]` +
`map.region` 的旧完整表格文档即使省略 crs/depth_positive 仍按旧默认加载。详见
MINIMAL-CONFIGURATION 的 MC-1 follow-up “元数据校验策略复核修正”。

## 4. 用户私有真实模型试用的兼容性补丁

用户提供的未公开真实模型试用（仅只读、不提交）暴露了两个原有摩擦：显式完整表格模型
省略 `delimiter`（默认空白导致合法逗号 CSV 解析错），以及 `mask.method="station_hull"` 但
未写 `mask.stations` 且存在唯一 station layer。新规则：**省略** header/delimiter 时，对所有
表格模型做实际行检测（显式值优先）；若显式 `station_hull` 且 `mask.stations` 缺省、项目恰好
只有一个 station layer，则绑定它，多个台站层仍要求显式名称。两者只使之前失败的安全配置
可用，不改变已有显式设置的语义。详见 MINIMAL-CONFIGURATION MC-2.1/剩余限制。

## 5. 保存与兼容性

打开/验证从不写原 TOML；只有用户显式 Save/Save As 才原子写出当前有效配置：显式
`version`、项目名、自动解析的视图与原生层、有效 region、单位/表示/CRS/深度方向/ID
和完整显示设置。缺省的单位/表示/CRS 由文件属性或 TOML 声明解析后写入，保存后的文件
重新打开不再自动初始化。另存继续沿用现有相对路径 rebasing、稳定 ID 与 CPT 引用迁移。

已有旧完整 TOML：显式 `version = 1`、`[view]` 与 `map.region` 的文档保持原有选择、区域、
科学默认（见 §3）与绘图输出。没有 `[view]` 的新/部分文档现在自动选视图；没有
`map.region` 时从模型自动适配；这些文档采用元数据严格规则。
这与新设计目标一致，并由同一 `ProjectConfig`/`resolve_minimal_project` 入口在 CLI、Web、
API 与测试中共用。

## 6. 被拒绝的替代方案

- 新建一套 minimal schema、或给所有科学字段设置“看起来合理”的默认值：会导致两套解析
  与不安全语义，拒绝。
- 从文件名/数值范围推断单位、基准、物理类别或周期：可能伪造科学结论，拒绝。
- 自动自动保存或把 `auto` 写进可复现配置：破坏只读打开语义并丢失结果，拒绝。
- 通过只跳过错误模型让 CLI 也成功：伪造项目有效，拒绝；CLI 严格、Web 显式警告并支持
  切换其他合法模型。
- 用空 `[view]` 之外的新标记表达清空选择：现有“`[view]` 存在即显式”规则足以表达且不
  改现有 schema，采用该规则。

## 7. 实现与后果

实现集中在 `src/seiscanvas/project/minimal.py`，由 `project/config.py` 的所有加载入口调用；
`io/registry.py` 增加显式按模型容错的可选路径（默认严格），`server/state.py` 保留 warning/
模型错误并阻止未解决状态保存；CLI 打印自动选择。新增 `tests/integration/test_minimal_configuration.py`、
AI 指南两个语言版本及同步脚本、`docs/ai/minimal-configuration/` 的合成最小示例、浏览器
验证截图和 ARCHIVE 报告。没有改科学算法、原 design baseline、原合成数据或版本。
