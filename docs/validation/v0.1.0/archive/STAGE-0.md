# SeisCanvas v0.1.0 — Stage 0 验证报告

| 项目 | 内容 |
|---|---|
| 阶段 | Stage 0：骨架和关键链路验证 |
| 日期 | 2026-12-17（Asia/Shanghai） |
| 验收状态 | **本机自测验收通过；用户已确认，进入 Stage 1（见 [STAGE-1.md](STAGE-1.md)）** |
| 版本 | 0.1.0（Stage 0 验收候选，不是已完成的 v0.1.0 发布） |
| 规范基线 | [`docs/design/SeisCanvas-v0.1.0-Design.md`](../../../design/SeisCanvas-v0.1.0-Design.md)，SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` |
| 实现决策 | [`ADR-0001`](../../../adr/ADR-0001-stage0-skeleton.md) |
| 地理 provider 核验 | [`GEO-PROVIDERS.md`](../../../design/GEO-PROVIDERS.md) |

> 本报告只声称 Stage 0 的验证结果。所有测试结果均来自本次在本机实际运行的命令；
> 未取得的输入、未运行的平台和失败/瞬态网络结果在 §10 单列。设计基线在开始时
> 位于 `docs/SeisCanvas-v0.1.0-Design.md`，与任务给出的路径不一致；仅移入
> `docs/design/`，原内容与 SHA-256 未改（见 [`docs/design/README.md`](../../../design/README.md)）。

## 1. 目标与边界

按照规范 §12 的 Stage 0：

- 交付 uv Python 包、CLI、FastAPI、React/Vite 构建；
- 默认空工程；默认地图区域 `[107, 117, 30, 40]`；单张 Matplotlib（Agg）预览；
- 浏览器选点与原图像素 ↔ 经纬度往返；
- 从 wheel 在不含 Node.js 的仓库外干净环境安装运行；
- 地理 provider 的文档/许可与最小下载核验；无数据、无网时仍能启动且状态准确。

验收要求：CLI `help/version/init/web/validate`、前端静态资源、默认区域、像素↔
经纬度边界/中心对照、端口冲突/退出、未找到资源可恢复，以及 wheel 不得漏掉前端。

本阶段**没有**实现模型读取/切片/参考速度/掩膜、地形与海岸线图层下载/缓存、
其他投影、CPT/色标应用、导出、完整三栏工作台或工程保存/恢复。Stage 0 的
`validate` 因此只验证 TOML 语法、schema 版本、字段约束和默认空工程形状；
`models` 等配置被明确拒绝而不是静默忽略。

## 2. 实现清单

| 部分 | 文件/位置 | 内容 |
|---|---|---|
| 包与依赖 | [`pyproject.toml`](../../../../pyproject.toml)、`uv.lock`、`.python-version`、`frontend/package-lock.json` | Hatchling src layout；Python ≥3.12；锁定 Python 与前端依赖 |
| CLI | [`src/seiscanvas/cli.py`](../../../../src/seiscanvas/cli.py)、`__init__.py`、`__main__.py` | `--version`/`--help`、`init`、`validate`、`web [--port] [--no-browser]`；端口预检；SIGINT 干净退出 |
| 工程配置 | [`src/seiscanvas/project/schema.py`](../../../../src/seiscanvas/project/schema.py)、`config.py`、`defaults.toml` | Pydantic v2 strict schema、打包默认 TOML、TOML 读取与错误定位 |
| 渲染核心 | [`src/seiscanvas/render/models.py`](../../../../src/seiscanvas/render/models.py)、`projection.py`、`geometry.py`、`preview.py` | Mercator 投影、坐标 ↔ 像素、面向对象 Matplotlib Agg 预览、元数据 |
| API | [`src/seiscanvas/server/app.py`](../../../../src/seiscanvas/server/app.py)、`state.py`、`schemas.py`、`queries.py`、`errors.py` | FastAPI 路由、内存状态、有界预览存储、批量坐标查询、结构化错误 |
| 前端 | [`frontend/src/`](../../../../frontend/src)、`frontend/e2e/` | React+TS+Vite+Zustand 单页；MapPreview 选点；加载/刷新/重试状态；Vitest 与 Playwright 测试 |
| 构建产物 | `src/seiscanvas/web/dist/` | Vite 构建的 `index.html`、favicon、hash 命名 JS/CSS；提交并由 wheel 收录 |
| Python 测试 | [`tests/unit/`](../../../../tests/unit)、[`tests/integration/`](../../../../tests/integration)、[`tests/packaging/`](../../../../tests/packaging) | 配置、投影/坐标真值、预览、API、CLI 进程、wheel 干净安装 |
| 文档 | `README.md`、[`docs/design/`](../../../design)、本报告 | 开发/运行/复现说明，ADR，provider 契约，验收证据 |
| 地理核验 | [`scripts/verify_geo_providers.py`](../../../../scripts/verify_geo_providers.py) | opt-in、仅标准库的联网 smoke check；不进入安装包、不下载完整全球文件 |
| 截图 | [`../assets/stage-0-default-map-1280x800.png`](../assets/stage-0-default-map-1280x800.png)、[`../assets/stage-0-selection-112E-35N-1280x800.png`](../assets/stage-0-selection-112E-35N-1280x800.png) | 真实 Playwright 浏览器运行截图 |

未使用虚构的地形、海岸线或速度数据。预览中没有外部底图；默认图只显示坐标框、
经纬网和刻度，界面明确标注“仅坐标框/资源不可用”。

## 3. 关键决策摘要

完整理由和替代方案见 [ADR-0001](../../../adr/ADR-0001-stage0-skeleton.md)。

1. **阶段边界可验证**：只接受规范 §9.1 的默认空工程结构；`models`/`section`、
   非默认图层和非 Mercator 投影被拒绝，不假装支持。Stage 0 没有修改/保存/
   导出 API，`revision` 固定为 1，默认工程不会因打开页面而写盘。
2. **投影与坐标**：`mercator` 用 EPSG:3395（WGS84 椭球 World Mercator），
   PROJ 定义带 `+over` 以保留 `[169, 181]` 这类跨日界线分支。像素以 PNG 左上角
   为原点，`axes_bbox_px` 是连续轴边界；y 轴显式翻转。Mercator 的投影中点不是
   地理中点：默认图中心像素约为 `35.154766°N`，而地理中点 `(112, 35)` 落在
   位图中心下方；没有把纬度错误地当线性坐标。
3. **预览**：`Figure` + `FigureCanvasAgg`，不用 pyplot；150 DPI，宽度来自
   `layout.width_cm`，高度保持真实投影纵横比；坐标/字体/背景由配置控制，字体
   替代记录在元数据并在界面显示。渲染串行加锁、在 `run_in_threadpool` 中执行；
   最多保留 8 个预览，不访问网络、不读缓存、不写盘。
4. **API**：`health`、`project`、`render/preview`、`render/{id}`（含 `/image`）、
   `query` 的最小稳定面；统一 `{"error":{code,message,field?,details?}}`；
   未知预览 404，旧 revision 409，越界 `in_map=false`，无数值时
   `value=null, value_status="no_model"`。
5. **前端**：React 19 + TypeScript + Vite 8 + Zustand 5，纯 CSS。Tailwind/
   shadcn/Lucide 及完整工作台组件留到 Stage 3，Stage 0 不添加无功能按钮。
   选点使用 `pointerup` 的浮点坐标（`click` 坐标会被整数化，产生可见偏差）；
   用 `getBoundingClientRect()` 处理 CSS 缩放与留白，不乘 DPR；请求序号防止旧
   响应覆盖新状态；旧图保留到新图到达；失败可重试。
6. **打包**：构建产物 `src/seiscanvas/web/dist/` 明确作为包内容提交；`.gitignore`
   只忽略根 `/dist/`。这样 wheel 安装后不需要 Node.js。`uv build`/uv venv
   干净环境验收为 opt-in 测试；不发布到 PyPI 或远端。
7. **Provider**：Stage 0 只完成文档/许可/最小下载核验，不实现下载或缓存；所有
   配置的 `source="auto"` 图层在 API 中如实报告 `unavailable`。候选、pin 与
   失败契约见 GEO-PROVIDERS.md。

## 4. 环境

| 项目 | 实测环境 |
|---|---|
| 硬件/OS | Apple Silicon（arm64），macOS 27.2.1（Darwin） |
| Python | 3.12.11（uv 管理的 `.venv`） |
| uv | 0.12.23 |
| 前端构建工具 | Node.js 24.24.0，npm 11.21.3（仅开发/构建需要） |
| 浏览器/E2E | 系统 Google Chrome 160.0.8195.45，Playwright 1.66.0（`channel: chrome`） |
| 主要锁定版本 | FastAPI 0.168.1，Uvicorn 0.58.0，Pydantic 2.14.4，Typer 0.29.4，Matplotlib 3.11.2，NumPy 2.5.5，pyproj 3.8.0，pytest 9.2.0，httpx2 2.18.1，Ruff 0.17.7；React 19.3.1，Vite 8.4.4，TypeScript 7.0.2，Zustand 5.1.0，Vitest 5.1.2 |

本机 DSH 沙箱不允许写 `~/.cache`，所以相关命令把 uv/npm/Matplotlib 缓存放在
仓库内的 `.cache/`（已被 `.gitignore` 忽略）。正常开发环境可省略这些环境变量。
构建 wheel 时 uv 曾提示 `.cache/uv` 位于源树内；已核对最终 wheel 只有 27 个包
文件，不含 `.cache`、测试或前端源码。

## 5. 测试命令及真实结果

以下命令均实际执行成功（除非明确标注失败）。`UV_CACHE_DIR`/`MPLCONFIGDIR`
仅为本机沙箱的缓存路径，不是项目要求。

### 5.1 Python 默认测试集

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
```

实际结果（2026-12-17 21:44 左右）：

```text
64 passed, 1 skipped in 72.63s (0:01:12)
```

唯一 skip 是 opt-in 的 wheel 打包验收；它随后单独运行并通过（§5.4）。测试覆盖：
默认配置与严格校验、非法配置、独立 WGS84 Mercator 公式对照、边界/中心/往返
误差、默认预览像素尺寸/非空白/字体替代、API 结构与错误、被阻断 socket 的无网
启动/渲染、CLI init 不覆盖、validate 错误、真实 `web` 子进程启动与 SIGINT
退出 0、端口占用、静态资源引用、加载工程文件后的区域/预览。

### 5.2 前端类型检查、单元测试和构建

```bash
cd frontend
npm run typecheck        # tsc --noEmit -> exit 0
npm test                 # vitest run
npm run build            # tsc --noEmit && vite build
```

实际结果：

```text
Test Files  2 passed (2)
Tests       12 passed (12)        # duration 129ms
vite v8.4.4 … ✓ 24 modules transformed
../src/seiscanvas/web/dist/index.html                  0.74 kB │ gzip: 0.47 kB
../src/seiscanvas/web/dist/assets/index-CBS4dDx9.css   8.25 kB │ gzip: 2.61 kB
../src/seiscanvas/web/dist/assets/index-uwsIHnow.js  231.55 kB │ gzip: 73.22 kB
✓ built in 117ms
```

Vitest 验证包含留白/居中 fit、宽高纵横比、分数 CSS 尺寸下的像素往返、轴边界
包含性、经纬度格式化。

### 5.3 真实浏览器 E2E

```bash
cd frontend
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

Playwright 通过已安装的 CLI 启动 `web --no-browser --port 8791`，在
`1280×800 @ DPR 1` 和 `1440×900 @ DPR 2` 两个项目各运行 4 个测试：

```text
8 passed (17.3s)
```

覆盖并断言：

- 空工程 `Untitled`、区域 `[107,117,30,40]`、`revision=1`、资源 `available=false`
  且两个图层 `unavailable`；页面没有文档级滚动条，预览图片在视口内；没有非
  loopback 的主机请求；截图保存到 `docs/validation/v0.1.0/assets/`。
- 对地理中点 `(112,35)`、近西南/东北边界点的 `lonlat → API pixel → 真实指针
  点击 → API query → UI 读数` 往返；对轴框中心像素用**独立椭球 Mercator 逆公式**
  核对约 `35.154766°N`，并确认它不是 35°N；点击白色边距得到
  `in_map=false`、空读数、无 marker。
- 资源仍不可用时点击“重新检测资源”得到新 `render_id` 的新预览，不崩溃且状态
  仍准确。
- 让第一次 `/api/project` 请求网络失败，出现带“重试”的错误面板；重试后地图
  正常加载（可恢复错误）。

实际截图：默认图与选点图已在上表 §2 链接。选点截图的状态栏显示
`112.0000°E, 35.0000°N`。

### 5.4 Wheel 干净环境验收（opt-in）

```bash
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -v
```

实际结果：

```text
tests/packaging/test_wheel_acceptance.py::test_wheel_installs_and_runs_outside_the_repository_without_nodejs PASSED
1 passed in 17.73s
```

该测试实际执行以下链路：

1. 用 `uv build --wheel` 构建 `seiscanvas-0.1.0-py3-none-any.whl`，并用 `zipfile`
   检查 wheel 含 `seiscanvas/web/dist/index.html`、favicon、JS、CSS、
   `seiscanvas/project/defaults.toml`、`cli.py`、METADATA 版本 0.1.0 与
   `Requires-Python: >=3.12`；
2. 在 pytest 的仓库外临时目录新建全新 uv venv，安装该 wheel；验证安装包来自
   venv site-packages 而不是仓库源码；
3. 用 `PATH=<空目录>`、新 `HOME`/`MPLCONFIGDIR` 的最小环境运行安装的
   `seiscanvas` 控制台脚本；断言 PATH 中找不到 `node`；
4. 从仓库外运行 `seiscanvas --version`、`--help`、`validate`、`web --no-browser`；
   实际请求 `/`、引用到的所有 JS/CSS/favicon、`/api/render/preview`、PNG 和
   `/api/query`；确认无默认配置时未写 `seiscanvas.toml`；SIGINT 返回码为 0；
5. 在仓库外 `init` 创建默认配置、`validate` 成功、再次 `init` 非零且字节不变。

最终源码的独立 wheel 构建证据：`seiscanvas-0.1.0-py3-none-any.whl`，104,839 B，
27 个条目，SHA-256 `5aae49f4fe3ef02dd0ed626740d9cc23f321e9c74b2c1ed86bd9325355c1df79`；
包内包含 4 个静态前端文件（index、favicon、CSS、JS）和默认配置，不含 `.cache`、
`tests/`、`frontend/` 或 `docs/`。前端源码不进入 wheel，只有已构建静态资源。

### 5.5 地理 provider 核验

```bash
python3 scripts/verify_geo_providers.py
```

会话内首次完整运行（2026-12-17 13:29:17Z–13:31:03Z，退出码 0）：

```text
utc_start=2026-12-17T13:29:17Z
utc_end=2026-12-17T13:31:03Z
RESULT=PASS

Natural Earth: three versionId GETs all HTTP 200; SHA-256 and exact 7 ZIP members pass.
ETOPO 60s: HEAD 200, Content-Length 465969062; Range 206, 512 B,
  sha256 8d5f421bd1c1d186239d6bdbd3a8b2c312599b02837fb6d9787183ba65f40ab2.
ETOPO 15s ERDDAP subset: HTTP 200, 65544 B, CDF classic, dims [121, 121];
  per-response sha256 6f2a776f105aa4fa985211a6c653672f01d49412694c852dcbf9f330d3cf9e57.
GEBCO 2026: HEAD 200, Content-Length 7466018396; Range 206, 64 B, HDF5;
  first64 sha256 8540e9ff99aa0a513294421884dd915b53a9707f599cfba865de22a8f3810a44.
```

同日 13:38:09Z–13:39:29Z 复跑得到 `RESULT=FAIL (1 checks)`；13:39:33Z–13:41:13Z
再跑得到 `RESULT=FAIL (2 checks)`。失败都集中在 ETOPO 60″ 的 `HEAD`/Range 请求：
`<urlopen error EOF occurred in violation of protocol>`；Natural Earth 三个
版本化对象、ETOPO 15″ ERDDAP 子集（仍为 HTTP 200、65,544 B、121×121）和 GEBCO
`HEAD`/Range 仍成功。之后约 13:42Z 直接用 `curl -sSIL` 访问 ETOPO 60″ 也在
TLS 握手处失败（`LibreSSL SSL_connect: SSL_ERROR_SYSCALL`）。这是实际发生的
瞬态/端点问题，**没有被隐藏**；首次成功同样真实。它说明后续 Stage 2 必须有
失败/重试/离线已有缓存处理，不能把一次成功下载当作永久可用。

下载证据（首次运行，仓库外临时目录，已清理；详见 provider 文档）：

- Natural Earth coastline ZIP 完整取回并通过 CRC/成员检查：110m 85,352 B、
  50m 455,936 B、10m 3,069,451 B；SHA-256 分别为
  `664449b3…`（完整值见文档）、`640f8055…`、`bfa04cbd…`；三个 `versionId` GET
  复现相同哈希。官方页面下载链接当时有 404/500，且 50m/10m 的页面版本与 ZIP
  内 `VERSION.txt` 冲突，所以以完整内容 SHA 为 pin。
- ETOPO 2022 的 ISO 元数据为 CC0-1.0、请求引用、不得用于导航；60″ 全球
  GeoTIFF 只 `HEAD` + 512 B Range（465,969,062 B），**全文件 SHA 未计算**；
  NCEI 主站 THREDDS/Grid Extract 当时返回 503；NOAA PIFSC ERDDAP 的 15″
  `ETOPO_2022_v1_15s` 区域 NetCDF 子集实际成功下载（121×121；经度 0–360；
  每次响应带访问时间，SHA 不稳定，不能作静态 pin）。
- GEBCO_2026 候选仅 `HEAD`/64 B Range 核验（NetCDF4/HDF5，7,466,018,396 B），
  未完整下载、未做区域子集端到端验证，不选作默认/自动 fallback。
- 完整来源 URL、官方文档/许可、观察时间、哈希、版本冲突、失败契约和 Stage 2
  TODO 在 [`GEO-PROVIDERS.md`](../../../design/GEO-PROVIDERS.md) 与
  `scripts/verify_geo_providers.py` 中。

### 5.6 CLI 验收实际观察

```text
$ uv run seiscanvas --version
seiscanvas 0.1.0

$ uv run seiscanvas init
已创建默认工程：…/seiscanvas.toml
下一步：seiscanvas validate && seiscanvas web --no-browser

$ uv run seiscanvas validate
配置有效：…（schema v1，project='Untitled'，projection=mercator，region=[107.0, 117.0, 30.0, 40.0]）
```

自动化集成测试还验证：第二次 `init` 退出 1 且提示“未覆盖”，内容字节不变；
显式嵌套路径可创建；`validate` 对缺失/非法 TOML/schema 版本 2/`models` 配置
（Stage 0 未实现）均非零；显式不存在的 `web` 工程先报错不启动；默认目录没有
`seiscanvas.toml` 时启动未保存空工程且不写盘；同目录有默认/显式配置时写入
`source.kind="file"`；端口被占用时退出非零并提示 `--port`；真实子进程收到
SIGINT 后退出码 0；浏览器自动打开辅助函数在已就绪时打开 URL、在启动中止后
不打开 URL。上述均在 §5.1 的 64 个通过测试内。

## 6. 坐标与科学真值对照（定量）

测量来自最终默认预览：`render_preview(default_project_config())`，图像
`1063×1241 px`、150 DPI、PNG 26,012 B；`axes_bbox_px = {left:128.0, top:44.65147337731082,
right:1018.0, bottom:1128.9999999999998}`。

独立真值不调用 pyproj：

- 正算：WGS84 椭球 `a=6378137 m, f=1/298.257223563`，`x=aλ`，
  `y=a ln(tan(π/4+φ/2) ((1-e sinφ)/(1+e sinφ))^(e/2))`；
- 反算：对 `φ=π/2−2 atan(t·((1−e sinφ)/(1+e sinφ))^(e/2))`（`t=exp(−y/a)`）做不动点迭代。

| 检查 | 实测结果 | 误差/结论 |
|---|---|---|
| 默认区域投影范围（m） | x `11911185.514880272`…`13024380.422813008`；y `3482189.0854086173`…`4838471.398061137` | 对独立公式的最大绝对误差 `1.397e-9 m`（pytest 断言阈值 1e-6 m） |
| 轴框像素比例 vs 投影范围比例 | `(1018−128)/(1129−44.651…) = 0.8207693173817401` | 相对误差 `2.22e-16`；地图未被拉伸 |
| 四角像素 → 经纬度 | 左上 `(107,40)`、右上 `(117,40)`、左下 `(107,30)`、右下 `(117,30)` | 误差 ≤ `1e-9°`（实际浮点差 ~几 e-15）；北在上、东在右 |
| 地理中点 `(112,35)` → 像素 | `(573.0, 603.5812541735299)` | x 是轴框水平中点，y 在位图中心 `586.8257` 下方，符合 Mercator |
| 轴框中心像素 → 经纬度 | `(112.0, 35.15476639379122)` | 与独立逆公式差 `7.1e-15°`；**没有**强行改成 35°N |
| 21×21 网格往返 | `pixel→lonlat→pixel` 最大 `1.82e-12 px`；`lonlat→pixel→lonlat` 最大 `1.42e-14°` | 单元测试断言阈值分别为 `1e-8 px`/`1e-9°` |
| 浏览器选点 | E2E 在 DPR 1/2 各视口通过；选点截图读数为 `112.0000°E, 35.0000°N` | 指针事件用浮点 CSS 像素；边界/近边界用 `1e-4°` 断言，中心用 `1e-5°`（浏览器指针精度） |
| 跨 180° 经线分支 | 配置 `[169,181,-44,-33]` 渲染成功；`x_min>0`，四角回到 `(169,-44)`/`(181,-33)` | 未折回 −179；刻度 169–181 单调；支持该分支，非 Stage 1 数据插值验收 |

预览 PNG 的 IHDR 宽高与元数据、画布尺寸一致；非空白检查（暗像素 >1000）
只是补充，不是科学正确性的替代。科学正确性由独立公式、精确边界/中心和往返
测试给出。

## 7. Stage 0 验收逐项对照

| 规范 §12 Stage 0 验收项 | 结果 | 证据 |
|---|---|---|
| 仓库外干净环境安装 wheel | 通过 | §5.4；opt-in packaging 测试在 `/private/var/...`（仓库外）新建 uv venv |
| 无 Node.js 运行 | 通过 | §5.4：子进程 PATH 为空目录，`shutil.which("node", path=...) is None`，安装的 CLI/静态 UI/预览/查询成功 |
| CLI help/version/init/web/validate | 通过 | §5.1、§5.6；CliRunner 与真实 subprocess |
| 前端静态资源正常 | 通过 | `/` 引用的 JS/CSS/favicon 全部 200；wheel/zip 内存在并实际由 FastAPI 提供；E2E 页面渲染 |
| 默认区域准确 | 通过 | 默认配置、`/api/project`、预览元数据与轴角坐标对照 `[107,117,30,40]` |
| 像素与经纬度边界/中心对照 | 通过 | §6 独立公式；四角、地理中点、位图中心、21×21 往返；浏览器选点 |
| 端口冲突/退出 | 通过 | §5.1/§5.6：占用端口非零+清晰提示；真实 SIGINT 退出 0；`--no-browser` |
| 未找到资源可恢复 | 通过 | 无数据默认图可用；资源准确显示 `unavailable`；“重新检测资源”产生新预览；首次项目请求失败后可点重试恢复（§5.3） |
| 无数据/无网也能启动 | 通过（应用级） | §5.1 阻断 `socket` 的 `connect` 后创建 app/健康/项目/预览/取图均成功；E2E 无外部主机请求。**未做 OS 级物理断网测试**（见 §10） |
| 默认空工程/单张 Matplotlib 预览 | 通过 | §2、§5.3、§6；无数据时仅坐标框与经纬网，状态明确 |
| 地理 provider 文档/许可与最小下载验证 | 通过（时点核验） | §5.5；首次脚本 `RESULT=PASS`；后续 ETOPO 60″ TLS EOF 失败已如实记录，不影响“已验证过”的事实，提示 Stage 2 要处理失败 |
| wheel 不得缺前端 | 通过 | §5.4；并验证过修复前确实漏过前端（见 §8） |
| FastAPI + React/Vite 构建 | 通过 | 路由/openapi 测试、TypeScript/Vite build、E2E |

**Stage 0 自测结论：本机环境通过；等待用户确认。** 不代表整个 v0.1.0
P0/Definition of Done 通过；Stage 1–4 未实施。

## 8. 验证中发现并修复的问题

1. **wheel 曾漏掉前端构建产物（已修复，关键）**：`.gitignore` 的 `dist/` 模式会
   匹配所有层级的 `dist/`，使 `src/seiscanvas/web/dist/` 被 hatchling 排除，首次
   wheel 验收立即失败（zip 内无 `seiscanvas/web/dist/index.html`）。改为只忽略
   根目录 `/dist/`、`/build/` 后，wheel 验收通过，wheel 内有 4 个前端文件。这个
   问题正是规范警告“不得在后续才发现 wheel 缺前端”的实例。
2. **浏览器 click 坐标整数化导致选点偏差（已修复）**：最初用 `onClick` 的
   `clientX/clientY`，在 1280×800 下使地理中点点击结果偏离约 `0.0214°`（约 1.9
   个原图像素）；原因是 Chrome MouseEvent 的坐标被舍入到整数 CSS 像素。
   改用 `pointerup` 的浮点 `clientX/clientY`（同时过滤非主指针/非左键）后，
   E2E 四角/中心往返达到预期精度，截图读数精确到 `112.0000°E, 35.0000°N`。
   没有采用浏览器 DPR 乘法；继续用 `getBoundingClientRect()` 的 CSS 尺寸。
3. **provider 验证脚本兼容性（已修复）**：一次 Ruff 自动修复把 `datetime.timezone.utc`
   改成 Python 3.11+ 的 `datetime.UTC`，导致文档要求的系统 Python 3.9 运行脚本
   报错；回退并加局部 `noqa`，重新用系统 `python3` 执行脚本。脚本后续的 ETOPO
   失败是上游/TLS 瞬态，不是该兼容性问题。
4. **ETOPO 60″ 端点复跑 TLS EOF（未修复，记录为 provider 风险）**：见 §5.5；
   没有用重试或改网址来掩盖它，Stage 2 必须在实现中落实失败/离线回退。
5. 测试/依赖清理：TestClient 使用弃用的 `httpx` 警告改为 dev 依赖 `httpx2`；
   Pillow `getdata()` 弃用改为灰度直方图计数。没有改变运行行为。

## 9. 性能记录

本机最终默认预览，预热后 30 次串行 `render_preview` 计时（仅渲染函数，不含 HTTP）：

| 指标 | 值 |
|---|---:|
| min | 0.0471 s |
| median | 0.0490 s |
| p95（30 个样本的最接近上界） | 0.0643 s |
| max | 0.0841 s |
| mean | 0.0513 s |
| PNG 字节 | 26,012 B（确定性：同配置重复渲染字节一致） |

这些是该 macOS/Apple Silicon 环境的观测值，不是规范 §11 的 Stage 4 性能目标
（目标需要指定硬件/负载、热缓存等并记录 median/p95）；Stage 0 不据此声称达标。
完整 Python 测试 72.63 s，其中含多次真实 Uvicorn 子进程启动/SIGINT；E2E 17.3 s；
wheel opt-in 17.73 s。未测量内存峰值。

## 10. 遗留问题、未取得输入与未验证平台

**Stage 0 范围外/尚未实施**

- Stage 1–4 全部：模型/多文件/NetCDF/表格读取、坐标与单位转换、切片/掩膜/
  参考速度/插值、真实地图与剖面、地形/海岸线图层、其他投影、CPT/色标应用、
  导出、完整 Web 工作台、工程保存/恢复、主题、真实数据验收、跨平台安装、
  性能基准与发布材料。当前配置 schema 会有意拒绝除默认空工程外的模型/剖面/
  非默认图层/投影。
- `validate` 的数据路径/数据模式/必要单位检查从 Stage 1/后续开始；Stage 0
  只验证当前支持的配置。
- 没有实现安全所需的 Origin/Host/会话校验、文件授权/上传边界等；Stage 0
  无写 API、默认仅 loopback。安全强化在带写操作的阶段实施。
- 地图选点的键盘替代/可访问性交互尚未实现（Stage 3 工作台验收的范围）。
- 没有 PyPI 上传、远端发布或 git push；未对 PyPI 名称可注册性作出确认。

**未取得的输入/平台**

- 没有用户真实地震学模型数据（TPWT/FFT/MCMC 或真实地形/海岸线项目文件）；
  Stage 4 的真实数据验收全部为 pending。没有用合成模型或随机速度冒充真实结果。
- 只在本机 macOS 27.2.1 arm64 + 系统 Google Chrome 160 上实际验证。Windows、
  Linux、macOS 其他版本、Playwright 托管 Chromium、Firefox/Safari 未在
  Stage 0 运行；§12 的风格跨平台 wheel 安装验证留待 Stage 4。
- 未做操作系统级物理断网实验。替代证据：应用级 socket 阻断测试（§5.1）和
  浏览器请求监听/无外部资源断言（§5.3）；后端代码没有网络依赖。这是证据边界。
- 没有完整精校的 CPT 白名单/原始 CPT 资源（规范明确这些在后续阶段补齐）。
- GEBCO 未完整下载/未做区域子集端到端；ETOPO 60″ 完整文件 SHA 未计算；
  ETOPO 主服务在复跑时 TLS EOF、NCEI 主站部分接口 503、ERDDAP 响应哈希
  随时间戳变化——详见 provider 文档 §2–§4。
- Natural Earth 官方下载页面当时不可靠（404/500），页面版本与 ZIP 版本冲突；
  当前 pin 依赖 AWS S3 对象 versionId + 完整 SHA，非上游长期不可变承诺。

**仍未解决/待后续设计确认**

- Stage 2 的 provider 选择、ETOPO 全文件 SHA 补齐、缓存/裁切实现与错误注入测试
  尚未开始；本文不替用户批准任何大文件下载。
- 未在长时/高并发下压力测试 render store/队列；当前仅验证 8 条有界淘汰。

## 11. 下一阶段前置条件

1. **用户确认 Stage 0 验收报告与 ADR**；未确认前不进入 Stage 1。
2. Stage 1 开始时先扩展 schema（`models`/`files`/非默认 `view` 等），再实现规范
   §12 Stage 1 的统一 SeismicModel、表格/NetCDF、坐标/单位、切片/掩膜、参考
   速度和二维/三维采样，并重跑本报告中的全部 Stage 0 回归测试。
3. Stage 1 需要独立解析/合成数据基准与可得真实数据核对；没有用户真实数据时
   只能完成合成与代表性测试，真实数据验收留 Stage 4 并标记 pending。
4. Stage 2 使用 [GEO-PROVIDERS.md](../../../design/GEO-PROVIDERS.md) 冻结的 provider
   契约，先实现显式同意、验证/校验和、原子缓存发布、离线缓存与失败恢复；
   不得将 ETOPO 60″ 未完成的全文件 SHA 冒充已完成 pin。

## 12. 复现步骤

```bash
# 1. Python 环境与依赖（.python-version = 3.12）
uv sync

# 2. 构建前端；如果使用已提交的 dist 可跳过（运行时不需要 Node.js）
cd frontend
npm ci
npm run typecheck
npm test
npm run build
npm run e2e                 # 默认要求本机 Google Chrome；可用 SEISCANVAS_E2E_CHANNEL 覆盖
cd ..

# 3. Python 默认回归
uv run pytest -q

# 4. wheel 干净环境验收（opt-in；需要 uv；构建+安装+启动）
SEISCANVAS_RUN_PACKAGING=1 uv run pytest tests/packaging -v

# 5. 地理 provider 时点在线 smoke（可选，需网络；只写临时目录）
python3 scripts/verify_geo_providers.py

# 6. 基线完整性
shasum -a 256 docs/design/SeisCanvas-v0.1.0-Design.md
# 期望 90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b
```

本机因 DSH 沙箱在命令前加了 `UV_CACHE_DIR="$PWD/.cache/uv"` 和
`MPLCONFIGDIR="$PWD/.cache/mpl"`；正常环境不需要。`npm run e2e` 的 webServer
命令使用 `frontend/../.venv/bin/seiscanvas`（因此先 `uv sync`），端口默认 8791。
E2E 会重写 `docs/validation/v0.1.0/assets/` 下两张截图；这是可复现的测试证据。

## 13. 验收结论

**Stage 0 自测验收通过（本机 macOS arm64 环境，证据见上），等待用户确认。**
从 wheel 在仓库外用无 Node.js 环境启动、CLI 行为、前端静态资源、默认区域与
坐标往返、端口冲突/退出、缺少资源的准确状态和可恢复路径均有实际测试/截图/
可复现命令支撑。ETOPO 复跑时的 TLS EOF 与未完成的 provider 实现没有被隐藏，
已写入遗留问题；未宣称 v0.1.0 整体完成，也未进入 Stage 1。
