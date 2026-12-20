# ADR-0004：Stage 3 完整 Web 工作台的实现决策

- 状态：Accepted（Stage 3 本机验收通过；按用户授权继续 Stage 4）
- 日期：2026-12-17
- 范围：仅 Stage 3。不改变规范基线的科学定义、色标方向、默认区域或后续阶段范围。
- 规范基线：[SeisCanvas v0.1.0 Design Specification](../design/SeisCanvas-v0.1.0-Design.md)
- 验证记录：[STAGE-3.md](../validation/v0.1.0/archive/STAGE-3.md)
- 前置决策：[ADR-0001](ADR-0001-stage0-skeleton.md)、[ADR-0002](ADR-0002-stage1-data-engine.md)、[ADR-0003](ADR-0003-stage2-renderer.md)

## 背景

Stage 2 已提供唯一绘图路径和 `/api/project`、`/api/render/preview`、
`/api/render/section`、`/api/query`、`/api/export`、上传、CPT 和地理资源
API，但 Stage 1 的前端仍是仅用于验证据的坐标框页面。Stage 3 把它替换为固定
视口的三栏 Web 工作台，让配置、预览、剖面选点、工程保存/恢复和导出真正
围绕同一份 `ProjectConfig` 工作；不增加第二套绘图实现。

## 决策

### D1 — 固定视口与三栏外壳

- `App.tsx` 使用 `100dvh` 的纵向 flex 外壳；`titlebar`、`quickbar`、中央
  `canvas-wrap`、底部 `statusbar` 都是固定区域，中央画布 `min-height: 0` /
  `min-width: 0` 且 `overflow: hidden`。页面 `body` 不滚动，左右面板各自
  滚动。`workspace` 的网格列由 `leftWidth / handle / center / handle /
  rightWidth` 两个可拖动列宽和两个 6px 分隔条组成。
- 左右面板可折叠，并有可访问名称的 button 展开；列宽和主题写入 `localStorage`，
  不写进科学 `ProjectConfig`。折叠只隐藏面板，不卸载中央图件或清空预览。
- 1280×800 与 1440×900（DPR 2）由 Playwright 实际检查图片盒子位于视口内、
  页面没有整页滚动、中央画布仍有 >380px 宽 / >320px 高。

### D2 — 客户端 draft、历史与单一应用管线

- `frontend/src/store.ts` 的 Zustand store 持有服务端 `ProjectResponse`、
  当前 `ProjectConfig` draft、preview、section preview、查询结果与
  `history / historyIndex`。所有编辑器都通过 `mutateConfig(draft => ...)`
  修改克隆后的配置，并推入历史；撤销/重做只是移动历史索引并发起同一应用
  管线。项目名称也在同一管线中。
- 每次变更运行一次 320ms debounce 的 `apply`：`PUT /api/project` 成功后
  串行请求 `/api/render/preview`；当 `view.type` 为 `section|split` 且有
  `section` 时再请求 `/api/render/section`。预览使用已有 preview 图像直到
  新图回来，期间 `canvas-busy` 显示“正在更新预览…”，不会清空中央图件。
- `applySequence` 是单调递增的守卫。开始应用时先增加它；PUT 后、预览后
  以及 `readPreviews` 内部如果发现序号已变，旧结果直接丢弃，不写入
  preview / sectionPreview / 项目状态。E2E 用路由延迟第一张 preview 并对
  区域做两次快速编辑，确认最终 `data-render-id` 是较新 revision 的图，而不是
  后到达的旧响应。
- 成功后以 `preview.revision` 更新状态栏；失败（例如模型文件缺失返回 422）
  保留上一张预览和本地 draft，并在画布上方显示可重试的错误条。修正失败
  配置或撤销（历史）后才能再次应用。保存和导出前会先强制应用当前 dirty
  draft，因此导出的不是服务器上的旧配置。
- 顶栏的“应用”按钮可立即执行同一 apply 管线，不另起一条渲染/保存路径；
  它不清除历史。明示手动保存，不自动写盘。`Ctrl/Cmd+S` 调用相同保存动作；
  没有路径时打开 Save As 对话框。`beforeunload` 在 dirty 时提示未保存。关于窗口关闭
  提示只在浏览器允许时出现，不是持久化保证。

### D3 — 高频控件、剖面选点与导入向导

- 高频栏（`QuickBar`）包含模型、变量、depth/period 层级（原生层下拉 +
  数值输入，显示“原生层/插值层”）、absolute/relative、`Map|Section|Split`
  以及“选 A / 选 A′”。三维模型的层值来自 `ProjectResponse.models[].levels`
  并写入 `view.depth|period`；二维模型不伪造层级控件。
- 切换 Section/Split 时若没有 `section`，创建默认剖面（区域内部默认 A/A′，
  采样 201，`depth_range=null`）。地图点选复用 `/api/query` 的真实像素→
  经纬度结果，再把 lon/lat 写入 `section.start|end` 并应用。剖面端点因此
  与地图上的选择是同一坐标，而不是前端自行计算的近似值。
- 模型向导（`ModelWizard`）先 `/api/uploads` 上传（或接受本地路径），再
  `/api/models/inspect` 预览前几行/维度/变量；表头、分隔符由检查结果填入
  但用户可改。单位、`absolute/relative/unknown`、深度方向、列映射与
  NetCDF 变量/轴映射是显式输入；不自动猜单位或表示形式。添加只写
  `ProjectConfig.models`，由服务端 YAML/Pydantic 验证和真实加载确认。
- 图层向导（`LayerWizard`）通过同一上传端点导入 station/fault/earthquake
  文件并构造图层配置；topography/coastline 可 point 到本地文件或 `auto`。
  图层列表的可见性、顺序、删除以及右侧属性检查器都只改 `layers` 数组。
- CPT 管理在色标面板：内置色标从 `/api/colormaps` 读取真实 registry 色带
  与 swatch；上传 `.cpt` 后写入 `colormap.cpt_path` 和名称，服务端用
  Stage 2 parser 解析并产出真正的 `ColorScaleInfo.colormap_identifier`。
  `seis` 仍未提供时继续以 `unresolved` 原因显示，不替换为 `seismic`。
- 地理资源面板显示当前地形/海岸线状态、provider attribution 和两个显式
  “下载”按钮；只有点击才调用 `/api/geo/download`，成功后重新读取工程状态。
  工作台不自动联网；无缓存/无网时仍显示坐标框和 `unavailable` 原因。

### D4 — 输入、主题和无障碍约定

- 数字/文本字段（`components/fields.tsx`）在 blur 或 Enter 才提交，避免把
  “1 → 12” 的中间 1 当作有效科学值发往服务端。下拉、checkbox 与显式按钮
  立即变更。快速编辑会重新 debounce 合并为一次最终配置应用。
- 键盘：`Ctrl/Cmd+S` 保存；非文本输入焦点下 `Ctrl/Cmd+Z` 撤销、
  `Shift+Z`/`Ctrl+Y` 重做；`Esc` 取消正在等待的剖面点选。
- 主题是 UI 状态（`system|light|dark`，持久化），通过 `data-theme` 和 CSS
  custom properties 切换；图件自己的 `style.background` 和色标独立，默认
  科研图仍是白底。切换主题不改变科学配置、不触发渲染。
- 交互控件通过可见文字、`aria-label`、`role=tab`、`aria-pressed`、`role=listbox/option`
  与可命名的 `role=separator` 暴露；图标按钮有中文 name。`prefers-reduced-motion`
  下 spinner 减速；没有依赖加载远程字体或 CDN。界面内文字和标签是中文，
  变量名/协议值保持规范中的英文 token。

### D5 — 保存、恢复与冲突语义

- 顶部“保存/另存为/打开”直接调用服务器工程端点；在 Server 端写文件仍是
  原子、默认不覆盖，Save As 会 rebase 相对数据路径并由 `ProjectConfig`
  重新验证。`file_exists` 冲突在对话框里显示“确认覆盖保存”，只有用户显式
  再次确认才用 `overwrite=true` 重试；不静默覆盖。
- 保存成功后清除 dirty，保留同一文档的 revision（来自响应）。页面 reload
  时启动 `load()` 从 `/api/project` 和 `/api/render/preview`（以及 section）
  重建全部 UI 状态。E2E 保存后用浏览器 reload（不是前端内存模拟）核对
  revision、depth、CPT/色标、模型、Split 状态、两个端点、剖面图像与
  导出 sidecar 都是磁盘保存值重建的。

### D6 — E2E 结构与范围

- Stage 1 的 `frontend/e2e/stage0.spec.ts` 是针对旧最小页面的断言；Stage 3
  在此处把它替换为 `frontend/e2e/stage3.spec.ts`（在 git 历史保留旧测试）。
  新 spec 覆盖旧行为空工程/坐标往返，并增加工作台验收流程；Stage 0/1 的
  后端、数据与科学回归仍由 pytest 持续覆盖。
- 每个 E2E 用 `mkdtemp` 创建独立空 TOML，经 `/api/project/open` 设为
  当前工程后加载页面，避免测试间相互污染和写入仓库。真实 UI 上传 CSV、
  检查、添加模型、选变量/层级、改色标/范围/插值、Split、地图点击选
  A/A′、保存/reload、CPT 上传和 PNG 导出；再下载校验签名与 sidecar。
- 浏览器 E2E 不发起地理 provider 下载（避免外部网络影响可重复性）。
  地理下载、SHA pin、ETOPO/Natural Earth 真实缓存已经在 Stage 2 的单元
  测试和隔离 live 下载中覆盖；本阶段只验证资源面板和无资源状态，不把
  “UI 存在”写成“联网下载已 E2E”。真实 TPWT/FFT/MCMC 数据仍未提供。

## 后果与限制

- 工作台主要面向桌面。窄窗口下右栏/快速栏会拥挤，自动折叠/响应式重排
  不在本阶段承诺范围；可手工折叠面板。
- 预览序列守卫保证不把旧响应写进状态，但没有客户端取消已经发出的 HTTP
  请求（服务端请求仍会完成）；这避免丢弃正确结果，代价是快速编辑时可能
  多一次服务端渲染。性能基准属于 Stage 4。
- 没有真实模型文件、完整 CPT 白名单（`seis` 仍 unresolved）或跨平台验证；
  Stage 3 通过这些控制不会制造“科学已验收”的假象，继续在 Stage 4 报告
  pending 与发布边界。
