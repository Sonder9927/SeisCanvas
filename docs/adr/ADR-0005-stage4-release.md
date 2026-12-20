# ADR-0005：Stage 4 发布加固、性能记录与发布判定

- 状态：Accepted as **development-candidate**（本地加固/验证通过；真实数据与未测平台保持 pending）
- 日期：2026-12-17
- 范围：Stage 4 的本地安全加固、发布检查、性能测量和文档；不改变规范基线。
- 规范基线：[SeisCanvas v0.1.0 Design Specification](../design/SeisCanvas-v0.1.0-Design.md)
- 验证记录：[STAGE-4.md](../validation/v0.1.0/archive/STAGE-4.md)
- 前置决策：[ADR-0001](ADR-0001-stage0-skeleton.md)、[ADR-0002](ADR-0002-stage1-data-engine.md)、[ADR-0003](ADR-0003-stage2-renderer.md)、[ADR-0004](ADR-0004-stage3-workbench.md)

## 背景

Stage 3 前服务只靠 loopback 绑定保护；Stage 3 加入写入/上传/导出 API 后，
浏览器页面仍可能尝试跨本地端口或通过 DNS rebinding 触发修改。导出下载路由
原本用 `config.export.directory` 下的文件名读取任意文件；上传目录也没有
symlink containment 或可测试的小限额。Stage 4 还要给出性能实测、sdist/wheel
检查、使用/开发/发布文档和最后的 v0.1.0 判定。

## 决策

### D1 — 本地安全边界：Host/Origin + 浏览器 mutation header，不做伪认证

- `create_app()` 注册 HTTP 中间件。每个请求的 Host 必须是允许的本地名称
  （默认 `127.0.0.1`, `localhost`, `::1`；测试客户端另有 `testserver`/
  `testclient`）。非本地 Host 返回 400 `invalid_host`，挡住典型的 DNS
  rebinding 页面。
- 对 `POST/PUT/PATCH/DELETE`：如果 Origin 存在必须 scheme 为 http(s) 且
  hostname 为允许的本地名；`Sec-Fetch-Site` 只能是 `same-origin`/`none`；
  带浏览器上下文（Origin/Sec-Fetch-Mode/Sec-Fetch-Site 任一）时必须有
  `X-SeisCanvas-Request: 1`。前端 `api.ts` 对所有不安全方法自动加此 header。
  普通本地脚本/TestClient 没有浏览器上下文，不把“无 header”伪装成远程认证
  会话；不返回 permissive CORS header。
- 所有响应加 `Content-Security-Policy`（`default-src 'self'`，允许 React
  内联 style、同源图/请求，禁止 object/base/frame）、`nosniff`、
  `no-referrer`、`X-Frame-Options: DENY`、`Permissions-Policy`。
- 这是 loopback 单用户工具的 CSRF/DNS-rebinding 防线，不是用户认证或
  多租户授权。没有登录 cookie/session、TLS 或公网部署承诺；同用户本机
  进程直接读文件的威胁不在本边界内。相关测试见
  `tests/integration/test_stage4_security.py`，并覆盖 existing tests 的普通
  TestClient 兼容性。

### D2 — 导出下载改为当前进程的导出 allowlist

- `ProjectState.export_file()` 在真正写完候选文件及 sidecar 后，以文件名把
  resolved path 注册到 `_exported_files`；`resolve_exported_file()` 在锁内
  查询。`GET /api/exports/{filename}` 只通过这个表找文件；取消直接用
  `config.export.directory` 查任意文件的逻辑。
- 结果：即使项目 TOML 把绝对导出目录设到别处，也不能把目录变成任意文件
  读取接口；路径遍历字符串也不能命中表。代价是导出记录只在当前进程生命周期
  内有效：以同一 filename 在**重启后**直接访问下载 URL 将返回 404（文件仍
  在磁盘上，UI 重新导出会生成新文件与记录）。这是明确的取舍，安全边界优先。
- 测试覆盖：外部目录的 `secret.txt` 不能通过 `/api/exports` 读取；刚导出的
  PNG 可以通过；`%2e%2e...` 不可；见 Stage 4 security test。

### D3 — 上传资源限制和 symlink 边界

- `create_app(max_upload_bytes=...)` 默认 200 MiB。上传按 1 MiB chunk 流式
  计字节/写临时文件，超限 413 `upload_too_large`；无论成功失败都清理临时
  文件。测试以 `max_upload_bytes=32` 有效验证，不依赖实际写 200 MB 文件。
- 上传目录是 `<base_dir>/uploads`；若它本身是 symlink 则拒绝
  `upload_dir_unsafe`。创建目录后还检查其 resolved 路径在 resolved
  base_dir 内；拒绝逃出其外的路径。现有 basename/控制字符 sanitize、
  不覆盖 counter 后缀与原子替换保留。
- 原数据文件从不改写；上传文件只会当作数据读取，不执行。

### D4 — 性能基准定义与结论（实测而非强制 SLA）

- 新增 `scripts/benchmark_stage4.py`：临时目录生成**明确合成**的
  33×33×15（16,335 行）速度网格，区域 [0,10,0,10]，无地形缓存
  （`coordinate_frame_only`），采样 20 次、预热 2 次，输出 JSON（实际机器见
  `docs/validation/v0.1.0/assets/stage-4-benchmark.json`）。
- 本机 macOS 27.2.1 arm64（Apple M4，16 GB RAM），Python 3.12.11：
  - warm map（`ProjectState.render_map`，含 prepared data/figure/PNG）median
    0.9439 s，p95 0.9691 s（低于建议 ≤1 s，余量约 3%）；
  - `horizontal_slice` 原生切片 median 0.0146 s（≤500 ms）；
  - color map resolve median 0.0000508 s（≤300 ms 的这个 lookup 定义）；
  - 改色 + 完整 map redraw median 0.9443 s——若把“简单色标”解释为用户改动
    后的整图，则**未达到 ≤300 ms**；已明确报告，不能只报 lookup 数字；
  - 201 sample section median 0.0836 s（≤1 s），cold load (config+data) 0.061 s，
    first preview after process imports 0.971 s，peak RSS ~276 MiB。
- 没有 33×33×15 的真实数据；没有缓存/真实低分地形；未测并发/长时/跨平台。
  数据缓存层仅是已加载模型和 RenderStore；颜色改变仍会重做科学取样和
  figure。优化热色标 / 加 prepared cache 归后续工作，不可用降低科学正确性
  换速度。Stage 4 报告把“未达到”列为开放项，不把性能目标变成已通过。

### D5 — sdist/wheel 内容与发布判定

- 把 `tests/packaging` 扩为：除 clean-venv wheel 安装/无 Node 启动外，还
  构建 sdist 并检查必需的 pyproject/README/LICENSE/CHANGELOG/uv.lock、源代码、
  committed web dist、frontend 源/lock、docs/guides、examples、benchmark
  script；禁止 `node_modules`/test-results/`.cache`/`.venv`/`.git`/`__pycache__`/
  pyc 进入。`docs/user-guide`、`docs/DEVELOPMENT.md`、`docs/RELEASE.md`、
  `docs/ARCHITECTURE.md`、`CHANGELOG.md` 与 example 现已存在。
- 最终判定：**v0.1.0 开发候选版 / development candidate**，本地阶段验证
  通过；真实 TPWT/FFT/MCMC、完整 CPT 资产与 Windows/Linux 实际安装仍是
  pending。按规范 Definition of Done，未取得这些输入/平台时不能宣称全面
  验收；不创建 tag、不 push、不上传 PyPI、不创建远端 Release。名称/MIT
  license 只在仓库声明，发布须用户明确确认。

## 后果

- 本地浏览器写操作需要新 header；开发前端后必须 rebuild `dist` 才能运行
  E2E；使用旧前端 dist 时会被 403。Stage3 E2E 在新构建上重跑并覆盖 Header
  路径。
- 导出链接在服务重启后不保证可复用；如果未来需要长期可下载列表，应建立持久
  的、明确授权的导出索引和完整性校验，而不是退回目录式 lookup。
- 性能目标达成情况有混合结果：warm map 刚好达标，slice/section/lookup 达标，
  “改色+重绘”没有。报告保持此区分，不夸大。
- 真实数据与平台仍待外部输入；后续 Stage 4 复查不应抹掉 pending，而应引用
  该 ADR / Stage 4 报告。
