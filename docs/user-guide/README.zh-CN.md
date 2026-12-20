# SeisCanvas 用户指南（v0.1.0）

[English user guide](README.md) · [文档总索引](../README.md) ·
[最终验证报告](../validation/v0.1.0/RELEASE-VALIDATION.md)

SeisCanvas 是本机运行的科研绘图工作台：读取表格、NetCDF 或 GMT NetCDF 风格的地震学
模型，用显式坐标/单位/参考与真实 Matplotlib + Cartopy 几何生成地图和垂直剖面。
服务只绑定 `127.0.0.1`，不需要云服务、CDN 或 AI 服务。终端输出为英文；浏览器界面
支持中英文。

## 1. 启动

需要 **Python 3.12** 和现代桌面浏览器。仅在从源码重建前端时需要 Node.js 24。

```bash
# 从源码目录
uv sync
uv run seiscanvas web --no-browser        # http://127.0.0.1:8765

# 或使用最终 wheel
python -m pip install /path/to/seiscanvas-0.1.0-py3-none-any.whl
seiscanvas --version
seiscanvas web --no-browser
```

当前目录没有 `seiscanvas.toml` 时，程序从**内存中的未保存空工程**启动，不写文件。
默认区域为 107–117°E / 30–40°N、Mercator，内置 Natural Earth 1:50m 海洋/陆地/
湖泊/海岸，因此没有模型也能离线画坐标地图。

```bash
uv run seiscanvas init                    # 创建 ./seiscanvas.toml，不覆盖已有文件
uv run seiscanvas validate                # 验证配置并加载模型/台站数据
uv run seiscanvas web

uv run seiscanvas validate examples/velocity_3d/seiscanvas.toml
uv run seiscanvas web examples/velocity_3d/seiscanvas.toml --no-browser
```

仓库内示例都是**合成数据**（synthetic），不是实测结果。三个独立精选示例：
[phase_velocity](../../examples/phase_velocity/README.md)（二维多周期）、
[velocity_3d](../../examples/velocity_3d/README.md)（三维切片与剖面）、
[moho_section](../../examples/moho_section/README.md)（Moho 地壳/地幔双色标）。
见[示例索引](../../examples/README.md)。`web` 的 `--port N` 只改变回环端口；没有
公开监听选项。端口被占用或显式配置无效时会非零退出并显示原因。
`--no-browser` 只禁止自动打开浏览器，交互式终端中手动 `o` 仍可打开。

### 终端快捷键

交互式终端中：`q` 退出，`r` 重新读取同一 TOML 及模型/台站数据，`o` 打开浏览器，
`h` 显示帮助；Ctrl+C 仍可退出。管道、重定向、CI 等非交互运行会自动禁用这些按键与
spinner。Rich 输出只使用英文，并遵循 `NO_COLOR`。成功启动后面板显示
`SeisCanvas 0.1.0`、配置路径或内存模式、模型数量、URL 与 `Status running`。

成功的 `r` 会递增显式的 reload generation；空闲标签页随后读取磁盘并刷新工程。
失败时保留旧工程、数据与可用预览。普通状态 revision（例如保存或资源缓存到达）
只刷新预览/项目状态，不替换你的未保存配置草稿。

## 2. 界面导览

- **左栏**：模型列表与导入；图层列表（可见性、顺序、选择、删除）。
- **中央**：地图 / 剖面 / 分屏。地图有 fit、缩放、平移和真实点位查询；点位读数据
  当前显示的 render id 与 revision。地图查询与当前预览同步，旧 revision 的查询由
  服务端以 `409 stale_render` 拒绝，前端不会让过期响应覆盖新编辑。
- **右侧 Inspector**：`色标`、`地图`、`数据`、`样式`、`导出` 标签。
- **底栏**：服务状态、最后点击的经纬度、点位数值/来源/单位、渲染 revision 与像素
  尺寸，以及实时预览/手动应用状态。

左右面板可折叠、拖拽宽度，并写入浏览器 localStorage（不是科学配置）。主题有浅色/
深色/跟随系统；**科学图件的背景**在 `样式` 中另一项设置，默认白色，和界面主题独立。

### 交互与发布样式

- 默认“实时预览”：每次合法编辑经约 320 ms 防抖后校验并更新预览。也可切到
  “手动应用”，编辑只在按 **应用** 时提交。更新被拒绝时保留上一个合法预览和可编辑
  草稿；撤销/重做可用工具栏或 Ctrl/Cmd+Z、Ctrl/Cmd+Y。
- `样式` 提供 Publication Style（Helvetica 回退链，缺失时明确报告实际字体）、
  字号、轴线/刻度、色条长度、间距等物理点设置，以及 cm/inch 图幅宽。`导出` 支持
  PNG（300/600 DPI 或自定义）、PDF（嵌入 CID 字体）和 SVG（可编辑文字）；它们与
  预览走同一服务端 figure builder。
- A/A′ 剖面端点可直接在地图上点选：选 A 后单击地图，再选 A′ 并单击。`Esc` 取消
  待完成的点选。端点、深度范围、采样数、aspect 都写入工程 TOML。
- 输出文件默认不覆盖，附 JSON sidecar（revision、参数、引用、色标、font、SHA-256）。

## 3. 首个工作流程

1. 启动后查看中央地图；默认无模型、无数据，但内置海岸线和坐标框架可用。
2. 点击 **添加模型**，上传/引用表格或 NetCDF。检查器会显示列/维度；科学含义
   （单位、深度方向、representation、CRS）必须由文件声明或显式填写，不能靠文件名猜。
3. 用快捷栏选择模型、变量、深度或周期层、absolute/relative 显示方式。非深度模型
   没有剖面，界面会说明原因而不是生成假剖面。
4. 在 Inspector 的 **色标** 选择实际色带或导入 CPT，设置范围模式（自动/有效值/
   百分位/手动）、中心、对称、反转、色条位置/标签/刻度。
5. **地图** 中改区域、投影、地理图层。内置 1:50m 图层离线可用；1:10m 需显式下载。
6. **数据** 中选插值方式、mask 类型、reference 速度策略。缺失数据保持 unavailable/
   no_model 等真实状态，不会填补。
7. 需要剖面时切到 `剖面` 或 `分屏`，选择端点与深度范围；可切换剖面双色标。
8. 保存（Ctrl/Cmd+S，或 **另存为**）并导出。保存、导出都会先应用当前合法草稿。

## 4. 图层与地理数据

内置 Natural Earth 1:50m：海岸线、陆地、海洋、湖泊、国界和一级行政边界。默认
海洋/陆地/湖泊/海岸线可见，行政边界与地形隐藏。你自己的 `[[layers]]` 数组会**替代
整个默认图层列表**，不是合并进去；需要默认图层时请把它复制到配置里。

**地图 → 地理图层** 的紧凑卡片可改可见性、来源（auto/builtin/cache/file）、1:50m
或 1:10m、颜色、线宽、线型及下载状态。对 1:10m 按 **下载 1:10m**，对地形按
**获取当前区域地形**。`auto` 优先使用内置 50m 资源；改样式不会触发下载。

### 默认地理线层级（宽度均为物理 pt，DPI 无关）

| 线 | 颜色 | 线宽 | 线型 |
|---|---:|---:|---|
| 海岸线 | `#454545` | 0.50 pt | 实线 |
| 断裂线 | `#000000` | 0.85 pt | 实线 |
| 国界 | `#777777` | 0.35 pt | 虚线 |
| 一级行政边界 | `#999999` | 0.25 pt | 虚线 |
| 湖泊边界 | `#808080` | 0.30 pt | 实线 |

- 速度场在 z10、行政边界 z18、海岸线 z20、断裂 z25；断裂在速度场和一般边界之上。
- `FaultLayer.halo` 默认 `false`；界面勾选 **白色细描边** 或配置 `halo=true` 可在断裂
  下加一条总宽 `linewidth + 0.6 pt` 的白色底线，改善深色 RdBu 异常上的可辨识度。
- 湖岸由 `edgecolor` / `linewidth` / `linestyle` 控制，湖面 `color` 另设；海岸/断裂/
  边界可改线型。旧 TOML 显式写下的颜色、宽度、线型始终保留；省略字段才采用默认。
  在界面切换行政层级时，只重设仍等于旧层默认值的字段，自定义样式保留。
- 地形默认 `Greys` 色带 + hillshade；灰白 relief 是浅色背景。RdBu 是速度色带，改
  颜色/线宽不会改科学数值。

### 地形与 1:10m 下载

可见的 `source="auto"` 地形会在启动、打开/重载、启用，或 `map.region` 改到没有
有效缓存的新区域时后台排队取区域 ETOPO 2022 60″ 子集。下载线程不阻塞绘图；有效
缓存按 provider/version/四舍五入到 4 位小数的 bbox 复用，失败只报告 job 错误，
基础地图仍可用，未变化失败不因无关编辑自动重试。`15s` 需显式选择，不自动下载。
缓存位于平台用户缓存（测试可用 `SEISCANVAS_CACHE_DIR` 覆盖）并校验 manifest/SHA。
下载完成只使预览缓存失效，不会覆盖未保存设置。

## 5. 数据格式与最小配置

- CSV/分隔符表格：可带或不带表头；需显式 `columns` 映射（若不是标准列名）、
  单位、representation、CRS、深度方向/基准等文件无法携带的含义。
- CF 风格 NetCDF、GMT NetCDF 风格 `.grd`；可显式变量/轴名、单位、representation；
  多文件按层（`files`）可按周期/深度组织。自描述 NetCDF 可以只写路径。
- 台站表（经/纬必需）、断裂（DAT/GeoJSON/SHP）、地震（可选深度/震级）、本地
  NetCDF/GeoTIFF 地形和 ZIP/SHP/GeoJSON 矢量图层。列模板见
  [DATA-TEMPLATES.md](DATA-TEMPLATES.md)。
- 最小示例在 [`docs/ai/minimal-configuration/`](../../docs/ai/minimal-configuration/README.md)。
  完整字段规则见 [中文 AI 配置指南](../ai/CONFIGURATION.zh-CN.md) /
  [English AI guide](../ai/CONFIGURATION.md)。

```toml
# 元数据完整的 3-D 自描述 NetCDF 可以只写一行路径
[[models]]
path = "data/self-described-vs.nc"
```

省略的 model/layer id、name、view、region 等有确定的默认规则；保存后会写出完整的
可复现 TOML。文件没有提供且无法推断的科学元数据必须询问用户/显式填写。

## 6. 保存、文件安全与隐私

`seiscanvas.toml` 是经过校验的 schema v1 `ProjectConfig`；同一配置驱动 CLI 验证、
预览、导出和重开。保存原子化，默认不覆盖；**另存为**会把相对路径按新目录重定位。
没有自动保存，界面用 dirty 状态和关闭提示保护未保存编辑。

服务器只绑定回环地址；浏览器状态修改必须同源且带自定义头 `X-SeisCanvas-Request: 1`，
并检查允许的本地 Host。上传限制 200 MiB，写入工程 `uploads/` 并拒绝符号链接；导出的
文件由当前进程白名单提供，响应带 CSP/nosniff 等安全头。这是单用户本地工具，不是
带认证的多用户服务器。真实模型数据永不改写，也不要提交进仓库。

## 7. 限制与排错

| 现象 | 处理 |
|---|---|
| 只有坐标框、显示“未选择模型” | 添加并选择模型/变量；二维模型没有深度/周期轴。 |
| `更新被拒绝：…` | 阅读服务端校验信息，修正字段或撤销；上次合法预览保留。 |
| 剖面不可用 | 需要深度轴模型，并检查选中的模型、层、深度范围和 A/A′ 端点。 |
| 地理图层 unavailable / 下载失败 | 检查来源与状态；1:50m 离线可用；1:10m 需显式下载，地形需获取区域；离线失败后基础地图仍可用。 |
| CPT 被拒绝 | 仅接受支持的 RGB/HSV CPT；名称冲突会报告，不可覆盖已导入/内置名称。 |
| 改动暂未出现 | 等忙碌状态消失或按 **应用**；422 时草稿仍可修改，保存/导出会先应用。 |
| 端口被占用 | 停止占用进程或 `seiscanvas web --port N`；不会自动换端口。 |

已经验证的范围与尚未验证的平台/真实数据边界的准确表述，以
[最终验证报告](../validation/v0.1.0/RELEASE-VALIDATION.md) 为准。自动化证据主要基于
合成 FFT/MCMC/TPWT/control/hole 项目；用户的真实模型试用数据不随包分发。
Windows/Linux 尚未在实际主机上验证，CI matrix 的存在不等于通过。

## 8. 最小配置与 AI 辅助

先写保持科学含义所需的最少字段；不要复制无关默认值，不修改原始数据，不编造字段。
下面的提示词可交给你的 AI 助手（其应阅读对应的 AI 配置指南）：

```text
请阅读 SeisCanvas 的 docs/ai/CONFIGURATION.zh-CN.md，并检查我提供的实际科研数据文件，
为我生成尽可能简洁、可直接验证的 TOML 工程配置。优先只填写模型/图层路径，利用文件
自带元数据及程序默认值；只有必要时才增加列映射、单位、深度基准、物理量及显示方式。
不要复制无关默认参数，不改写原始数据，不编造科学信息、字段或文件路径。缺少影响科学
正确性的声明时先向我询问。完成后执行 seiscanvas validate（如果环境可用），提供 TOML、
验证结果及启动命令；未执行的验证明确注明。
```

更多入口：[文档总索引](../README.md) · [发布说明](../release-notes/v0.1.0.zh-CN.md) ·
[架构](../ARCHITECTURE.md) · [发布指南](../RELEASE.md) · [变更日志](../../CHANGELOG.md)。
