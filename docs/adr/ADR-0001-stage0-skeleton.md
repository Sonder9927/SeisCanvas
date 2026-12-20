# ADR-0001：Stage 0 骨架与关键链路验证的实现决策

- 状态：Accepted（Stage 0 本机验收通过；用户已确认）
- 日期：2026-12-17
- 范围：仅 Stage 0。不改变规范基线中的需求、科学定义或后续阶段范围。
- 规范基线：[SeisCanvas v0.1.0 Design Specification](../design/SeisCanvas-v0.1.0-Design.md)
- 验证记录：[STAGE-0.md](../validation/v0.1.0/archive/STAGE-0.md)

## 背景

规范基线 §12 规定 Stage 0 的交付为 uv Python 包、CLI、FastAPI、React/Vite
构建、默认空工程、默认区域 `[107, 117, 30, 40]` 的 Matplotlib 预览、前端选点
坐标往返、wheel 干净安装运行，以及地理 provider 的文档/许可/最小下载核验。
本阶段不得交付模型读取、科学切片或完整工作台。

## 决策

### D1 — 阶段边界：只接受已被实现并验证的空工程结构

项目采用 Pydantic strict schema，字段来自规范 §9.1 的默认空工程示例。`version`
是必需的 `1`；其他缺省节来自模型默认值或打包的 `defaults.toml`，两者有测试保持
一致。`extra="forbid"`，未知字段不会被静默丢弃。

Stage 0 只实现 `view.type = "map"`、`projection = "mercator"` 和默认的两类地理
图层配置。`models`、`section`、非默认图层类型、非 Mercator 投影会明确失败，
不会在 `validate` 中声称已验证未实现的数据能力；Stage 1/2 在实现对应行为时
再扩展 schema。`validate` 当前覆盖语法、schema 版本、字段约束和 Stage 0
空工程形状，数据路径/单位验证从 Stage 1 开始。

项目 API 在 Stage 0 没有修改、打开、保存或导出端点，`revision` 固定为 `1`。
因此默认空工程永远不会因打开网页而写盘。

### D2 — 投影、坐标方向和像素语义

- `mercator` 实现为 **EPSG:3395（WGS 84 / World Mercator，椭球）**，并在 PROJ
  定义中使用 `+over` 保留工程经度分支。这样 `[169, 181, -44, -33]` 不会在
  ±180 处被折回成 `-179`，默认区域 `[107, 117, 30, 40]` 的坐标不变。
  PROJ 定义保存在预览元数据中。Stage 0 不接受其他投影；其他投影在后续
  Stage 实现，不伪造支持。
- 经纬度端点来自 EPSG:4326；投影东向/北向单位为米。测试用**独立的 WGS84
  椭球 Mercator 解析公式和不动点逆公式**逐项核对 pyproj 结果，而不是拿 pyproj
  和自己比较。
- 像素约定为原始 PNG 的左上角原点，`axes_bbox_px` 是地图轴的连续外边界，
  边界属于有效区域。`x` 向右增加，`y` 向下增加（纬度向上），`y` 在
  像素→投影转换中显式翻转。`projection` 元数据带 `x_min/x_max/y_min/y_max`；
  前端和 `/api/query` 使用同一组边界。
- 地理范围的中点 `(112, 35)` 是**地理中点**。Mercator 的纬度是非线性的，所以
  `(112, 35)` 不是位图中心像素；默认图中心像素是约 `35.154766°N`。代码和测试
  都保留这一真实关系，不把纬度当线性坐标。轴框的像素宽高比等于投影范围宽高比。
- 前端使用 `pointerup` 事件的浮点 `clientX/clientY`（浏览器 `click` 事件坐标常
  被舍入为整数 CSS 像素）。用 `getBoundingClientRect()` 把显示矩形、留白
  偏移和 CSS 缩放换算到原始图像像素；不乘 `devicePixelRatio`。E2E 在
  DPR 1 和 DPR 2 的 1280×800、1440×900 视口验证中心与近边界点。

### D3 — 单张 Matplotlib 预览

- 用面向对象 `Figure` + `FigureCanvasAgg`，不导入或使用 pyplot，不共享可变
  pyplot 状态。预览大小 150 DPI；`layout.width_cm` 决定位图宽度，高度按投影
  纵横比与坐标标注边距计算，不拉伸地图。图像尺寸写入元数据并以 PNG IHDR 校验。
- 默认只画坐标框、经纬网、刻度和坐标轴标题；没有任何地形、海岸线或模型数据，
  不使用占位数据冒充结果。`basemap.status = "coordinate_frame_only"`。
  标题栏/侧栏明确显示“仅坐标框”和地理资源不可用状态。
- `style.font_family`、`font_size`、`background` 应用于预览。字体通过
  `FontProperties` 局部指定；请求字体缺失时使用 DejaVu Sans 并在
  `metadata.font` 记录 `requested/resolved/substituted`，界面也显示替代关系。
- 画图请求在 `RenderStore` 的锁内串行执行，FastAPI 路由通过
  `run_in_threadpool` 调用，不阻塞事件循环。内存中最多保留 8 个预览 PNG 和元数据；
  超出后淘汰最旧记录。渲染不读缓存、不下载 provider、不写磁盘。

### D4 — Stage 0 HTTP API 契约

最小稳定 API 为：

- `GET /api/health` → `{"status":"ok","version":"0.1.0"}`
- `GET /api/project` → schema/软件版本、revision、空工程状态、区域/投影和地理资源状态
- `POST /api/render/preview` → 生成默认预览，返回 `render_id`、`revision`、
  `image_url`、完整预览元数据
- `GET /api/render/{render_id}` 与 `GET /api/render/{render_id}/image`
- `POST /api/query` → 按 `render_id` 批量转换原始图像像素 ↔ WGS84 经纬度
  （`points` 1–512 条，`kind` 为 `pixel` 或 `lonlat`）

`/api/query` 的 `projected` 为投影米、`value` 为 `null`、`value_status` 为
`no_model`；Stage 0 不伪造数值。超出地图轴框/范围的请求返回 `in_map=false`；
模型值查询留给后续阶段。请求错误统一为
`{"error":{"code","message","field?","details?"}}`，不返回内部堆栈。预览 id
未知返回 404，旧 revision 的预览查询返回 409 `stale_render`。`/api/openapi.json`
可离线访问，未启用依赖 CDN 的 Swagger UI。

Stage 0 固定监听 loopback（`127.0.0.1`），没有写 API，也没有跨源 CORS。完整的
Origin/Host/会话防护、文件授权和上传安全在后续阶段随写操作一起实现。

### D5 — 前端：最小可用 React/Vite 页面

使用 React 19、TypeScript、Vite 8、Zustand 5；纯 CSS 实现单页。规范列出的
Tailwind/shadcn/Lucide 及三栏工作台属于 Stage 3，不在 Stage 0 引入未使用的
组件库或空壳控件。页面只显示真实可用的能力：工程状态、默认区域/投影、资源
不可用状态、重新加载/重试，以及点击地图后的坐标读数；不出现未实现的
Map/Section/Split、导出、模型或主题按钮。

初始加载同时请求 `/api/project` 与 `/api/render/preview`；刷新时旧预览留在
屏幕直到新图就绪，请求序号确保旧响应不能覆盖新状态，失败显示可重试错误。
只有 `/api` 同源请求，没有 CDN、外链字体或外部资源。

构建产物提交在 `src/seiscanvas/web/dist/` 并被 wheel 收录（见 D6）。因此安装
wheel 运行时不要求 Node.js；Node 只在开发时重建前端。Vite 的 `package.json`
版本通过编译常量显示在标题栏。

### D6 — CLI、索引与 wheel 打包

- Typer 命令：`--version`、`--help`、`init [PATH]`、`validate [CONFIG]`、
  `web [CONFIG] [--port N] [--no-browser]`。端口只允许 1–65535，默认 8765。
- `web` 默认读取当前目录 `seiscanvas.toml`；没有默认文件时以**未保存的内存空
  工程**启动且不写盘；显式路径不存在/无效会报错退出；已存在默认文件时读取它。
  `init` 用独占创建，绝不覆盖已有文件（包括符号链接），可创建显式嵌套路径的
  父目录。`validate` 对语法、版本、字段约束和默认空工程结构给出非零退出码。
- 服务只绑定 `127.0.0.1`（Stage 0 不提供公开 host 选项）。启动前 bind 检查端口，
  占用时给出明确错误和替代 `--port` 提示并非零退出；不自动换端口。`--no-browser`
  禁止自动开浏览器；默认在 Uvicorn 就绪后开。Ctrl+C/SIGINT 由 Uvicorn 正常
  关闭并返回 0。
- Python 包使用 Hatchling src layout，`pyproject.toml`/`__init__.py`/前端
  `package.json`/安装元数据版本统一为 `0.1.0`，有测试检查。`uv.lock` 和
  `frontend/package-lock.json` 锁定依赖。前端 `dist/` 是**包数据而非构建忽略项**；
  最初 `.gitignore` 的 `dist/` 会误伤它并被 wheel 验收测试发现，已改为只忽略根
  `/dist/`。构建验收命令是 `SEISCANVAS_RUN_PACKAGING=1 uv run pytest tests/packaging -v`。
- 干净环境验收在仓库外新建 uv venv 安装 wheel，并把子进程 `PATH` 设为不含
  Node.js 的空目录，运行安装的 `seiscanvas` 控制台脚本、静态 UI、预览与查询。
  该测试是 opt-in 的（会构建/安装并使用网络或 uv 缓存），默认单元测试不依赖网络。

### D7 — 地理 provider 只做 Stage 0 核验

Stage 0 不实现 provider 下载、缓存、裁切或渲染。API 对所有配置的 `source="auto"`
图层始终报告 `status="unavailable", reason="no_local_resource"`；不会因为配置里
写了 auto 就假装资源可用。没有用户数据、没有缓存、没有网络时默认坐标框仍可打开。

[GEO-PROVIDERS.md](../design/GEO-PROVIDERS.md) 记录了 2026-12-17 对 Natural Earth
coastline 三个分辨率、NOAA ETOPO 2022 和 GEBCO_2026 的官方文档/许可/下载
核验，冻结候选 provider id、dataset version id、允许的失败处理、缓存发布
要求和 Stage 2 未完成事项。Natural Earth 官方网页下载链接当时 404/500，实际
可用的是官方 AWS S3 对象；网页版本标签与 ZIP 内 `VERSION.txt` 有冲突，因此以
完整内容 SHA-256 校验为版本 pin。ETOPO 2022 为 CC0-1.0；NCEI 主站部分接口
当时 503，NOAA PIFSC ERDDAP 的 15″ 区域子集实际下载成功；完整 60″ 文件的
全文件 SHA 尚未计算，不能冒充已 pin。该脚本只供开发时运行：
`python3 scripts/verify_geo_providers.py`。

## 后果与后续

- Stage 1 需要扩展 schema（models/files/非默认 view），实现读取、坐标/单位、
  reference/mask 等；在那之前 `validate` 拒绝这些配置是准确而不是缺陷。
- Stage 2 需要实现更多投影、资源读取/下载/缓存和真实图层；Stage 0 的预览
  元数据/像素接口是后续渲染器的兼容起点，不保证后续所有字段不变。
- 仅在本机 macOS arm64、系统 Chrome 上实测了 Stage 0；Windows/Linux 与托管
  Chromium 的 E2E 尚未验证（Stage 4 需要跨平台记录）。
- 未进行操作系统级断网模拟；在实际测试中用阻断 socket 连接的应用测试和浏览器
  请求监听确认启动/预览不发起外部请求。此限制写入 Stage 0 验证报告。
