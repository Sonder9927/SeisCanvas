# SeisCanvas v0.1.0 — Geographic Resources (Stages A–D)
> 2026-12-20 later: the default line palette, widths, dash styles, lake shoreline and optional fault halo are superseded by [GEOGRAPHIC-STYLING](GEOGRAPHIC-STYLING.md); original GEO evidence remains the real download/cache record.


- 日期：2026-12-18（Asia/Shanghai）；实现与证据工作树基于 `486ff36`，随后本地提交（未 push/tag/release）。
- 范围：内置 Natural Earth 1:50m、按需 1:10m、NOAA ETOPO 2022 60″ 区域下载与共享缓存、
  Inspector 地理图层、最小配置/旧配置兼容、文档/打包/回归。版本保持 **0.1.0**。
- 环境：macOS 27.2.1 arm64；Python 3.12.11（uv）；Matplotlib 3.11.2；Cartopy 0.26.0；
  NumPy 2.5.5；xarray 2026.12.0；Shapely 2.2.0；Pydantic 2.14.4；FastAPI 0.168.1；Node v24.24.0；
  Chrome Playwright。
- 提醒：数值都是本机实际执行结果；没有创建独立小阶段文档，本文件是唯一 GEO 报告。
  历史 `MINIMAL-CONFIGURATION`、`FINAL-VALIDATION` 等保留其原有范围，不被改写。
- **2026-12-19 Final Polish note:** §2 的自动地形触发已扩展为 startup / reload-or-open /
  region-change demand。后续统一记录见 [FINAL-POLISH](FINAL-POLISH.md)；本报告保留下方
  2026-12-18 的原始过程记录。

## 0. 交付摘要

| 项目 | 实际结果 |
|---|---|
| 内置资源 | 6 个 Natural Earth 1:50m ZIP（coastline, land, ocean, lakes, admin-0 lines, admin-1 lines），均为原始下载、SHA-256 校验；2.1 MB 源包数据 |
| 默认新工程 | ocean + land + lake + coastline 可见；boundary_country + boundary_admin1 + topography 隐藏；所有矢量 `source=auto` 优先内置 50m |
| 1:10m | 5 个新的 land/ocean/lake/boundary provider + 现有 coastline 10m；仅显式下载；1:10m land 真下载/读取成功（6,837 polygon）|
| 地形 | 默认 `etopo_2022_surface_60s`（NOAA PIFSC ERDDAP，实际可用的区域子集）；`15s` 仍可显式选；60°×60° 分块 |
| 渲染真实下载 | 60s 1×1° 子集成功：61×61，38,936 B，50s 内（5.0 s 本次）；两 tile 成功：61×3661，1,824,536 B |
| 缓存 | `SEISCANVAS_CACHE_DIR` 覆盖；跨 `ProjectState` + 改色标在 socket block 下 `available/validated_cache`，不重下载 |
| 失败降级 | 无缓存/失败地形仍 `basemap_and_coastline`，warnings 不为阻塞错误；管理器 error/retryable/重试测试通过 |
| 导出 | 默认内置地图 PNG 导出字节 == 预览；PDF/SVG 有效；既有模型/剖面导出回归通过 |
| 全量 Python | **309 passed, 2 skipped**（最终复跑，72.41s；opt-in packaging 单独运行） |
| 前端 | typecheck 0；Vitest **12 passed**；`npm run build` 成功；Chrome E2E **40 passed**（4.6m，含 2 个新增）|
| 独立打包 | `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q` → **2 passed in 51.72s**；含全新 venv、无 Node、socket-blocked 离线读图 |
| 文档 | `check_docs_links.py` 全部相对链接通过；AI guide **6 pass, 8 fail; parity OK**；schema snapshot `--check` exit 0 |

## 1. Stage A — 内置 Natural Earth 1:50m 与离线基础地图

### A.1 实际来源/版本/许可

六个 archive 从 Natural Earth 官方匿名 S3 对象下载（2026-12-18，当前工作树日期），保存为
`src/seiscanvas/geo/data/ne_50m/*.zip`；内容未改动。SS3 canonical 路径为
`https://naturalearth.s3.amazonaws.com/50m_physical/...`（coastline/land/ocean/lakes）或
`.../50m_cultural/...`（admin boundaries）。官方：<https://www.naturalearthdata.com/>，
Terms of Use：<https://www.naturalearthdata.com/about/terms-of-use/>（public domain；
suggested attribution：`Made with Natural Earth.`）。

Natural Earth **没有统一 release 版本**。以下版本来自每个 ZIP 的 `VERSION.txt`，只作来源
展示；完整 archive 的 SHA-256 才是固定身份。完整 URL、字节数、sha、version 另有机器可读的
`src/seiscanvas/geo/data/builtin_manifest.json`（并随 wheel/sdist）。

| asset kind | archive | ZIP 内版本 | bytes | SHA-256 |
|---|---|---:|---:|---|
| coastline | ne_50m_coastline.zip | 4.1.0 | 455,936 | `640f805509b822f57f4840a2e18d9ff2412cf1cf6976124701c2789436166fde` |
| land | ne_50m_land.zip | 4.1.0 | 457,183 | `0b8e670cf80dce9cbebe2a193bc44ba5602758c22e1fa603980553646d7ff162` |
| ocean | ne_50m_ocean.zip | 4.1.0 | 461,745 | `abf268ba229f5eaab5012d7bfba340b424a4d25ed1efa085815c4a17ee0fd77d` |
| lake | ne_50m_lakes.zip | 5.0.0 | 252,615 | `f28d42c286d96b57a17aac2cbeb432f8c65532c20063495711fbc64e24666df3` |
| boundary_country | ne_50m_admin_0_boundary_lines_land.zip | 5.1.0 | 309,389 | `02f369ae10578c4ce33fc4a08f8cdd69ea11eb39b44d7923e88eb7199aaff8ea` |
| boundary_admin1 | ne_50m_admin_1_states_provinces_lines.zip | 5.1.0 | 261,730 | `464e762020d198257a07f5f62eb7cbfc287fccbc0a6db788d8068b49844d951e` |

### A.2 实际执行的 Stage A 验证

```bash
# 下载并记录原始 ZIP；随后验证全部 SHA、字节、ZIP CRC、VERSION.txt 和 shapefile 成员
UV_CACHE_DIR="$PWD/.cache/uv" uv run python - <<'PY'
# builtin_assets()/verify_builtin_assets() + read_area_features(...)
PY
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run pytest -q tests/unit/test_geo_builtin.py tests/unit/test_geo_providers.py
# -> 全部通过（最终套件含 6 个 builtin 测试、8 个 provider 测试）
```

观察结果：`verify_builtin_assets() == []`；6 个 archive 的字节/SHA 与 manifest 一致；
read_area_features 分别读取到 land 1421、ocean 2、lakes 412 个有效 polygon（coastline 为
line reader）；默认 `resolve_geographic_resources` 中 6 个矢量层均为
`available, category=builtin, reason=bundled_50m, resolution=50m`，topography 为
`unavailable/no_local_resource`，默认 provider 为 60s。应用对新工程默认层渲染：
`metadata.basemap.status == "basemap_and_coastline"`；PNG 为 1063×1268。

**失败并已修复（A）：** 首版用代码全量重写 `defaults.toml` 改变了多行排版，旧测试用精确
字符串替换改地区，导致 fixtures 没改到地区并连带出现“valid_values=0”等假失败；恢复了原
文本格式，仅替换最后一组默认 `[[layers]]`。`shapely_to_path()` 返回单个 `Path` 而旧
`geos_to_path` 返回列表，初次整合导致 `TypeError: 'Path' object is not iterable`；已按返回
类型处理（这是实现过程中捕捉到的真实失败，修复后全量回归通过）。

新默认 map 的 offline 验证（`tests/integration/test_api.py::test_project_state_and_preview_do_not_need_network_access`）把
`socket.socket.connect` 与 `socket.create_connection` 都替换为抛 `OSError`，仍返回
`resources.geographic.available=True`、basemap `basemap_and_coastline`、coastline available；
wheel 的 clean-venv 测试另有同等 socket-blocked 证据（§4）。

**Stage A gate：通过。** 未网络读取的默认工程/clean wheel 都能显示 Natural Earth 地形图
（默认区域中国中部可见 land/lake，海岸线层可用；海岸线实际存在的沿海区域会在后续沿海
渲染 smoke 中可见）。

## 2. Stage B — ETOPO 2022 下载、缓存与资源管理

### B.1 已核验的实际数据路径

先检查 NOAA PIFSC CoastWatch ERDDAP search（`searchFor=ETOPO`）并读取 `.dds` 后确认，
实际可用数据集为 `ETOPO_2022_v1_15s`、`ETOPO_2022_v1_30s`、`ETOPO_2022_v1_60s`（不是假设）。
选定 60s 为默认，URL 使用该 ERDDAP `griddap/ETOPO_2022_v1_60s.nc` 的区域 `z[...]` 子集；
不拿 NCEI 完整全球文件，也不使用 GMT。60s `max_span_degrees=60`，15s 保留原 180°/0–360°
转换/精确 URL 回归。1:10m Natural Earth 则走同一 `naturalearth.s3.amazonaws.com` allowlist。

实际执行的 Stage B 网络 smoke（只用 `/tmp` 缓存，不写入仓库）：

```bash
SEISCANVAS_CACHE_DIR=/tmp/mc-geo-cache UV_CACHE_DIR="$PWD/.cache/uv" uv run python - <<'PY'
from seiscanvas.geo.providers import download_provider
from seiscanvas.geo.readers import read_terrain
b=(110.0,111.0,30.0,31.0)
e=download_provider('etopo_2022_surface_60s',bounds=b,timeout=60)
g=read_terrain(e.path)
print(e.path.stat().st_size, g.values.shape, g.values.min(), g.values.max())
PY
# -> 38,936 bytes; (61,61); ~108.27…2077.92 m; 5.0 s; manifest resolution=60s,
#    actual_bounds=[110.00833,111.00833,30.00833,31.00833], license_id=CC0-1.0
```

真实 multi-tile 验证（同 cache）：

```bash
# bounds=(58,119,30,31): 60° rule gives 2 longitude tiles
# 成功：51.6 s，1,824,536 bytes，requests=2，grid=(61,3661)，longitude unique & monotonic,
# actual_bounds≈[58.00833,119.00833,30.00833,31.00833]
```

该 multi-tile 首次执行**真的失败**：两块拼接后出现重复 `longitude=118.008333`，
`read_terrain` 报 `terrain coordinates must be unique and monotonic`。原因是 ERDDAP 的
60s 网格中心在半格处，边界两块各返回共享中心；将下一块起点加一个 1/60° (+1e-6) 网格步长
guard 后，重新下载/拼接成功且 3661 个经度唯一。15s 既有精确 URL 单测仍通过。这个真实
失败及修复记录在实现/测试里（`test_etopo60_is_the_default_regional_download_and_cached_region_is_reused`
检查默认、URL 与复用；`test_default_etopo_is_60_arc_seconds_and_60s_large_region_is_tiled` 检查 guard）。

### B.2 缓存、任务、失败/重试

- 缓存根：`cache_root()`（`SEISCANVAS_CACHE_DIR` 或 platformdirs `seiscanvas`）下
  `geo/<provider>/<dataset_version>/bbox_<w>_<e>_<s>_<n>`；原子写 data + manifest；
  `valid_cache_entry` 验证 `validated=true`、文件名安全、数据 SHA 与字节。manifest 包含
  provider id/kind、dataset_version、resolution、format、source/final URL、retrieved_at、
  HTTP metadata、license、attribution、actual_bounds、CRS/units/vertical_datum、requests。
  缓存 region 只由 provider + version + 请求 bbox 决定，不由色标/深度/周期/线宽决定。
- 新 `GeoDownloadManager` 在 daemon 线程里调用同一个 `download_provider`；`download_provider`
  以 `force=False` 默认先复用有效缓存（不会再发 HTTP），可选 `on_progress(received,total)`。
  `POST /api/geo/downloads` 立即返回 job（不是同步等下载）；`GET /api/geo/downloads` 列出
  进度/错误；`GET .../{id}` 取单个；旧 `/api/geo/download` 保留同步语义。成功后
  `ProjectState.invalidate_geographic_cache()` 清预览缓存并 bump revision。
- 自动获取只发生在 `ProjectState.schedule_auto_terrain_downloads(previous)` 检测到
  hidden→visible 的 `source="auto"` `topography`（或新添 visible 地形层）时；其他 PUT、
  启动、普通 render 不联网。`/api/geo/providers` 的 `downloads_automatic` 现在为 `true`，
  并返回 `bundled` 的清单。**此句为 2026-12-18 状态；2026-12-19 已由
  [FINAL-POLISH](FINAL-POLISH.md) 的 startup/reload/region-demand 规则取代。**

实际/自动化验证：

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q \
  tests/unit/test_geo_providers.py tests/unit/test_geo_downloads.py \
  tests/integration/test_geographic_resources.py
# -> 全部通过（新增/扩展的 job/progress/error/retry、auto-trigger、cache API）
```

- 跨项目复用 smoke：在 `/tmp/mc-geo-cache` 已有 110–111/30–31 的 60s 缓存后，新建
  `ProjectState`，改 `colormap.name="coolwarm"`、topography 染色并设为可见，且把
  `socket.socket.connect`/`create_connection` 都设成抛错：结果仍
  `topography.available / validated_cache`，`basemap=terrain_and_basemap`，无 warnings，
  PNG 209,074 B。说明换样式/跨 `ProjectState` 不重下载。
- 失败降级测试：`test_missing_or_failed_topography_does_not_block_bundled_basemap` 将
  topography 设 visible/source=auto 但缓存为空（无网络调用），仍
  `basemap_and_coastline`，topography `unavailable/no_local_resource`，warnings=[]。
  `test_download_failure_is_retryable_and_retry_gets_a_new_job` + API
  `test_geo_download_jobs_report_progress_and_make_cache_available` 验证 error/retryable、
  progress、done、revision 更新和缓存状态。
- 实际 1:10m land provider smoke：`download_provider('natural_earth_land_10m')` 82.5 s，
  3,269,070 B，land archive 6,837 polygon，`read_area_features` 成功，`cached=True`；
  用缓存的 `resolution=10m` land 渲染约 1.26 s，land `validated_cache`。另外 4 个新的
  1:10m archive 当日仅实际下载并计算 SHA 以冻结 provider（未逐个走 UI/provider 全链）。

**Stage B gate：通过。** 真实下载/读取/缓存复用与失败降级均有自动化；NOAA 区域路径不是
猜测（先查 search 并实际读取 60s 子集）。全球 60s 数据集**没有**下载：按需求拒绝默认
下载完整全球高分辨率数据；只验证按区域/分块路径。

## 3. Stage C — Inspector 地图设置与样式

- `frontend/src/components/Inspector.tsx` 的 Map tab 加 `MapGeographyPanel`：7 个卡片，
  复选框可见性、`数据来源`（auto/builtin/cache/file）、`resolution 50m/10m`、地形
  provider 60s/15s、颜色、线宽（依据图层显示）、boundary admin_level、当前 status、
  获取按钮/1:10m 下载按钮、进度 bytes/total/%（有 total 时）、error + retry、来源/许可
  折叠。默认地图只需这些预填默认，无需点击下载。
- `LayerWizard` 可添加 land/ocean/lake/boundary；selected-layer Inspector 也补齐相同设置。
  `地理资源` 左栏现在显示 category（内置 1:50m / 已验证缓存 / 本地文件）与 attribution，
  并指向 Inspector 的进度区域，不再使用旧硬编码 15s/110m 按钮。
- 原生渲染顺序/样式（见 ADR §4）：区域填充 ocean1/land2/lakes3 在底下；地形 4 + gray
  hillshade 4.1；科学 pcolormesh 仍 zorder10 且**不透明**；boundary18、coastline20 在
  上；用户 zorder 优先。Natural Earth shapefile 由 `read_area_features` 保留 holes；
  `_draw_area_geometries` 支持日期线经度 shift 和投影。50m coastline 默认 0.5 pt，
  boundary 0.45 pt。
- 预览/导出共享 figure builder：新增 `test_bundled_default_map_preview_and_all_exports_use_the_same_figure`
  断言 PNG 导出（150 dpi）字节完全等于 `render_coordinate_map` PNG、metadata 相等、
  PDF(`%PDF-`) 与 SVG 有效。原模型图 PNG/PDF/SVG + section export 回归均通过。
- Chrome E2E 新增 `frontend/e2e/geographic-resources.spec.ts`（两 viewport）：fresh
  project 无网即 basemap_and_coastline；Map tab 7 卡片、默认 4 visible/3 hidden；land
  50m 内置、切 10m 显示不可用与下载按钮、切回恢复；国界可见后 preview metadata
  boundary visible/available；改颜色仍内置、无下载。完整 `npx playwright test` → **40 passed**。
  新截图：`docs/validation/v0.1.0/assets/geographic-resources/map-geography-inspector-{1280x800,1440x900-dpr2}.png`。
  运行完整 E2E 会把旧历史截图字节重写（与原 UI 几何/默认地图不同）；已 `git restore`
  恢复历史证据，只保留新增 geographic-resources 截图。**Stage C gate：通过。**

## 4. Stage D — 最小配置、文档、打包与综合回归

实际最终命令/结果（均在仓库上一次执行）：

```bash
UV_CACHE_DIR="$PWD/.cache/uv" uv run ruff check src tests scripts
# All checks passed!
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
# 309 passed, 2 skipped  (72.41s, final rerun)
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_docs_links.py
# checked 414 relative Markdown links (1 images) in 45 files / all resolve
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_ai_configuration_guides.py
# 6 pass, 8 fail; parity OK (2 guides)
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/export_ai_config_schema.py --check
# exit 0
cd frontend && npm run typecheck && npm test
# tsc --noEmit exit 0; 12 passed (2 files)
cd frontend && npm run build
# built 30 modules; src/seiscanvas/web/dist/index.html + assets
cd frontend && npx playwright test
# 40 passed (4.6m)
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run pytest tests/packaging -q
# 2 passed in 51.72s
UV_CACHE_DIR="$PWD/.cache/uv" uv build
# built seiscanvas-0.1.0.tar.gz (~3.84 MB) and
# seiscanvas-0.1.0-py3-none-any.whl (2,461,190 B)
```

- **最小配置/旧配置兼容**：默认七层有完整 Pydantic 默认；旧显式 `layers` 字段
  (包括 resolution=110m) 可解析。只省略 `[[layers]]` 的新/旧工程用新默认七层；
  显式 `[[layers]]` 仍整体替换默认。显式 `source/file/path/provider/resolution/
  visible/color/linewidth/admin_level` 不被映射默认覆盖，测试见
  `test_explicit_ids_names...` 以及新增 `test_explicit_local_file_and_10m_catalog...`。
  新 topography 默认隐藏避免首启动网络；旧 TOML 中显式 topography visible=true
  不会因初次加载自动下载，用户切换显示才触发（`schedule_auto_terrain_downloads` 的
  previous visible 判定）。`TopographyLayer` 字段保持，`source=file` GeoTIFF/NetCDF
  旧路径不变；科学算法、水平切片/垂直剖面代码未动，相关原回归通过。
- **双语指南**：`docs/ai/CONFIGURATION.md` 与 `.zh-CN.md` 新增 §5.1、更新默认层/
  layer 类型/Quick Start（仍 3 步且 <1200 字符）。`examples` parity 6 pass/8 fail、
  schema snapshot 已重新生成（含新默认七层及新类型字段）。用户指南、README、
  ARCHITECTURE 更新地理下载/默认说明。
- **打包**：wheel 断言含 manifest/README/6 ZIP；clean venv 中 `create_app()` 项目有
  builtin category；在子进程里阻断 socket.connect/create_connection 后直接
  `state.render_map()` 仍 `basemap_and_coastline` 且 coastline available；随后实际安装后的
  `seiscanvas web` 在无 Node 的 PATH 中 serve 新 JS/CSS 与 preview（1063×1268）。
  sdist 断言包含 manifest 与 coastline/land ZIP，大小 <5 MB（实际在最终 `uv build`）。
- **打包过程中实际失败/修复（D）**：初版 offline probe 在 clean runtime 用
  `fastapi.testclient.TestClient`，它需要测试依赖 `httpx2`（不在 runtime wheel），运行
  报 `RuntimeError: ... requires the httpx2 package`；改为直接 `create_app().state.project_state`
  调 `to_project_response()/render_map()`，不再依赖测试包，随后 `2 passed`。E2E 首次
  1440 视口因前一个视口已把 boundary_country 打开而失败（共享 web server 状态），
  修 test helper 每个视口 `POST /api/project/open` 新临时工程；随后 `40 passed`。
  这是测试 harness 修复，不改产品行为。

## 5. 失败项 / 限制 / 尚未验证

1. **未逐一真实验证所有新 1:10m 图层**：实际走 `download_provider` + cache + read 的
   只有 `natural_earth_land_10m`（§2）；其它 4 个新 ZIP 只实际 HTTP 下载并计算 SHA/pin，
   未做各自的真实下载→读取→渲染。其代码与 land 共用天然地球通用校验路径，并有 provider
   catalog/单测；不能把未做的记成通过。
2. **未下载全球 60s 或完整 15s 数据**，也未测试 >60° 以外的更大 multi-tile 读图美观、
   所有 4 投影的省界/国界、极区/日期线的高级边界观感。也没有真实断网 60s 首次获取的
   现场日志（socket-blocked 的 cache reuse 与失败降级测试有；NOAA 真失败/限流未逐一模拟）。
3. **未验证 Windows/Linux** clean install/渲染，亦未验证 30s provider（catalog 存在但不
   作为默认暴露）。
4. **未验证完整全球高分辨率科学图/极大数据内存**；只验证按区域 ≤60°×60° tile。没有 GMT
   或新系统依赖，也没有宣称完整全球数据集可用。
5. **未推送/打 tag/发布**，不是正式 Release；按用户要求 v0.1.0 范围冻结，等待真实模型
   测试与最终验收。历史跨平台/真实数据 pending 状态不被本轮覆盖。
6. 首次多 tile 的真实重复经度失败已修复（§2），不是未解决；保留其记录以免误以为一次
   通过。除此以外其余观测均在最终代码上复跑通过。

## 6. 可复现/验证入口

- 资源：`src/seiscanvas/geo/data/builtin_manifest.json`, `src/seiscanvas/geo/data/README.md`,
  `src/seiscanvas/geo/builtin.py`, `src/seiscanvas/geo/providers.py`,
  `src/seiscanvas/geo/downloads.py`, `src/seiscanvas/geo/readers.py`,
  `src/seiscanvas/geo/resources.py`
- 决策：[ADR-0013](../../../../adr/ADR-0013-geographic-resources.md)；配置：[AI guide English](../../../../ai/CONFIGURATION.md),
  [中文](../../../../ai/CONFIGURATION.zh-CN.md)；用户指南：[user guide](../../../../user-guide/README.md)
- 测试：`tests/unit/test_geo_builtin.py`, `test_geo_providers.py`, `test_geo_downloads.py`,
  `tests/integration/test_geographic_resources.py`, `frontend/e2e/geographic-resources.spec.ts`
- 证据图：[1280x800](../../assets/geographic-resources/map-geography-inspector-1280x800.png),
  [1440x900@2](../../assets/geographic-resources/map-geography-inspector-1440x900-dpr2.png)

## 7. Final 复跑记录

- 最终代码/报告后复跑：`ruff` clean；Python **309 passed, 2 skipped in 72.41s**；
  `check_docs_links.py` **414 relative links (1 image) in 45 files, all resolve**；
  AI guides 6/8 parity OK；schema snapshot `--check` exit 0；前端 typecheck 0、Vitest 12、
  Chrome E2E 40 passed（4.6m，前一节命令）。
- 最终 `uv build` 成功：wheel **2,461,190 bytes**（2.3 MiB），sdist **约 3.84 MB**
  （3.7 MiB，最终值 3,844,606 B 后再改报告文本可略变）；sdist 仍 <5 MB。独立的 clean-venv packaging **2 passed**（51.72s）。
- 工作树从此前 `486ff36` 继续，版本 0.1.0；本报告不是 Release 记录，未 push/tag/上传。
