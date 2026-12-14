# 下一帧 · 开发进度

**版本**: beta-0.3.16 | **更新日期**: 2026-12-14

## 🤝 交接说明（新接手先看这里）

### 当前状态（beta-0.3.16）

| 项目 | 状态 |
|------|------|
| 版本 | `0.3.16-beta`（`package.json` / `package-lock.json` 顶层与 `packages[""]` 两处 / `server/main.py` / 状态栏 / 本文档已同步） |
| 测试 | 后端 704 例、前端 262 例，全绿；`tsc -b` 0 错误（0.3.15 发版时为 539/231） |
| 发行版 | `release/NextFrame-0.3.16-beta-win64/`（60.2 MB）+ 同名 zip（30.2 MB），2026-12-14 全量构建 `build:release`；已冒烟（隔离 `NEXTFRAME_HOME` + `NEXTFRAME_PORT=8160`，health 报 `0.3.16-beta` / `frozen=true`，下播种 `logs`/`projects`/`.env`，真实 HTTP 下伪造 Host → 403、回环 Origin 回显、恶意外部 Origin 无 ACAO，备份 create/list/restore 全通（恢复后正文回到备份内容、安全备份存在、`../evil.zip` → 400），`/` 200，kill 后端口释放、隔离目录清理） |
| 上一版 | `release/NextFrame-0.3.15-beta-win64/` + 同名 zip（31 MB，2026-12-05：事件树画布四轮 + UI 设计 token 翻新） |
| 本轮改动 | **稳定与止损轮**（详见「beta-0.3.16」节）：① 本地 API 安全收紧（CORS 仅回环 Origin + Host 头校验，`NEXTFRAME_ALLOWED_HOSTS` 可显式放行非回环 Host）；② 备份加固（原子写入 + 微秒唯一名 + 列表/恢复 API + 设置面板备份列表与恢复确认，恢复前自动安全备份）；③ 挂载运行三处健壮性修复（剪贴板恢复重试、验证失败也折叠选区、取消后不再抓取/弹失败提示）；④ CI（Windows：后端 pytest + 前端 tsc/vitest）；⑤ 文档与版本号同步、新增 `ROADMAP.md` |

### 常用命令

```powershell
# 开发（后端 :8001 + 前端 :5173）
npm run dev

# 测试
npm run test:backend        # cd server && .venv\Scripts\python.exe -m pytest -q
npm run test:frontend       # cd frontend && npx tsc -b && npx vitest run

# 构建免安装发行版（会依次重建 shared → frontend → tiktoken 预热 → PyInstaller → 组装 + zip）
npm run build:release
npm run build:release:fast  # 只改了后端时跳过前端重建
```

### 关键约定与坑（踩过才写）

1. **用户配置不在可写根**：`~/.nextframe/config.json` 是全局配置；环境变量 `NEXTFRAME_HOME` 只影响 `.env` / `projects/` / `logs/` / `attach_ball.json` / `attach_card.json`，**不影响 config**。用隔离目录做冒烟时，任何 `PUT/PATCH /api/config` 仍会改到真实配置。
2. **挂载运行默认关闭**：开启涉及全局热键 + 模拟 Ctrl+C，任何入口都必须保留隐私警告与开启确认；`attach_enabled` 绝不能被旧配置快照静默写回（快捷面板因此只用 `PATCH /api/config` 逐字段保存）。
3. **图标与挂载运行是两个独立开关**：`attach_enabled`（全局热键/抓取）与 `attach_ball_enabled`（悬浮图标）互不控制；`worker.start()` 无论热键开关都会按图标开关启动 overlay/图标，热键另走注册/移除分支（`reload_config` 只在两者都关时才 `stop()`）。图标开着但挂载关闭时，点击图标只弹提示、**绝不抓剪贴板**；关闭图标也不得停掉热键。状态栏 `status()` 里 `enabled`=热键、`icon`=图标、`busy`=任一预测进行中。
4. **tkinter 单线程**：悬浮卡与图标都在 `attach-overlay` 线程里创建并操作；其他线程只能通过 `queue.Queue` 投递事件（`OverlayController.enqueue`），禁止直接碰控件。
5. **窗口不抢焦点**：卡片/图标都是无边框置顶窗口，`WS_EX_NOACTIVATE` + `WS_EX_TOOLWINDOW`；Esc 关闭靠临时注册的全局热键，不要改成窗口内绑定。
6. **色键透明 + 单色阶**：图标画在 `-transparentcolor` 窗口的 Canvas 上，所有颜色必须经 `attach.colors.blend()`；不要直接输出 `#010203`（透明键色）否则会抠洞。配色统一走 `attach.packs.base.tones()` 的同一色相阶（accent → surface/bg），不要引入互补高反差色（旧版的粉腮红就是反面教材）。
7. **动画模组接口**：新动画包 = `server/attach/packs/<name>.py` 里一个带 `id` / `label` / `label_en` / `draw(ctx)` 的类，然后在 `packs/__init__.py` 注册。`draw` 只负责画一帧（overlay 负责清屏/尺寸/主题/ticker），坐标必须落在 `0..size`；注册后菜单、`GET /api/attach/packs`、设置与快捷面板自动出现。`test_attach_ball.py` 的伪 canvas 契约测试会遍历所有已注册模组 × 尺寸 × 主题 × 状态校验边界。
8. **图标 busy 状态来自两路预测**：挂载管线（`_state.busy`）与网页预测（`note_web_prediction_start/end` 计数）通过 `_sync_ball_state()` 合并；网页那路由 `main._note_web_prediction` 中间件包住响应 `body_iterator`，SSE 流要等最后一帧才结束 busy——改中间件时不要只包 handler，否则流式预测会提前熄灯。
9. **接口契约**：`POST /api/attach/trigger`（`force=True`，显式触发）、`POST /api/attach/cancel`、`GET /api/attach/packs`、`GET /api/attach/status`（含 `enabled`/`icon`/`busy`）、`PATCH /api/config`（逐字段）、`PUT /api/config`（整份，仅设置面板用）。
10. **发行包里的 `.bat` 必须纯 ASCII + CRLF**：cmd 按字节偏移解析批处理，UTF-8 中文会错行并吞命令。
11. **构建前先退出正在运行的 NextFrame**：`build-release.ps1` 检测到运行中实例会直接中止。
12. **工作区遗留**：`world_settings/`（用户设定素材）与 `tmp/`（调试截图）已进 `.gitignore`，不再挂在 git status；`release/` 目前存有 0.3.12–0.3.16 五版产物，要瘦身就删更早版本、保留上一版 + 当前版。
13. **Fairy 图标资产是粉丝向原创**：`assets/fairy/` 下的 SVG/PNG/ICO 是按公开视觉特征重绘的，没有使用官方素材；版权归 miHoYo，仅用于非商业个人项目。渲染脚本 `render-icon.ps1`（.NET System.Drawing，无第三方依赖）+ `build-ico.py`（PNG 条目打包 ICO）可随时重新生成；应用内的「Fairy 妖精」是同一造型的 tkinter Canvas 版本（`server/attach/packs/fairy.py`），两者比例/配色需一起改。
14. **长周期动画用 `PackContext.clock`，不要用 `phase`**：`phase` 只有 0..2π、约 2.9 秒就回绕，15 秒一圈的睫毛旋转、4 秒脉冲、4.6 秒故障调度一旦用 `phase` 会在回绕处跳帧。`clock` 是悬浮球自己用 `time.monotonic()` 累计的连续秒数（`overlay._Ball._anim_clock`），新增慢周期动画一律读它；`phase` 继续供只做快周期（≤2.9s）的老模组使用。
15. **Tk 色键窗口没有 alpha，且本机 Tk 实测忽略 stipple**：`-stipple` / `-outlinestipple` 画出来仍是实心（`fairy-eye` 开发时在 32–256px 实机验证）。要「半透明」只能用预混合色 + `dash` 虚线（空隙才是真正的透明像素），或整帧调亮调色；不要指望 stipple。
16. **状态切换故障用 `state_age`，pack 保持无状态**：`overlay._Ball` 在 `ball_state` 变化时记录 `_busy_changed_at`，每帧传入 `PackContext.state_age`（距切换的秒数）；`< 0.26` 时参考会播放 threads→blocks→threads 的两段 glitch。不要在动画包里自己缓存「上一帧状态」，否则取消/重绘时容易卡在错误表情。
17. **图标尺寸范围在三处必须同步**：`server/models/config.py` 校验（`ge=32, le=256`）、`server/attach/overlay.py` 的 `_BALL_MIN_SIZE` / `_BALL_MAX_SIZE` / `_BALL_PRESETS`、前端 `frontend/src/api/ballSize.ts`（滑杆 32–256、步进 8）。改范围时三处一起改，否则滑杆能选到后端会 422 的值。
18. **动画参数走同一条热重载链路**：`attach_ball_intensity` / `attach_ball_glitch` 写在 `ConfigData` → `config_service.NON_LLM_FIELDS` 持久化 → `worker.start` 把值传给 `overlay.set_ball` → `_Ball` 存字段并在 `_draw` 里放进 `PackContext`。强度在 `_tick` 里同时乘 `phase` 步进与 `_anim_clock` 增量（所有周期一起变快/变慢），故障开关只在支持故障的模组里生效；新增参数照这条链路接即可，不要绕过 `PackContext`。
19. **默认模组由注册表决定**：`attach.packs.DEFAULT_PACK_ID`（当前 `fairy-eye`）与 `ConfigData.attach_ball_pack` 默认值必须一致，前端 `DEFAULT_ATTACH.attach_ball_pack` 也要同步；老配置里保存过 `geo-fish` 的用户不会被迁移，仍按已保存值启动。
20. **版本号四处同步**：`package.json` / `package-lock.json`（顶层与 `packages[""]` 各一处）/ `server/main.py` 的 `VERSION` / `frontend/src/components/StatusBar.tsx` 的状态栏文本；`build-release.ps1` 只从 `package.json` 读版本，文件夹名与「使用说明.txt」里的版本都跟它走。
21. **RGBA 路径上 `ImageDraw` 的 fill/outline 是「替换」不是「合成」**：直接在半透明成品上画
    wash/描边会把 alpha 一并替换（眨眼 wash 曾把整盘 alpha 255 → 7，图标变暗环）。凡是要
    「叠一层半透明效果」，先画到独立图层再 `alpha_composite`（见 `fairy_eye_rgba.render` 的
    flicker / contact-rim 写法）。`test_fairy_eye_rgba.py` 有回归测试。
22. **ctypes 调 user32/gdi32 必须声明 argtypes/restype**：64 位 HWND/HDC/HINSTANCE 会溢出
    ctypes 默认的 c_int（`OverflowError: int too long to convert`）。`layered.py` 的
    `LayeredBallWindow.__init__` 里有整套声明可抄。
23. **agent/CI shell 的桌面与真实桌面不是同一个**：`IsWindowVisible=True` + `GetWindowRect`
    正确 ≠ 抓图能看到窗口（本会话用纯红窗口验证过抓图 0 命中）。窗口类代码的自动化验证走
    API/几何/回退逻辑断言；**视觉取证必须在用户的交互式会话跑**
    `fairy-eye-upgrade/tools/live_rgba_ball.py`。
24. **实窗冒烟与 pytest 不要同进程链运行**：一次 `live_rgba_ball.py && pytest` 曾出现 42 例
    瞬态失败（窗口销毁期资源竞争），单独重跑全绿。发版冒烟照老流程隔离 `NEXTFRAME_HOME`。
25. **Tk canvas `configure(width=…)` 不会清空画布项**：所有「输入层命中盘面」这类
    once-painted 图元，在尺寸/包变化时必须显式失效重画（`_hit_painted` 闩锁只该在
    真正重画后置 True）。
26. **长文档做多次锚点字符串手术时，每次写入后立刻校验完整性**（行数/章节锚点），
    并在动手前留 `git show HEAD:file` 底稿——本轮 PROGRESS.md 曾在一次编辑后被截断，
    靠 git 原稿重放全部编辑恢复。
27. **LLM 出站请求必须走 `build_ssl_context()`**：httpx 在 `SSL_CERT_FILE` 已设时**只信该文件**
    （本地代理/MITM 工具常导出它），公共 LLM API 会报 `CERTIFICATE_VERIFY_FAILED … self-signed
    certificate in certificate chain`。`server/services/ssl_context.py` 的 `build_ssl_context()`
    保留 certifi 公共根、把 `NEXTFRAME_CA_BUNDLE` / `SSL_CERT_FILE` 作为附加信任包叠加（lru_cache）；
    `llm_client`（complete/stream）与 `llm_router.test` 已接入。**新增任何出站 httpx 请求都不要裸
    `AsyncClient()`**，一律 `verify=build_ssl_context()`；回归 `test_ssl_context.py`。
28. **UI 视觉一律走 `--nf-*` 设计 token**：圆角/阴影/光晕/渐变/动效时长与缓动/字体/z-index 全部定义在
    `frontend/src/index.css` 的深浅两主题块（beta-0.3.15 起）；新样式禁止硬编码 px 阴影、hex 光晕或
    `border-radius: '4px 0 0 4px'` 手搓分段。全屏遮罩/面板壳直接复用 index.css 的共享基座
    （10 类 overlay + 11 类 shell 选择器，新弹窗把类名加进列表即可获得 blur+scale-in），分段控件用
    `.nf-seg`，按钮用 `.nf-btn-*` 族。深浅主题只需维护变量块，组件引用 `var(--nf-*)` 自动适配。
29. **本地 API 安全边界**：`main.py` 的 `HostValidationMiddleware`（最外层，`/api` 与静态托管都覆盖）
    只放行回环 Host（`localhost` / `127.0.0.1` / `::1`）与 `testserver`（TestClient），伪造 Host 一律 403；
    `CORSMiddleware` 用回环 Origin 正则（`localhost` / `127.0.0.1` / `[::1]` + 可选端口），不再有通配符。
    刻意用 `NEXTFRAME_HOST` 监听非回环地址时，必须把浏览器访问的主机名写进 `NEXTFRAME_ALLOWED_HOSTS`
    （逗号分隔、精确匹配、不支持通配符），否则连健康探针都会 403。回归 `test_security.py`。
30. **备份/恢复语义**：备份名 `backup_YYYYMMDD_HHMMSS_ffffff.zip`（冲突加 `_N`），zip 先写 `.tmp_backup_*`
    再 `os.replace`；恢复先完整校验（名称/路径穿越/保留目录/zip 完整/目标冲突）再动项目，默认先建安全备份，
    逐文件原子覆盖；**不删除归档里没有的文件**、不碰 `_续写草稿`/`_提示记录`/`_backups`。接口契约：
    `GET /api/backup/list?folder_path=`、`POST /api/backup/restore {folder_path, backup_name}`；回归
    `test_backup_service.py` / `test_backup_router.py`。

### 下一步（建议优先级）

> **0.3.16 稳定轮已收口**；后续路线见 [ROADMAP.md](ROADMAP.md)：0.4 核心循环打磨（「换一句」多版本 / 上下文编排器 / 分模式模型 / 提示词外置）→ 0.5 长篇一致性（事件树成为上下文记忆层）。

1. ~~快捷面板补上预测字数、保存目标提示，并让「完整设置 →」定位到挂载区~~ **已完成（beta-0.3.13）**。
2. ~~设置面板的保存仍是整份 `PUT`，可改为 PATCH，避免长时间开面板时覆盖别处改动~~ **已完成（beta-0.3.13）**。
3. ~~状态栏 🪝 目前 15s 轮询，考虑改为事件推送或窗口聚焦时刷新（图标/热键分离后更容易不一致）~~ **已完成（beta-0.3.13，聚焦/可见性刷新，健康检查保留慢轮询）**。
4. 图标动画可以继续加包（例如涟漪/像素/极简光点），接口已就绪；动画强度 / 故障开关已落地，后续可给单个模组加专属参数。
5. ~~可选：把 `assets/fairy/fairy-icon.ico` 接进 `packaging/nextframe.spec` 作为 exe 图标~~ **已完成（beta-0.3.13）**。
6. 计划中的 VS Code 扩展 / Tauri 桌面端；Obsidian 插件仍为暂存状态（核心逻辑已写，待适配 Plugin API）。
7. ~~「Fairy 之眼」升级~~ **已完成（beta-0.3.8）**：真 alpha 分层窗口渲染上线，默认 `auto` 生效；升级准备区 `fairy-eye-upgrade/` 保留（NEXT-ROUND.md 有完整记录与验证指引）。
8. ~~事件树打磨：节点手动增删 / 分支重命名换色 / 节点拖拽 / 推演方向 / 推演草稿~~ **已完成（2026-11-29，见专节二轮）**；余下：推演上下文纳入章节原文（质量-成本权衡待观察）、拖拽位置持久化（当前为面板会话态）。

### beta-0.3.16：稳定与止损（2026-12-14）

| 项 | 说明 |
|----|------|
| 🔐 安全收紧 | `server/main.py`：CORS 从 `allow_origins=["*"]` 改为回环 Origin 正则（`https?://(localhost|127.0.0.1|[::1])(:port)?`，不回声 `*`、不带 credentials）；新增纯 ASGI `HostValidationMiddleware`（最外层，先于 CORS/路由/`_note_web_prediction`）：只接受唯一回环 Host 与 `testserver`，缺失/重复/伪造 Host → 403 JSON；`NEXTFRAME_ALLOWED_HOSTS` 显式放行额外主机（精确匹配、不支持通配符）。防任意网页跨源读取本地 API 与 DNS rebinding。**残余**：跨站简单 POST（如 `/api/shutdown`）未做 Origin/令牌级 CSRF 防护，属后续项 |
| 🛡 备份后端 | `backup_service.py` 重写：`create_backup` 改为临时文件 + `os.replace` 原子写、微秒级唯一命名、保留数逻辑不误删刚建的备份；新增 `list_backups`（仅 `_backups` 下普通 `backup_*.zip`，新→旧）与 `restore_backup`（先校验名称/zip 完整/成员路径/保留目录/符号链接/目标冲突，全部通过才建安全备份并逐文件原子覆盖；不删归档外文件、不碰 `_续写草稿`/`_提示记录`/`_backups`）。`backup_router.py` 新增 `GET /api/backup/list`、`POST /api/backup/restore`；`ValueError→400`、`FileNotFoundError→404`。安全备份默认开启，返回 `safety_backup` |
| ♻️ 备份前端 | `frontend/src/api/backup.ts`（新）：typed list/restore/create + `BackupApiError`（network/http/malformed，提取 FastAPI detail）；设置面板备份区新增列表（时间/大小/名称、新→旧）、刷新、加载/空/无项目/错误态、逐项恢复（模态确认 + 遮罩/取消安全关闭，不连带关设置面板）、成功 toast 显示恢复文件数与安全备份名（无则省略）、立即备份后刷新列表；i18n 中英各 29 个 `backup*` 键；样式复用 `--nf-*` token |
| 🪝 挂载运行健壮性 | `attach/capture.py`：剪贴板原文恢复改为有界重试（3×50ms，绝不抛）；collapse-diff 验证在折叠键发出前异常退出时补发折叠，避免 Ctrl+A/Ctrl+Shift+Home 的选区遗留被下一次按键覆盖。`attach/worker.py`：预抓取暂停与抓取期间收到取消立即返回（不再发抓取键、不再弹「未检测到选中文本」）。**未改**：流式读超时 `timeout=None` 下服务商挂起时取消无法及时观测（需动 `llm_client`，留后续）；抓取失败 vs 剪贴板失败仍共用一条提示（API 契约不破） |
| ⚙️ CI | 新增 `.github/workflows/ci.yml`：push/PR 触发，windows-latest 两个并行 job（Python 3.12：pip install `requirements-dev.txt` + `pytest -q`；Node 22：`shared` npm ci/build → `frontend` npm ci → `tsc -b` → `vitest run`），带 pip/npm 缓存与 concurrency 取消。注意 lockfile 的 resolved 指向 npmmirror（runner 需可达） |
| 📚 文档 | 新增 `ROADMAP.md`（0.3.16–0.6 路线）；`DESIGN.md` 顶部加状态说明（早期快照，部分已落地/过时）；`README.md` 补备份列表/恢复、API 端点、安全边界与 `NEXTFRAME_ALLOWED_HOSTS`；`.env.example` 补 `NEXTFRAME_HOST` / `NEXTFRAME_ALLOWED_HOSTS` 注释；修正过时统计 |
| 测试 | 后端 539 → **704**（+75 `test_security.py`、+82 `test_backup_service.py`/`test_backup_router.py`、+8 挂载测试）；前端 231 → **262**（+31 `backup.test.ts`，含备份 API 与设置面板 UI 流程）；`tsc -b` 0 错误；本机全量 `pytest -q` 704 passed、`vitest run` 17 文件 262 passed |
| 发行 | `release/NextFrame-0.3.16-beta-win64/`（60.2 MB）+ 同名 zip（30.2 MB），2026-12-14 由 `npm run build:release` 全量构建（PyInstaller 日志确认 `Copying icon to EXE`）。冒烟：隔离 `NEXTFRAME_HOME` + `NEXTFRAME_PORT=8160` 启动 exe → `/api/health` 报 `0.3.16-beta`/`frozen=true`/根目录正确；伪造 `Host: evil.example` → 403；`Origin: http://localhost:5173` 回显 ACAO、`https://evil.example` 无 ACAO；示例项目 `POST /api/backup/create` → `GET /api/backup/list` → 改动章节 → `POST /api/backup/restore`（默认安全备份）→ 正文逐字节回到备份内容、安全备份文件存在、`backup_name=../evil.zip` → 400；`GET /` 200 且 dist 含新资源；taskkill 后端口释放、隔离目录删除干净 |

### 事件树模块（🌳 事件线主轴 + 虚构分支推演）（2026-11-28 首轮 · 11-29 二/三轮随 beta-0.3.14 发版 · 四轮随 beta-0.3.15 发版）

| 项 | 说明 |
|----|------|
| 需求 | 把已写章节编织成事件线：每章拆解成事件（基本单元）、各章首尾连接成**主轴**；后续推演剧情挂在主轴/任意节点之后，构成**虚构分支事件树**（作者未落笔）。增量契约：文章未修改则旧事件线保持不变、只推演未来；作者可手动编辑节点，可整树或按章重构；同一节点可多次推演成多分支 |
| 数据模型 | 单 JSON：`<project>/.nextframe/事件树.json`（`.nextframe` 是应用专属目录，章节扫描天然不见）。节点单亲指针成树：`kind: written/fictional`，written 带 `chapter_index` 与**原文锚点**（`anchor_text` 逐字引文 + `anchor_start/end` 字符区间——LLM 摘 15-40 字原句、后端 `find` 定位，未命中保留引文但区间为 null；引文查找单调前进 + 全局回退），fictional 分支根带 `branch_label`（分支1/2…按同起点兄弟序）与 `origin_chapter_index`（重构后重挂锚点）；`chapters` map 是**章节集合记录**：全文 sha256 + 文件名 + **章节级简述**（编织时 LLM 生成的 `{summary, events:[…]}` 对象、可手动编辑）。损坏/缺失降级空树 + warning（settings_service 风格），原子写 temp + `os.replace` |
| 推演上下文 | **推演以起点锚点之前的原文为上下文，而非事件线本身**：前章全文 + 本章锚点前半（`_preceding_text`），`event_tree_context_chars` 尾截（锚点附近优先保留）；被截掉的早期章节退化为「章节简述」行（`_tail_cap` 返回 omitted 章号）；虚构起点回溯最近 written 祖先的锚点、并保留分支既有虚构路径（虚构事件没有原文）。锚点失配 = 章节 hash 失配 = stale（`chapter_status`），前端据之显示顶部通知条一键重构 |
| 增量语义 | `weave mode=new` 只拆**从未拆过**的章：hash 相同 → 零 LLM 调用直接跳过（先前的文章未修改 → 事件线保持不变）；hash 变了 → 标记 stale 跳过，重构走 full/chapter。**先拆后换**：所有 LLM 拆解成功才一次性替换文档，中途失败旧主轴原封不动（回归测试钉死）。full 重构后虚构根按 `origin_chapter_index` 重挂该章新首事件（章已删挂主轴尾），章节简述随之重生成；chapter 重构替换该章新旧节点、重接前后章链、重挂其上的分支根；在已编织章节之间插入新章会自动重接后章链头 |
| 推演 | `speculate`：设定前缀（`build_settings_prefix`）+ 主轴摘要链（新配置 `event_tree_context_chars` 尾截、整行丢弃、0=不限，**每章头下带「本章简述：…」行**）+ 起点若为虚构节点附分支既有路径 → LLM 输出 JSON。`attach=new_branch` 在起点建分支根再续链；`attach=append` 直接沿起点续链（前端只对虚构尾节点提供「延长」）。**本项目首个 LLM 结构化输出**：`parse_events_payload` 剥 ```围栏 → 首尾括号截取（`[`/`{` 双候选）→ 对象 `{summary, events}` 或裸数组双形态容忍；**空输出加固**（实机踩坑：模型对拆解请求回字面 `[]`）——解析失败自动带纠正信息重试一次 → 仍不行退回「1. 标题：摘要」行级兜底解析（`parse_events_lines`）→ 全败抛 `LLMOutputError`→502，每次失败原始输出落 `logger.warning`；prompt 用具体示例替代省略号并明确「非空数组」；拆解任务固定低温 0.2（抽取型任务，不用全局创作温度）；空章节文件直接跳过不烧调用。坑：prompt 模板过 `.format()`，JSON 示例的 `{}` 必须写成 `{{}}`（首版即踩） |
| 后端 | 新增 `services/event_tree_store.py` / `event_tree_service.py` / `event_tree_records.py`（运行记录存取）/ `routers/event_tree_router.py`（GET 树+chapter_status、POST `/weave`、`/speculate`、**`/weave/stream` + `/speculate/stream`（SSE 监控帧）**、PATCH `/node` 任意节点可编辑、`/chapter` 编辑章节简述、DELETE `/node` **批量**（`node_ids` 重复参数；仅 fictional、含子树、缺 id 静默跳过、全缺 404）、DELETE 清空、GET `/records` + `/records/read`、POST `/records/restore`）；`prompt_service` 键 `event_weave`（要求 anchor 原句）/`event_speculate`（中英，无 thinking 变体）；config 字段 `event_tree_context_chars`（默认 6000） |
| 运行记录 | **每次编织/推演落一个 markdown 记录**，双子文件夹分放：`.nextframe/事件编织/` 与 `.nextframe/事件推演/`（时间戳命名、同秒 `-2` 后缀；scrap_store 模式）。记录 = 人读元信息行 + ```json 围栏载荷（编织：mode + 各章 {index,name,hash,summary,events含锚点}；推演：origin_id/attach/events）。`POST /records/restore` 把载荷回填到树：编织记录按章替换拆解（保留前后章链、虚构根重挂、恢复进空树时用运行锚点跨章续链——回归钉死）；推演记录把分支重挂回起点（起点已删 → 明确报错）；载荷损坏 → 「记录损坏」。restore 不调 LLM |
| 监控台 | 编织/重构/推演全部走 SSE 流式端点：`_complete_events_stream` 消费 `LLMClient.stream`（`timeout=None`），原始 LLM delta → `token` 帧，纠正重试/行级兜底 → `retry`/`fallback` 帧，逐章 → `chapter_start`/`chapter_done`/`skip`（unchanged/stale），终结 → `done`（携带已保存的树）或 `error`。**先拆后换在流式下依然成立**：树的变更只在内存、`run()` 成功才 save，LLM 中途 500 → `error` 帧 + 磁盘原样（回归钉死）。实现是 `_queue_frames(run)`：run 在 asyncio task 里跑、emit 推队列、生成器边到边 yield（回调无法直接 yield，队列是唯一活体流方案）；验证全部**急切**发生在返回生成器之前（404/400 语义保住）。非流式 `/weave` `/speculate` 端点保留不动（emit=None 走原 `complete()` 路径）。前端 `streamEventTree`（stream.ts 同款 SSE 读取器，返回 abort fn）→ 面板 🖥 监控台窗格：随操作自动打开、逐章标记、token 帧合并进同一条原始输出、自动滚底、两步确认的重构/推演也走同一链路 |
| 前端 | 🌳 按钮进工具栏（有项目才显示）。`EventTreePanel`：portal overlay + 图形化画布——**主轴恒第 0 列竖排不中断**，**章节集合卡**（章节级简述 + 事件数 + stale ⚠ + ▾折叠 + ♻️ 重构本章）占据 column 0 各章段首；**推演链横向展开**：虚构子节点一律「父行右移一列」（`placeSubtree` 中 childCol = col+1、yRequest = 父行 y），链沿行向右读，兄弟分支/分叉靠 `columnBottom` 列高水位自动落到下一个空行——平面空间横向利用，长链不再竖成一柱；SVG 连线（主轴实线/虚构虚线/跨折叠段**愈合边**虚线）+ wheel 缩放 + 背景拖拽平移 + 缩放控制条；**折叠**：章节卡 ▸/▾（收起该章全部事件与其上的分支，卡片保留、空间回收、主轴以合成边跨接）+ 有子节点的节点 ▸/▾ chip（收起子树、显示 `+N` 隐藏数）；**导航小地图**（画布左下 176×120 SVG：章节条/写节点/虚构点三色缩略 + 当前视口框，点击/拖动居中跳转，ResizeObserver 跟随画布尺寸）；**stale 通知条**（锚点未对齐 + 每章一键 ♻️）；**多选**（Ctrl/⌘+点击、批量删虚构节点）；删除标签按形态区分（分支根「删整条分支」/中段「含下游」）；抽屉显示锚点原文+区间；底部窗格双 tab：🖥 监控台 / 🗂 运行记录（一键恢复）。折叠状态为面板会话态，重开面板重置 |
| 手动增删 | **POST /api/event-tree/node** 手动加虚构节点：written 父 → 按分支根创建（`next_branch_label` 自动「分支N」+ `origin_chapter_index` 记录来源章供重构重挂），fictional 父 → 直接续链（与 speculate append 同语义）；空标题/父缺失 400/404。抽屉「➕ 手动添加后续事件」区（标题必填禁用态、摘要可选），成功后选中新节点；删除沿用既有批量 DELETE。**实测钉子：`add_node` 恒写入 `origin_chapter_index` 键（值为 null），断言链上节点要用「is None」而不是「not in」** |
| 分支改名换色 | 节点新增 `color` 字段：固定 8 色调色板 `rose/peach/yellow/green/teal/blue/mauve/pink`（后端 `NODE_COLORS` 白名单校验、written 拒绝），显示**就近继承**——沿 parent 上溯取最近有色祖先（含自身、防御 64 层环），分支根染色即整条分支染色；节点 div 与虚构边挂 `data-color`，hex 只活在 CSS（`[data-theme]` 两套 `--et-c-*`）。PATCH /node 扩为**部分更新**（title/summary/branch_label/color 全可选、`""`=清空，store 层 `update_node_fields`）：分支根的标签输入随「保存」一起 PATCH（截 24 字），色板点击即 PATCH（一次点击一个 color-only 请求）。重构/恢复只改虚构节点 parent_id 不重建 → color/draft 天然存活（已核实） |
| 节点拖拽 | 纯前端：布局工具新增 `applyDragOverrides(layout, nodes, overrides)`（可单测导出）——覆盖点钉绝对位置、**可见后代刚性跟随**、遇另一个覆盖子孙即停（覆盖按 id 升序处理=父先于子），重算 bounds；交互上位移 >4px 才算拖拽（子像素点击仍是选中）、`setPointerCapture` 跟手（jsdom 缺失/抛错需 try-catch 兜底）、pointerup 紧随的 click 被 `suppressClickRef` 吞掉（防拖完误选）；缩放条新增 ⤾ 重置布局。覆盖是面板会话态：重开面板、树 reload（done 帧→reload）即复位 |
| 推演方向 | `SpeculateRequest.direction`（≤200 字，pydantic 校验）：strip 非空时以「# 推演方向（作者要求，事件走向必须遵循）」独立块注入 user 上下文（虚构分支路径之后、收尾指令之前）；抽屉推演区新增方向输入（placeholder 给示例）；方向随推演进运行记录（payload `direction` + meta 行「方向: …」），流式时监控台 meta 再显一行 |
| 推演草稿 | `draft`/`draft_chars`（100–3000，默认 500）开启**第二段 LLM 调用**：原 speculate 上下文 + 「# 本次推演的事件（按顺序作为情节节拍）」行列表 → 新 prompt `event_speculate_draft`（中英，占位 `{origin}`/`{chars}`）→ 正文落**首个新建节点**的 `draft` 字段（`MAX_DRAFT=6000` 尾截）。流式 delta 走 `draft_token` 帧，监控台合并进带「📜 草稿」标头的独立条目（`MonitorEntry.label` 字段）；**草稿失败不毁事件**——流式 `draft_error` 帧 / 非流式 `draft_error` 字段带回原因，事件照常保存+落记录（回归钉死）；非流式 result 带 `draft`。抽屉有草稿的虚构节点显示 📜 草稿区（pre-wrap + 复制按钮）；推演记录 restore 回填 draft 到首个重建节点；顺带修正 `event_speculate` 措辞（原文而非事件线）与实际发送内容对齐 |
| 草稿三升级 | **字数放开**：`draft_chars` 上限 3000→20000（前端滑杆同步），不足走 **draft_continue 续写循环**（对齐 generate_service：最多 5 轮、去空格口径 `>=target` 即停、拼接式 `user+全文+"---\n继续："`；**续写轮失败/空轮不弃稿**——保留已累积部分跳出，首轮失败仍 `draft_error`；流式续写轮的 `\n\n` 分隔帧**惰性发射**——轮首不出声、首个字到达才发，空轮零帧）。**草稿落草稿箱**：`_save_draft_file` 写 `<project>/_续写草稿/推演_{起点标题安全化}_{ts}.md`（裸正文对齐草稿箱惯例、`_1` 冲突后缀），节点存 `draft`（≤400 预览，`MAX_DRAFT=6000`→`DRAFT_EXCERPT_MAX=400`）+ `draft_file`（绝对路径）；文件写失败降级 `draft_error`；记录载荷仍存全文，**restore 重建草稿箱文件并链接**（旧内联记录同样走这条路）。**节点放大**：双击/⛶ chip（hover 显现，双 stopPropagation）→ 面板内居中大窗（kind+分支标签/标题/锚点/摘要/草稿预览），遮罩点击或 Esc 关闭——**Esc 分层**：capture 处理器经 `zoomRef` 先查放大层，开着只关 zoom、再按才关面板。**草稿查看/跳转**：抽屉草稿区升级为 查看全文（`drafts.ts.readDraft` 取全文 → zoom 草稿模式）/ 跳转到文件（FileInfo 适配 `{name, stem, path, index:0}` → `onOpenFile` 进编辑器 + 关面板）/ 复制（有文件先取全文）/ 文件名 meta 行；新 prop `onOpenFile` 由 App 传 `handleFileSelect`（dirty 自动保存内置） |
| 布局四轮 | **章节列/事件列分列**：章卡独占 col 0（章节列），主轴事件 col 1（x=`GAP_X`），虚构分支 col≥2——**卡不再占轴空间**（去掉每章头的 `CHAPTER_H+CHAPTER_GAP` 空档），主轴读成一条连续线；卡的 y 与章首事件同行对齐，**cardBottom 高水位**单独堆叠连续折叠章的卡（折叠章的事件推不动轴，靠它防止卡重叠）；孤儿兜底列 0→1。**☰ 左侧文字导航**：头部 ☰ 开关 `navOpen`，`.nf-et-nav` aside 列出章卡（章号/文件名/事件数/⚠stale/▸已折叠徽标），点击 `jumpToChapter`：目标章折叠则先展开（卡 y 对自身章展开不变，可直接用当前布局坐标）→ 按卡中心用 minimapJump 同款公式居中视口。**折叠对齐修复**：分列首版折叠章后，下一章事件曾重置到顶端（卡被 cardBottom 下推但轴没跟）——分节开始时 `axisY = max(axisY, cardY)` 让事件随卡下移（实机：折叠第 1 章后第 2 章卡与首事件同为 y=243）。**头部按钮左置**：主操作（编织/重构/清空）移入 `.nf-et-header-left`（标题旁，工具栏直觉），右侧 `.nf-et-actions` 只留视图开关（☰🖥🗂✕）与关闭。**🔒 口令锁**：全部重构/清空的两步确认升级为 type-to-confirm 锁窗（GitHub 删库同款）——点击只弹锁（`lockModal`+`lockInput`），显示警示文案与口令挑战（重构=「全部重构」/清空=「清空事件树」，i18n `lockPhrase*`），**逐字输入（trim 容错）才解锁**「确认执行」红色按钮，Enter 可提交；Esc/遮罩/取消关闭（Esc 分层：锁窗 > zoom > 面板，`lockRef` 先于 `zoomRef`）；重构/清空执行逻辑原样保留，per-chapter ♻️ 与删除的两步确认不变 |
| 测试 | 后端 419 → 510（store 15；service 44：增量契约、先拆后换、重构重挂、推演、空输出加固、payload 双形态、简述落库、锚点定位/未命中/单调前进/编织落锚点、推演上下文=锚点前原文/远章退化简述/虚构起点保留分支路径、编织记录写入+恢复/推演记录恢复/起点已删报错/双子文件夹/路径穿越拒绝；stream 12；router 15：批量删除+记录端点）；前端 161 → 194（`eventTreeLayout.test.ts` 15：主轴/章节卡/**横向链同行右移**/**兄弟分支换行**/**分叉落下一行再横向**/**折叠章保卡藏事件+空间回收+愈合边**/**折叠首章无愈合边**/**折叠节点藏子树**/**跨章分支不受折叠影响**/边界/孤儿兜底；`EventTreePanel.test.tsx` 18：portal、空态编织、编辑、推演、多选批量删、分支删除标签、锚点展示、stale 通知条、记录恢复、**章节折叠（事件消失卡保留+展开回位）**、**节点折叠（子树消失+▸ +N 计数）**、**小地图（节点点/章节条/视口框计数）**、Esc、监控台；jsdom 无 ResizeObserver → `test/setup.ts` 加 no-op stub）；**二轮 +22/+16 → 532/210**：后端（store 手动加节点/部分更新/颜色白名单/written 拒绝、router POST /node 各形态+404+空标题 400、PATCH color-only 保原文、direction 入上下文、draft 二段落首节点/失败保事件/默认单段不烧调用、restore 回填草稿、stream draft_token 帧序列/draft_error 帧后仍 done；prompt 键集测试补 `event_speculate_draft`）；前端（`applyDragOverrides` 4 例：后代刚性跟随/子孙覆盖接管绝对值/越界扩 bounds/未知 id 忽略+空覆盖原样返回；面板 12 例：添加节点 POST+空标题禁用、分支标签改名 PATCH、色板 color-only PATCH、**data-color 继承染色（自身/后代/边）**、拖拽位移+后代跟随+点击抑制、<4px 仍是点击、⤾ 重置、推演 body 带 direction/draft/draft_chars、📜 条目合并、draft_error 不毁 done、草稿展示+复制；**坑：面板测试不渲染 App 的 Toast → 别断言 toast 文案；拖后点击抑制要先 flush setTimeout 再点**）；**三轮 +7/+5 → 539/223**：后端（续写循环达标即停+空轮不追加、草稿箱落盘命名安全化+`_1` 冲突、长文预览 ≤400+全文落盘、restore 重建草稿文件、draft_chars 25000 拒绝/15000 接受、stream 续写帧序列含分隔帧）；前端（滑杆 max=20000、草稿箱 meta 行、**查看全文 zoom+Esc 分层（第一个 Esc 只关 zoom）**、跳转 FileInfo 适配+面板关闭、复制取全文、双击/⛶ 放大层+遮罩关闭；**测试坑：两段式 mock 必须区分续写轮（user 尾部 `继续：`），否则短文会被循环追加**）；**四轮 +0/+8 → 前端 231**（布局 19→20：断言机械更新——轴列 `GAP_X`/卡列对齐/虚构列整体右移一列/折叠卡 cardBottom 堆叠新例/bounds 去章头项；面板 +2：导航开关与列表、跳转展开折叠章+视口 transform 变化、**折叠对齐回归（下一章事件 y == 章卡 y）**、头部按钮左置分组断言、**口令锁 3 例（错误口令不解锁/Enter 提交/Esc 分层）**） |
| 已知取舍 | 画布布局：章卡列（col 0）+ 主轴列（col 1）+ 推演链横向右展（非自由 mind-map）；小地图/节点手动增删/分支改名换色/节点拖拽/推演方向/推演草稿/左侧文字导航均已落地；speculate 上下文只含锚点**前**原文+设定（锚后原文不进，成本友好）；拖拽位置与推演方向是会话态（重开面板复位），颜色随树持久化，**草稿全文在草稿箱文件**（树只存 ≤400 预览+文件链接）；拖拽无碰撞回避（可叠放，⤾ 可复位）；节点文本上限 title 60 / summary 400 字符 |

### 预测栏右侧停靠（📐 提示卡迁出写作区）（2026-11-29，随 beta-0.3.14 发版）

| 项 | 说明 |
|----|------|
| 需求 | docked 提示卡原内联在 textarea 上方（`.nf-editor` 内、`max-height:280px` + 横向全宽），出现时直接压扁写作区高度——迁到**编辑器右侧独立栏**，分隔条可拖宽 |
| 结构 | 新组件 `HintDock`（divider + aside）进 `.nf-workspace` flex row、位于 `.nf-editor` 之后；HintCard/GuideCard 的条件渲染移出 `.nf-editor` 包进壳里。卡片关闭/Esc 后壳整体卸载，写作区自动恢复全宽（不设折叠钮——「不用即消失」） |
| 拖宽 | 新 hook `useHintDock`：localStorage `nextframe-hint-dock`（JSON `{width}`，命名对齐 `nextframe-hint-float` 族）；DEFAULT 400 / MIN 280 / MAX 720，**加载与拖拽都钳在半视口内**（窄窗保护）；window 级 pointer 拖拽照抄 `useFloatWindow` 模式，`preventDefault` 防抢编辑器焦点；往左拖=变宽 |
| 悬浮协同 | **`useFloatWindow` 提升到 App 作唯一真源**（导出 `FloatWindowApi` 类型），经 `float` prop 下传 HintCard/GuideCard（卡内 hook 保留作独立渲染兜底——**hook 恒调用，绝不写 `prop ?? useHook()` 条件调用**）。`float.floating` 时壳不渲染：悬浮窗照旧拖动/缩放，编辑器恢复全宽。首轮实机冒烟踩的坑：壳不知道卡片已悬浮，悬浮后空壳仍占 500px 列 |
| CSS | `.nf-hint-dock`（列容器 + border-left）/ `.nf-hint-dock-divider`（5px、col-resize、hover accent 高亮）；docked `.nf-hint-card` 改为撑满停靠栏（去 margin/max-height，flex column，body `flex:1 1 auto` 滚动、chrome 区 flex-shrink:0）；`--float` 形态规则不动 |
| 测试 | 前端 210 → 218（`HintDock.test.tsx` 8 例：默认宽/恢复已存宽/拖宽落盘/拖窄/MIN-MAX 钳制/**半视口加载钳制**/坏 JSON 兜底/非主键忽略）。**坑：jsdom 的 CSS 解析器会丢弃 `min()/vw()` 函数值（`style.width` 变 `''`）——内联宽度一律纯 px 数字，视口封顶放 JS 做；测试用 `Object.defineProperty(window,'innerWidth',…)` stub 视口** |
| 冒烟 | 隔离 `NEXTFRAME_HOME` + 本地 mock LLM（SSE 流式）：预测流式渲染进右侧栏、编辑器 806px 全高、拖分隔条 +100px 精准、刷新后宽度保持、⧉/⇲ 往返正常且悬浮时壳消失、关闭后编辑器全宽。**坑：attach 全局热键开着时，IAB 不在系统前台则 F2 被钩子吞掉——自动化冒烟用合成 `KeyboardEvent` 触发应用快捷键** |
| 已知取舍 | 预测期间右侧栏占宽度（编辑器变窄是特性本身，可拖窄到 280）；GuideCard 同壳同宽；DraftMonitor 是独立模态不涉及；HintCard.test 直接渲染卡片不经壳，其 docked 断言不受影响 |

### beta-0.3.15：事件树画布四轮 + UI 设计 token 翻新（2026-12-05）

| 项 | 说明 |
|----|------|
| 🌳 事件树画布四轮 | 章节卡独立成列（col 0 章节列 / col 1 主轴列，主轴连续不断档）+ ☰ 左侧文字导航（点击跳转、折叠章自动展开、视口居中）+ 🔒 口令锁（type-to-confirm，Esc 分层 锁窗 > zoom > 面板）+ 折叠对齐修复 + 头部按钮左置。细节见「事件树模块」专节「布局四轮」行 |
| 💄 UI 设计 token 翻新 | 全站视觉从硬编码迁到 `--nf-*` token：圆角/阴影/光晕/渐变/动效档位化 + 弹窗基座收编 + 按钮渐变化 + `.nf-seg` 分段控件统一。详见下方「UI 设计 token 体系翻新」专节 |
| 测试 | 后端 539 例（零改动）、前端 223 → 231（事件树四轮 +8）；`tsc -b` 0 错误 |
| 冒烟 | 已通过：隔离 `NEXTFRAME_HOME` + `NEXTFRAME_PORT=8150`（本机 8001 被一个手动起的 dev 后端占用，冒烟改走独立端口）启动 exe → `/api/health` 报 `0.3.15-beta`、`frozen=true`、根目录正确；`logs/`+`projects/` 播种；taskkill 后端口释放、隔离目录删除干净。前端 dist 含 `beta-0.3.15` 标记与 `nf-seg`/`--nf-radius-xl` 资源；PyInstaller 日志确认 `Copying icon to EXE` |

### UI 设计 token 体系翻新（💄 大胆翻新 · 2026-12-05）

| 项 | 说明 |
|----|------|
| token 层 | `index.css` 深浅双主题各一套：圆角 `--nf-radius-xs/sm/md/lg/xl/full`（6/8/12/16/20/999px）、阴影 `--nf-shadow-sm/md/lg`、彩色光晕 `--nf-glow-accent/green/red/yellow`、渐变 `--nf-gradient-accent/green/red`、动效 `--nf-ease`（cubic-bezier(0.22,1,0.36,1)）+ `--nf-dur-fast/base/slow`（0.15/0.25/0.4s）、字体 `--nf-font-ui/serif/mono`、字阶 `--nf-fs-xs~xl`、z 阶梯 `--nf-z-hint/modal/float/settings/setup/workspace/monitor/toast/top`。**顺手修复 `--nf-text-primary/secondary` 被引用 13 处但从未定义**（一直静默失效） |
| 全局基建 | 滚动条 5px→8px 圆角药丸（透明 border + `background-clip: padding-box` 内嵌观感）+ Firefox `scrollbar-width/color` 兜底；`:focus-visible` 保持 accent outline（去掉强制 4px 圆角 hack——现代浏览器 outline 自动跟随元素圆角）；`::selection` accent 半透明；`.nf-app` 背景在原线性渐变上叠两团极淡 accent 径向光斑（`--nf-app-bg`，透明度 ≤7% 的 mesh 感） |
| 弹窗基座收编 | index.css 一处定义：**10 类遮罩**（`.nf-modal-overlay` / `.nf-settings-overlay` / `.nf-setup-overlay` / `.nf-setup-confirm-overlay` / `.nf-hist-overlay` / `.nf-draft-overlay` / `.nf-monitor-overlay` / `.nf-et-overlay` / `.nf-et-zoom-overlay` / `.nf-et-lock-overlay`：fixed + blur(6px) + fade-in `both`）与 **11 类面板壳**（`.nf-modal` 等：surface/border/16px/shadow-lg/scale-in `both`）；z-index 与布局参数仍留各组件。此前 Settings/History/WritingSetup/Draft/EventTree 面板均无入场动画，现统一获得 scale-in；**类名零变更**，测试无感知。坑：WritingSetupPanel 的壳类是 `.nf-setup-panel` 不是 `.nf-setup`（首版选择器写错，靠读源码修正） |
| 按钮体系 | `.nf-btn` 族从 ConfirmModal.css 提升到 index.css：统一 hover `translateY(-1px)`、active `scale(0.98)`、disabled 兜底；confirm=绿渐变+光晕、primary=accent 渐变、**新增 danger=红渐变**（口令锁确认/退出按钮可用）；cancel 带 border 的 surface 态 |
| 分段控件 | 新增共享 `.nf-seg`（8px 圆角、激活段 accent 渐变、hover surface）；**SettingsPanel 5 处 + QuickParams 2 处共 13 个内联 `borderRadius: '4px 0 0 4px'` 手搓分段全部迁入**（TSX 同步删内联样式与 `nf-mode-btn` 依赖）；AttachQuickPanel 的 `.nf-aq-seg` 同规则对齐渐变 |
| 组件打磨 | 侧栏列表项药丸化（list 内缩 8px、item 8px 圆角 + 渐变高亮 + 光晕，active 文字白）；事件树节点/章节卡 hover 浮起（shadow-md）、选中环带阴影、锁定输入框红光环；工具栏模式切换激活态渐变化；编辑器工具按钮 8px 圆角 + 浮起；输入框/文本域聚焦光环（`0 0 0 2px var(--nf-accent-glow)`）；设置面板关闭按钮 hover 旋转 90°；toast 14px 圆角 + 缩放入场；usage 徽章药丸化 + tabular-nums；散落的 font-family（JetBrains Mono/Noto Serif）全部归入 token |
| main.tsx | 错误边界硬编码色（`#0d0d1a/#181830/#7c9ff5/#f07080/#606080`）→ `var(--nf-*)`，错误面板同样吃主题与圆角 |
| 冒烟 | dev 双主题浏览器实测（截图逐面）：浅/深两主题下 mesh 背景、渐变按钮、药丸侧栏、毛玻璃弹窗、`.nf-seg` 分段、圆角滚动条、事件树面板暗色壳层全部确认 |
| 已知取舍 | 字体仍系统栈（不引 webfont，保持零网络依赖与包体）；`backdrop-filter` 毛玻璃低配机有 GPU 开销；docked 预测卡保持方形贴合停靠栏（圆角只给悬浮形态）；UI 打磨与事件树四轮 WIP 曾在同工作区叠加，已按文件拆成两个 commit（`e02536e` 四轮 / `156f853` UI 翻新），EventTreePanel.css 归入前者并在 body 注明 |

### beta-0.3.14：事件树 + 预测栏右侧停靠（2026-11-29）

| 项 | 说明 |
|----|------|
| 🌳 事件树 | 整模块首发：章节编织事件主轴（增量契约/先拆后换/锚点）+ 虚构分支推演（原文上下文/方向控制/多轮续写草稿）+ 图形化画布（横向链/折叠/小地图/拖拽/改名换色/放大）+ SSE 监控台 + 运行记录恢复 + 草稿落草稿箱。全链路细节见「事件树模块」专节 |
| 📐 预测栏右侧停靠 | 提示卡/指导卡停靠形态迁到编辑器右侧栏，分隔条拖宽（280–720、半视口钳制、持久化），悬浮态壳自动隐藏——写作区高度不再被预测压缩。细节见「预测栏右侧停靠」专节 |
| 🔒 SSL 信任链修复 | 出站 httpx 统一 `build_ssl_context()`（certifi + `NEXTFRAME_CA_BUNDLE`/`SSL_CERT_FILE` 附加包），代理环境不再 `CERTIFICATE_VERIFY_FAILED`；关键约定 #27 |
| 测试 | 后端 468 → 539（事件树 store/service/router/stream + prompt 键集 + ssl_context）、前端 161 → 223（事件树面板/布局/HintDock）；`tsc -b` 0 错误 |
| 冒烟 | 已通过：隔离 `NEXTFRAME_HOME` 启动 exe → `/api/health` 报 `0.3.14-beta`、`frozen=true`、根目录正确；`logs/`+`projects/` 播种；taskkill 后端口释放、隔离目录删除干净。前端 dist 含 `beta-0.3.14` 标记与 `draft_file`/`事件树`/`nf-hint-dock` 资源；PyInstaller 日志确认 `Copying icon to EXE` |

| 项 | 说明 |
|----|------|
| 现象 | 在 Obsidian 用挂载运行、上下文=「光标前文字」按 F2，预测只对上**当前段落**，而非光标前全部前文 |
| 根因 | 三层叠加：① Obsidian（和 VS Code）**空选区 Ctrl+C 会复制整行**（markdown 一段=一行），普通探测把行拷贝当成了真实选区；② collapse-diff 拦不住——光标在**段落末尾**（写作常态位）时，折叠探测的 Right 键在 CodeMirror 里跨到下一行行首，两次复制不同 → 误判「真实选区」并早退；③ 早退还跳过 Left 补偿，光标漂到下一行行首。光标在行中时反而正常（判为垃圾 → 正确回退），所以只在行末发作 |
| 修复 | `capture.py` 重构光标路径：**裸探测先行**（`_plain_copy`：哨兵+Ctrl+C，不发任何移动按键，光标/选区纹丝不动）→ **前文抓取**（`Ctrl+Shift+Home` 会把现有选区扩展到文首，折叠恰好落回原光标位）→ **判真伪**：探测文本以前文的最后一行（末个换行后的尾巴）为前缀 ⇒ 是行拷贝垃圾 ⇒ 用前文；否则是真实划线 ⇒ 用划线。误判边缘情形（划线恰从该行行首开始）延续点相同，语义无害 |
| 关键约束 | 裸探测**绝不能发 collapse 类按键**：先抓前文会消费掉用户划线（划线优先失效），带 collapse-diff 的探测会漂移光标污染前文。泛型 `capture_selection` 的 collapse-diff **保持原样**（选中/全文模式仍走它）——其早退 break 对真实选区是「落回右端点」的正确行为，不加盲 Left 补偿（会把真实选区光标推偏 1 字） |
| 测试 | 后端 405 → 415 例（`TestCursorModeJunk` 5 例回归：行末/行中行拷贝取全前文、真实划线仍胜出、普通应用无拷贝直取前文、文首前文不可用时保持旧行为）；FakeBackend 新增 `copied_when_selected`（选区成立后 Ctrl+C 的返回值），默认 None 不影响既有用例 |
| 遗留 | ~~attach 独立的 4000 字截断（`worker.MAX_CONTEXT_CHARS`）~~ **已销账（见「其三」）：改为 `attach_context_chars` 配置项，默认 0 = 全发** |

### beta-0.3.10 其二：提示卡 token 用量显示（2026-11-04）

| 项 | 说明 |
|----|------|
| 需求 | 提示框显示每次预测的 **输入 / 输出 / 缓存命中** token 消耗；范围=站内 HintCard/GuideCard + 挂载悬浮卡 |
| 根点 | `llm_client._extract_usage` 3 元组 → 5 元组（total/hit/miss/prompt/completion）；`LLMChunk` / `LLMResponse` 加 `prompt_tokens / completion_tokens / total_tokens`。**缓存字段跨厂商归一化**：DeepSeek 读 `prompt_cache_hit_tokens/miss`，OpenAI 系读 `prompt_tokens_details.cached_tokens` 且 miss=`prompt−hit` 推导 |
| 请求 | 流式 payload 加 `stream_options: {"include_usage": true}`（OpenAI 标准；DeepSeek 本就返回 usage 不受影响，Ollama/Groq 接受）——没有它 OpenAI 系流式拿不到任何 usage |
| SSE | `_forward_chunks` 终帧按条件展开追加 `prompt_tokens / completion_tokens / tokens_used`（草稿流共用免费获得）；非流式 `HintResponse`（pydantic + shared TS）加同名字段，`hint_service` → `hint_router` 4 处透传 |
| 站内卡 | `stream.ts` 的 `onDone` 尾部 `(cacheHit, cacheMiss)` 两个位置参数收敛为单个 `usage?: HintUsage` 对象；hook 两个 state 合并为 `hintUsage`；原 `🗄️ 缓存命中` 行升级为 `📊 输入 1,234 · 输出 56 · 缓存命中 89%（1,100/1,234）`（i18n 键 `hintCard.usageInput/usageOutput/usageCache/usageTitle`，旧 `cache` 键删除；CSS 类 `.nf-hint-cache` → `.nf-hint-usage`） |
| 挂载卡 | `worker._stream` 不再丢弃终帧 usage（返回 4 元组），两处 `done` 事件带 `usage`；`overlay._Card` 新增 `_show_usage`：`↑输入 ↓输出 ⚡命中率%` 追加到页脚（saved 消息之后，保留原色；空页脚单独显示 faint） |
| 测试 | 后端 +3（OpenAI 归一化、流式 prompt/completion + stream_options 断言、attach done 事件携带 usage）；前端 +2（用量行渲染/无 usage 不渲染，测试内引入真实 i18n 资源——`t()` 无资源时回显键名且丢插值，断言必须用翻译后文案） |
| 边界 | provider 不给 usage 时全部为 0、卡片不显示该行（条件渲染兜底）；不做本地 tiktoken 估算回退；提示记录 markdown 模板不加 token 字段（历史面板解析器不动）；草稿监视器 UI 暂不加显示 |

### beta-0.3.11 其三：attach 上下文上限配置化（2026-11-06）

| 项 | 说明 |
|----|------|
| 需求 | 「其一」修好抓取后，发送前仍有硬编码 4000 字尾切（原 `worker.MAX_CONTEXT_CHARS`）——做成配置项，与 web 端策略对齐 |
| 字段 | `attach_context_chars`：`ConfigData` 加字段（默认 **0 = 不限制，发送抓到的全部前文**，镜像 web 端 `hintContextLimit` 默认；>0 时尾切保留离光标最近的 N 字；校验 `ge=0, le=1000000`）→ `config_service.NON_LLM_FIELDS` 持久化 → worker `_pipeline` 每次触发读 `cfg.attach_context_chars`（天然热生效，无需 worker 链路） |
| UI | 设置面板挂载区「复制延迟」下方新增滑杆（0–20000、步进 500，镜像 web 端 hintContextLimit 样式），0 显示「全部前文」；i18n 中英文齐备（`settings.attachContextChars/attachContextAll/attachContextCharsDesc`）；设置面板走整份 PUT，新字段经 `...attach` 自动上送 |
| 注意 | **升级行为变化**：老配置无此字段 → 默认 0 → attach 预测从「切尾 4000」变为「全发」。长文档会多花 token，介意就手动把滑杆拉回去 |
| 测试 | 后端 418 → 419（删 1 钉死旧行为的 `test_context_trimmed_to_last_4000_chars`，加 2：cap>0 尾切、0=全发 5000 字不被切；`test_attach_config` 补默认值/持久化/校验边界断言）；前端 134 全绿 + `tsc -b` 0 错误（shared ConfigData 同步加字段并重建 dist） |
| 范围 | 快捷面板（状态栏 🪝）保持精简不加此项，完整调整走设置面板；`context[-200:]` 记录摘要截取不变（与发送无关） |

### beta-0.3.12：落子无悔模式（⚫ 正文只进不退）+ 小悔不是悔 + 告诫语

| 项 | 说明 |
|----|------|
| 需求 | 开启后编辑器拦截删除，只允许往后写；关闭必须点确认弹窗——用摩擦对抗「反复删改导致文章难产」。其二追加「小悔不是悔」：可调的删除额度，额度内放行、超额拦截 |
| 拦截范围（严格档 quota=0） | ① keydown：Backspace / Delete（含选区删除）、**选中文字后输入覆盖**（printable key × 非空选区）；Ctrl/Cmd+Z 撤销**放行**（尺寸在 keydown 时不可知，交给 onChange 兜底层按真实缩水计量扣账）；② 剪贴板：cut 有选区才拦（空选区 cut 是 no-op 放行）、paste 仅拦「覆盖选区」（纯插入粘贴放行）、drop 一律拦；③ onChange 兜底：真实删除量 = `max(事件层预估 credit, 文本净缩水)`，超出剩余额度即还原 DOM（`el.value = editorText` + rAF 恢复光标）并拦截——覆盖浏览器菜单撤销、Ctrl+Backspace 删整词（估 1 实删 N）等漏网路径 |
| IME 安全 | 合成期（`isComposing` / keyCode 229 / composition 闩锁）全部放行，拼音中转自由增减；compositionend 后给 1 个事件宽限（Safari 先 end 后 input 的顺序），宽限事件无条件接受。已知取舍：在已有选区上开始 IME 合成，提交时会替换该选区 |
| 状态与持久化 | 新配置 `noRegretMode: boolean`（默认 false），走**按项目 localStorage** 链路（`hintContextLimit` 同款）：`projectStore.ts`（ProjectConfig/DEFAULT_PROJECT/normalize）→ AppContext `AppSettings`/`DEFAULT_SETTINGS` → App.tsx 按项目加载 effect → SettingsPanel `handleSave`/`handleProjectJump`。EditorTools 开关**立即持久化**（saveProjectConfig），不等「保存」 |
| 开关交互 | 入口两处：① 编辑器工具条 ⚪/⚫ 按钮（EditorTools，激活态 accent 描边 `.nf-editor-tool-btn-on`）；② 设置面板项目区开关（showConfirm 下方）。**开启即时生效**；**关闭两个入口都必须过确认弹窗**（防止绕过摩擦）：EditorTools 点击 → App.tsx `noRegretConfirmOpen`；设置面板取消勾选 → `noRegretConfirmOpen`，两条路都挂 `NoRegretModal`（仿 ContextLimitModal 受控组件形状 + ConfirmModal.css 样式，点击遮罩=取消） |
| 反馈 | 额度内放行的删除弹「⚫ 小悔不是悔 · 本次删 N 字，还剩 M 字」；超额拦截弹「额度不足：本次需删 X 字，只剩 Y 字」（quota=0 时退回旧的计数 toast「第 N 次删除已被拦下」）；开启/关闭各有一条状态 toast。拦截 toast 均 2s 自动清除 |
| 实现 | 新 hook `frontend/src/hooks/useNoRegret.ts`（三层拦截 + refs：enabled/账本 remaining+budget/credit 预估/合成闩锁，textarea handlers 整包返回 `{...noRegret}` 展开，关闭时全 no-op 不干扰原行为）；新组件 `frontend/src/components/NoRegretModal.tsx`；App.tsx 的 textarea `onChange` 换为 hook 的 `handleChange`（包住 `editor.handleEditorChange`）。**程序化写入不受影响**：文件加载/新建/AI 插入都走 `setEditorText`，不经过这些 handler |
| 测试 | 前端 134 → 155：`useNoRegret.test.tsx` 17 例（严格档 9：Backspace/Delete 拦、撤销放行+兜底计量、选区覆盖拦、IME keydown 放行、cut/paste-over/drop 拦 + no-op cut/插入 paste 放行、onChange 兜底还原、合成期缩水放行 + 宽限恢复、关闭时零干扰；额度档 8：额度内放行+扣账+余量 toast、超额还原+exhausted toast、type-over 净增长按选区大小计费、超额 type-over/cut 拦、撤销按真实缩水扣账、重开模式账本重置）；`NoRegretModal.test.tsx` 4 例；projectStore round-trip/默认值断言。测试基建注意：`vi.spyOn(evt, 'preventDefault')` 返回的是 mock 函数本身（断言 `toHaveBeenCalled` 直接用返回值）；jsdom 的 change 事件无 `isComposing`（读取须 `=== true` 容错）；测「账本重置」要用「未重置会拦/重置后放行」的可观察差异，别用插入冒充删除 |
| 后端 | 零改动（纯前端功能，配置存 localStorage 不进 config.json） |

#### 其二：小悔不是悔（删除额度）

| 项 | 说明 |
|----|------|
| 需求 | 「落子无悔」一刀切太狠——改个错别字都得去关模式。加可调额度：额度内允许少量删除，超出恢复拦截，兼顾纠错与防难产 |
| 字段 | `noRegretQuota: number`（默认 **50 字**，0 = 严格拦截），与 `noRegretMode` 同一条按项目 localStorage 链路（projectStore / AppContext / App.tsx 加载 effect / SettingsPanel `handleSave`+`handleProjectJump`），无后端改动 |
| 记账模型 | **事件层只做门卫**：按预估（选区长度，塌陷光标按 1）与剩余额度比较，超额 `preventDefault`，未超额放行并记 credit；**onChange 是权威账本**：`need = max(credit, 文本净缩水)`，≤ 剩余则扣账放行，> 则还原 DOM + exhausted toast。quota=0 时全部预估 ≥1 > 0，自然退化为严格拦截，无需特判分支 |
| 重置时机 | 内存账本不持久化：重新开启模式、调整额度滑杆、重启应用时重置为全额（useEffect `[enabled, quota]`）。防钻空子不是目的，摩擦才是 |
| 额度语义 | 按真实删除字数扣（Ctrl+Backspace 删 6 字词扣 6，type-over 净增长也按被替换的选区大小扣）；撤销（Ctrl+Z）按每次 undo 的实际缩水逐笔计量；IME 合成提交不计费；drop 与设置面板关闭确认不受额度影响 |
| UI | 设置面板项目区「落子无悔」开关下方新增滑杆（0–500、步进 10，镜像 hintContextLimit 样式），0 显示「严格拦截」；i18n 中英文齐备（`settings.noRegretQuota/QuotaOff/QuotaDesc`、`editor.noRegretQuotaLeft/QuotaExhausted`） |

#### 其三：告诫语（厕纸/废稿论 · 随机轮播）

| 项 | 说明 |
|----|------|
| 需求 | 拦截弹窗中告诫作者：现在写的不过是「厕纸」「废稿」，不要浪费时间重复修改——多种句式随机播放，用毒舌代替说教 |
| 文案池 | `editor.admonish0..9` 中英文各 10 句（zh：厕纸论×3、废稿论×3、拖延/砖块/堆出来等变体×4；en 对应意译），语气刻意刺人但落点是「往前写」 |
| 弹窗面 1 · 拦截 toast | 每次拦截（严格档 `noRegretBlocked` 与超额 `noRegretQuotaExhausted` 都算）主文案下追加**告诫语副行**：`SET_TOAST` payload 加可选 `admonishKey`，`Toast.tsx` 渲染 `.nf-toast-admonish`（小一号、82% 透明度、随主题）。随机选取**避免连续重复**（`pickAdmonish(lastAdmonishRef)` 命中上次索引时重掷）；额度内放行的 `quotaLeft` toast 不带告诫语（那是合法操作，不骂） |
| 弹窗面 2 · 关闭确认弹窗 | `NoRegretModal` 正文下新增斜体告诫语行，每次打开重新抽（`useEffect [open]` 重掷）——在「最想悔棋」的时刻加一道劝 |
| 类型改动 | `AppContext` toast payload：`{ key, values?, admonishKey? }`（向后兼容，`Toast.tsx` 条件渲染） |
| 测试 | 前端 155 → 157：告诫语轮换（连续两次拦截 admonishKey 必不同）、modal 告诫行渲染（desc span ×2）；既有 toast 断言改 `toMatchObject` + `admonishKey` 池模式校验 |

### beta-0.3.13：快捷面板补齐 + 设置面板 PATCH 化 + 聚焦刷新（0.3.13 清账）

| 项 | 说明 |
|----|------|
| 需求 | 清掉「下一步」清单的前三笔 attach 一致性欠账 + exe 图标：① 快捷面板缺预测字数与保存目标提示；② 设置面板整份 `PUT` 会在面板开着期间覆盖别处改动；③ 🪝 状态 15s 轮询滞后且烧请求 |
| 快捷面板 · 预测字数 | 新增 `attach_word_count` 滑杆（20–500、步进 10，与服务端校验一致），复用悬浮球大小的 **draft 模式**：拖动只改 `wordDraft`，pointerUp / 方向键 / blur 才提交一次 PATCH（`clampWordCount` 模块级助手，防 fixture 缺字段 NaN）；i18n 沿用 `settings.attachWordCount`（提示字数 / Hint length）+ 新键 `attachQuick.wordUnit`（字 / chars） |
| 快捷面板 · 保存目标提示 | 字数滑杆下的被动提示行 `📝`：`attach_save_folder` 非空显示「预测记录将保存到「<项目名>」的 _提示记录/」（取 basename），为空显示「未指定保存项目 · 预测暂存废纸篓（历史面板 🗑 可回溯）」；新键 `attachQuick.saveTargetOn/saveTargetOff`，纯提示不改配置 |
| 「完整设置 →」定位 | `AttachQuickPanel.onOpenFullSettings` 签名扩为 `(section?: 'attach') => void`；StatusBar props 同步扩为 `(section?: 'attach') => void`（**⚙️ 按钮的 `onClick` 必须包箭头函数**，否则 MouseEvent 会当 section 传下去）；App.tsx 新增 `settingsFocus` state → `SettingsPanel` 新 prop `focusSection`；挂载区 div 挂 `id="nf-settings-attach"`，打开后延迟 60ms（等首帧布局）`scrollIntoView({block:'start'})` + `.nf-setting-section-focus` 类闪烁 2s（`@keyframes nf-section-flash` accent 描边，JS 定时移除） |
| 设置面板 PATCH | `handleSave` 的 `updateConfig`（PUT）→ `patchConfig`，payload 不变（面板本就发送全部 29 个 ConfigData 字段）。服务端 PATCH 是 merge 语义（`config_router.patch_config` 先 merge 再走 `update_config`，脱敏 `****` key 的保留逻辑不受影响）——长时间开面板时快捷面板/悬浮球的改动不再被整份快照回写 |
| 🪝 聚焦刷新 | StatusBar effect 拆分：健康检查保留 15s 慢轮询（后端存活检测不能只靠聚焦，卡片全屏写作时也需要）；attach 状态从轮询移除，改为 `window.focus` + `document.visibilitychange`（`visibilityState === 'hidden'` 时跳过）时刷新 + 快捷面板 `onChanged` 回调。悬浮球在浏览器外切换挂载/图标后，用户切回窗口的瞬间即同步 |
| exe 图标 | `packaging/nextframe.spec` 的 `EXE(...)` 增加 `icon=str(ROOT / "assets" / "fairy" / "fairy-icon.ico")`——发行版 exe 从默认 PyInstaller 图标换为 Fairy（assets/fairy/，粉丝向原创） |
| 工程卫生 | `release/` 删除 0.3.0–0.3.11 全部旧目录与 zip（970 MB → 93 MB，只留 0.3.12 + 新构建）；`.gitignore` 加 `tmp/`（Fairy 之眼调试截图）与 `world_settings/`（用户素材，此前一直挂在 git status） |
| 测试 | 前端 157 → 161（`AttachQuickPanel.test.tsx` +4：字数滑杆一次手势一次 PATCH、saveTargetOn 显示项目名、saveTargetOff 落废纸篓、「完整设置 →」以 `'attach'` 回调）；`renderPanel` 的 `onOpenFullSettings` 改为可断言 mock。后端 419 例无改动全绿 |
| 版本 | `package.json` / `package-lock.json`（顶层与 `packages[""]`）/ `server/main.py` `VERSION` / `StatusBar.tsx` 状态栏文本，四处同步 0.3.13 |

---

## beta-0.3.8：Fairy 之眼真半透明渲染（分层窗口）

| 项 | 说明 |
|----|------|
| 渲染后端 | 新增 `server/attach/render/`（`get_rgba_renderer(pack_id)` 注册表 + `FairyEyeRenderer`）：Pillow 直绘 RGBA，几何/配色/时序全部取自上游源码快照（`fairy-eye-upgrade/refs/upstream/`），不再是 Tk 近似 |
| 分层窗口 | 新增 `server/attach/layered.py::LayeredBallWindow`：`WS_EX_LAYERED|TRANSPARENT|TOPMOST|TOOLWINDOW|NOACTIVATE`，`UpdateLayeredWindow` 推帧；被 Tk 命中窗口 `GWL_HWNDPARENT` 拥有；消息由 Tk mainloop 泵（无需独立消息循环） |
| A1 混合 | Tk 窗口 = 输入层（画不透明命中盘面 `pack.hit_radius`，点击/拖拽/滚轮/菜单/提示全复用）；分层窗口 = 显示层（比命中窗口大 `pad=40` stage 单位，容纳光晕/脉冲溢出，逐帧居中跟随） |
| 配置 | `attach_ball_renderer`（`auto`|`tk`，默认 auto）与 `attach_ball_glow`（0–2×，默认 1×，0 = 无光晕）双配置全链路（`ConfigData` → `NON_LLM_FIELDS` → `worker.start` → `overlay.set_ball` → `_Ball`），热重载；设置面板挂载区新增「图标渲染方式」分段按钮与「光晕强度」滑杆（中英文 i18n） |
| 回退 | 任何创建/推帧/渲染异常 → `_layered_failed` 闩锁 → 本会话自动走 Tk 渲染（0.3.7 观感），切换配置项会重置闩锁；非 Windows / 无 Pillow 天然回退 |
| 接口抽象 | `BallPack` 协议新增可选 `render_rgba(ctx, renderer)` 与 `hit_radius`（文档见 `packs/base.py`）；geo-fish / orbit / fairy 未注册 RGBA 后端，自动走 Tk——日后补 Pillow 实现即可接入分层窗口 |
| 时序对齐 | 眨眼 1.75–3.6 s 随机 + 155–255 ms 时长（原 4.2–7.2 s / 120 ms）；steady 故障 2.3 s 窗口哈希调度（禁止连续跳过 → 间隔恰 2.3/4.6 s，均值同上游 uniform 2.3–4.6）；threads 位移峰值 ±scale/4（feTurbulence 分形噪声典型偏离 ~±0.2，不是理论满幅 ±0.5）；状态切换两段式 0.376 s |
| 小尺寸 | 32–40 px（stage px<44）：无光晕场/脉冲/扫描线；<56 px：无脉冲（与 Tk 分档一致）；分层模式下按「圆盘等效像素」判档，不受 pad 放大影响 |
| 性能 | 2× 超采样：32 px 1.3 ms、96 px 5.7、160 px 14.1、256 px 39 ms/帧（预算 60 ms）；发行包 +7 MB（Pillow） |
| 首轮反馈 | 用户实机反馈两项，当轮修复：① **改尺寸后命中盘面不重画**——Tk canvas resize 保留旧项，输入层的深色命中盘残留旧直径；`_apply_size` 现强制 `_hit_painted=False`，且命中盘半径内收 5%（按压缩放 0.965 不再露边）；换动画包也会重置（不同 `hit_radius`）。② **背景光晕去虚线**——上游发丝线场在暗桌面读作断裂虚线，改为同衰减轮廓的平滑径向渐变（`_HALO_FADE_STOPS`），回归测试断言同半径等 alpha |
| 光晕可调 | 二轮反馈「让光晕可调」：`attach_ball_glow`（0–2×，默认 1×）烘焙进渲染器两个静态光晕层（背景辉光场 + 盘缘光环，构建期 alpha 缩放），渲染器缓存键 `(pack, size, glow)` 变化即重建；脉冲环属动画不受它影响（归 `attach_ball_intensity`）；档位对比图 `fairy-eye-upgrade/refs/visual/glow-levels.png` |
| 脉冲裁切 | 三轮反馈「闪烁时蓝色的外环会消失一部分」：脉冲环扩张到视觉窗口外被硬切成碎弧。修复：扩张上限收敛到窗口内 `cap=(80+pad−4)/52`，环到位后随透明度关键帧就地消散（pad=40 时上限 2.23×，冻结段 ≤13% 透明度不可见；pad=0 与旧 Tk 上限行为一致）；`test_pulse_ring_never_pokes_past_the_window` 用 getbbox 断言整环在窗内 |
| 网格覆盖 | 四轮反馈（用户录屏）：「闪烁时蓝色的外环会消失一部分」真因不是脉冲——threads 的 MESH 网格按裸 160 舞台铺格子，pad=40 的应用画布（−40..200）只有左 2/3 被覆盖，未覆盖区域每次 threads 爆发整体变透明（圆盘右/下整块消失露出背景）；离线抓帧全是 pad=0 所以一直没暴露。修复：网格跨度改为 `_STAGE + 2·pad` 全覆盖；回归 `test_threads_burst_does_not_wipe_the_canvas`（爆发帧不透明像素 ≥ idle 的 90%）。钉子：**凡按舞台尺寸建网格/蒙版的代码必须带 pad** |
| 测试 | 后端 405 例全绿（新增 52：RGBA 渲染器 36 + layered 管道 16，含 alpha 合成回归、回退闩锁、`_use_rgba` 矩阵、调度间隔带、小尺寸分档、光晕径向平滑、glow 缩放/边界/缓存重建、命中盘重画）；前端 121 例 + `tsc -b` 0 错误 |
| 资产 | `fairy-eye-upgrade/refs/visual/`：`rgba-m1-vs-reference.png`（对 resvg 基准并排）、`before-after-0.3.8.png`（0.3.7 Tk vs 0.3.8 八状态）、`glow-levels.png`（0–2× 档位）、`rgba-m1-states.png`/`rgba-m4-states.png`；工具 `tools/capture_rgba_frame.py`（离线抓帧）与 `tools/live_rgba_ball.py`（实机目检） |

## beta-0.3.7：Fairy 之眼默认模组 + 动画参数

| 项 | 说明 |
|----|------|
| 默认模组 | `attach.packs.DEFAULT_PACK_ID = "fairy-eye"`、`ConfigData.attach_ball_pack` 默认 `fairy-eye`、前端 `DEFAULT_ATTACH.attach_ball_pack` 同步；已保存过 `geo-fish` 的老配置不迁移，仍按保存值启动 |
| 动画强度 | 新配置 `attach_ball_intensity`（0.4–1.6，默认 1.0）：`_Ball._tick` 用它同时缩放 `phase` 步进与 `_anim_clock` 增量，呼吸 / 睫毛 / 脉冲 / 故障调度一起变快或变慢（眨眼仍按固定帧数计，不受影响）；Fairy 之眼还用 `PackContext.intensity` 缩放故障抖动与闪白幅度 |
| 故障开关 | 新配置 `attach_ball_glitch`（默认开）：关闭后 Fairy 之眼不再出现 threads / blocks 与状态切换三段故障，呼吸、睫毛、脉冲、眨眼照常；其他模组忽略该字段 |
| 热重载 | 两项都走 `ConfigData` → `worker.start` → `overlay.set_ball` → `_Ball` → `PackContext`，保存后立即生效，无需重启 |
| 设置 UI | 设置面板挂载区新增「动画强度」滑杆（0.4×–1.6×，步进 0.1，显示当前倍率）与「⚡ 显示故障特效」勾选；快捷面板保持精简，可在设置面板调整 |
| 小尺寸简化 | Fairy 之眼在 <56 px 时：巩膜光晕 4 层（原 6）、高光 3 层（原 5）、圆盘渐变最少 8 条、扫描线步长加大；32–40 px 下不再有脉冲环与盘外光环，避免糊成一团 |
| 测试 | 后端 353 例全绿：config 强度边界（0.3 / 1.7 拒绝，0.4–1.6 接受）、默认模组与注册表一致、worker 透传 intensity/glitch、Fairy 之眼 glitch=false 无故障且强度缩放生效（23 例专项）、契约测试覆盖 32–256 八尺寸 |
| 前端 | 设置面板挂载区新增滑杆与勾选，文案中英文齐备；`tsc -b` 0 错误、`vitest run` 121 例全绿（沙箱内会 `spawn EPERM`，需 full access 运行） |

---

## beta-0.3.7：图标尺寸范围 44–128 → 32–256

| 项 | 说明 |
|----|------|
| 配置 | `attach_ball_size` 校验改为 `ge=32, le=256`（`server/models/config.py`）；老配置 44–128 全部落在新范围内，无需迁移 |
| 悬浮球 | `_BALL_PRESETS = (40, 56, 72, 96, 128, 160, 192, 256)`：右键菜单八档、滚轮循环、`_apply_size` 夹在 32–256（`server/attach/overlay.py`）；预设标签 40 迷你 / 56 小 / 72 中 / 96 大 / 128 特大 / 160 超大 / 192 巨大 / 256 最大 |
| 前端 | 设置面板与快捷面板的「三档按钮」改为**滑杆**（32–256，步进 8，显示当前 px）。快捷面板拖动中只更新本地 draft，松开 / 方向键 / 失焦才 PATCH 一次，避免一拖几十个请求；设置面板随「保存」整份提交 |
| 常量同步 | 前端新增 `frontend/src/api/ballSize.ts`（`BALL_MIN_SIZE` / `BALL_MAX_SIZE` / `BALL_SIZE_STEP` / `clampBallSize`），与后端校验、`_BALL_MIN/MAX` 保持一致；`shared/src/types.ts` 注释同步 |
| 测试 | config 边界（31 / 257 拒绝；32 / 40 / 96 / 160 / 200 / 256 接受）、PATCH 256、预设与菜单标签一致性；动画包契约测试扩到 8 个尺寸（含 32 与 256，4 个模组全过）；后端全量全绿（当轮 342 例，加入动画参数后总计 353 例） |
| 性能 | 最大档 256 px 平均 14.3 ms/帧（tick 60 ms，仍有约 75% 余量）；32 px 4.9 ms/帧 |
| 预览 | `assets/fairy-eye/preview-sizes.png` 改为八档预设的 1:1 居中对照（32–256） |

---

## beta-0.3.7：Fairy 之眼（复刻 Fairy-DSH 大眼）

### 参考对象
| 项 | 说明 |
|----|------|
| 上游 | [Chengzhibense/Fairy-DSH](https://github.com/Chengzhibense/Fairy-DSH)，目录 `fairy-visual/dsh-fairy-visual`，Apache-2.0 |
| 关键源码 | `mascot-eye-svg.js`（造型）、`mascot-style.js`（CSS 动画）、`mascot-runtime.js`（状态机 / 故障调度 / 闪烁）、`mascot-geometry.js`（比例） |
| 视觉 | 深蓝圆盘 + 细白边；深色圆 ∪ 旋转方块构成四片睫毛（15 s 一圈）；巩膜 `.9` 缩放 + 白晕；灰蓝 / 白 / 蓝 / 深紫四层眼珠由内向外呼吸（1.44 s）；右下高光带光晕；极淡扫描线；4 s 扩散睫毛脉冲环 |
| 状态 | `normal` / `thinking`（上眼睑下压）/ `comforting`（浅弧眉形），切换时两段 glitch；另有周期性 eye flicker 与 threads / blocks 两种故障 |

### 本项目的对应实现（`server/attach/packs/fairy_eye.py`）
| 参考能力 | tkinter 做法 | 状态 |
|----------|--------------|:--:|
| 圆盘线性渐变 + 白边 | 上亮 / 中暗 / 下稍亮的 SVG 三段渐变，用横向弦带逐条绘制（不再用同心圆径向近似） | ✅ |
| 四片旋转睫毛 | 深色圆 + 圆角方块（Tk 用八边形倒角近似 `rx=2`）；角度 = `clock / 15 s × 360°` | ✅ |
| 巩膜 / 虹膜四层呼吸 | 层缩放与参考同一节奏与 45/90/180 ms 相位差，统一乘 `.dsh-fairy-eye` 的 0.9 | ✅ |
| 巩膜光晕 | 按 SVG 径向渐变的 7 个 stop 采样成 15 层预混合环（峰值紧贴巩膜边缘，向外平滑衰减） | ✅ |
| 右下高光 + 光晕 | 按 SVG stop 采样 10 层近白填充，峰值在 `r=11/18`；白点尺寸/位置与参考一致 | ✅ |
| 4 s 扩散脉冲环 | 虚线圆环，半径贴着盘缘扩张并逐渐变稀（参考的 2.78× 在悬浮球里会立即出框） | ✅ |
| threads / blocks 故障 | 无 clipPath：整体横向抖动 + 按巩膜/灰蓝层/虹膜/瞳孔弦线重绘位移切片 | ✅ |
| 状态切换故障 | 新增 `PackContext.state_age`；切换后 0.26 s 内按参考播放 threads→blocks→threads 三段故障 | ✅ |
| 思考 / 安抚眼形 | 把参考的 clipPath 曲线求交后转成多边形（`_lid_polygon`），用睫毛色填充 | ✅ |
| 眼睑扫描线 | 对每行解出眼睑 x 区间，只在该区域补扫描线（参考的纹理同样盖在眼睑上） | ✅ |
| eye flicker / 眨眼 | 两帧轻微整帧提亮（无色键 alpha，无法叠半透明白层） | ✅ |
| 动画强度 / 故障开关 | `PackContext.intensity` 缩放故障抖动与闪白幅度；`glitch=False` 时完全跳过周期故障与状态切换故障 | ✅ |
| 小尺寸简化 | <56 px 时光晕 4 层 / 高光 3 层 / 圆盘渐变最少 8 条 / 扫描线更疏；32–40 px 无脉冲环与盘外光环 | ✅ |
| 外发光 / 横向光晕线 | 色键窗口无 alpha；参考的扫描线光晕场在 Tk 下会变成点阵，改为盘外两圈虚线光环 | ⚠️ 近似 |
| 运行时状态接入 | `busy` → thinking；`hover` → comforting；`blinking` → flicker | ✅ |

### 基础设施改动
| 文件 | 改动 |
|------|------|
| `server/attach/packs/base.py` | `PackContext` 新增 `clock`（连续秒）、`state_age`（距上次 busy/idle 切换）、`intensity`（0.4–1.6）与 `glitch`（故障开关） |
| `server/attach/overlay.py` | `_Ball` 用 `time.monotonic()` 累计 `_anim_clock`；`ball_state` 变化时记录 `_busy_changed_at`；`set_ball` 接收 intensity/glitch 并逐帧传入 `PackContext`；强度同时缩放 phase 步进与 clock 增量 |
| `server/attach/packs/__init__.py` | 注册 `FairyEyePack`（id `fairy-eye`）并设为 `DEFAULT_PACK_ID`，右键菜单 / `GET /api/attach/packs` / 设置与快捷面板自动出现 |

### 对照参考图的改进（2026-10-20 第二轮）
| 问题（第一版） | 修正 |
|----------------|------|
| 圆盘用径向渐变，参考是上亮下暗的线性渐变 | 改为横向弦带线性渐变 |
| 巩膜光晕是 4 条硬环、高光成了「蓝色泡泡」 | 按 SVG 的渐变 stop 采样成多层预混合色，高光外圈不再出现暗环 |
| 瞳孔外多了一圈参考里几乎不可见的白环 | 去掉 `_LINE_R` 描边 |
| 睫毛方块是直角多边形 | 八边形倒角近似参考的 `rx=2` |
| 状态切换没有参考的两段故障 | 新增 `state_age` 驱动的三段故障 |
| 思考眼睑是纯色块，参考上盖有扫描线 | 逐行解眼睑区间补纹理 |
| 盘外光晕场在 Tk 下是一格格点阵 | 改为两圈虚线光环（`dash` 空隙才是透明像素） |
| 参考轮廓只能凭肉眼比对 | `assets/fairy-eye/preview-reference.png`（resvg 渲染上游 SVG）+ `preview-vs-reference.png` 并排对照 |

### 测试与预览
| 项 | 说明 | 状态 |
|----|------|:--:|
| 契约测试 | 既有 `test_attach_ball.py` 自动遍历 4 个模组 × 8 尺寸（32–256）× 2 主题 × 全部状态，新包全部通过 | ✅ |
| 专项测试 | `tests/test_fairy_eye_pack.py`：注册表、时钟驱动睫毛旋转、thinking/comforting 眼形、状态切换故障、glitch 开关与强度缩放、无状态、调色板不撞色键、小尺寸省略装饰 | ✅ 23 例 |
| 后端全量 | 353 例全绿（含 Fairy 之眼 23 例、默认模组/参数 7 例与尺寸范围 9 例） | ✅ |
| 性能 | 真实 Tk Canvas，32/56/96/128/160/192/256 px 平均 4.9 / 6.4 / 9.0 / 10.1 / 11.1 / 11.7 / 14.3 ms 每帧（tick 60 ms，256 px 仍有约 75% 余量） | ✅ |
| 真实渲染预览 | `assets/fairy-eye/preview-*.png/gif` + `render-preview.py`；含参考 SVG 基准图与并排对比 | ✅ |

### 已知取舍
1. **没有 alpha**：色键窗口只能画不透明像素；外发光、脉冲、闪烁一律用「预混合色 + 虚线 + 整帧调色」近似。真半透明需要改用 Win32 分层窗口（`UpdateLayeredWindow`），已是另一套架构。
2. **本机 Tk 忽略 stipple**：`-stipple` / `-outlinestipple` 实测画成实心，所以没有采用点阵透明。
3. **无抗锯齿**：Tk Canvas 的画圆/多边形是硬边；44–56 px 下细节会糊成一团，已在小于 56/72 px 时关闭脉冲环与盘外光环。
4. **外发光场**：参考的横向扫描线光晕由「遮罩 + 低透明度」构成；Tk 的 1px 实色线做同样的场会变成点阵，故用两圈虚线环代替，形似而细节不同。
5. **故障更克制**：参考用 SVG filter / clipPath 做逐切片位移；这里只有整体抖动 + 重绘切片。

---

## beta-0.3.6：Fairy 图标（🧿 绝区零 AI 助手）

### 资料调研（图标造型依据）
| 来源 | 结论 |
|------|------|
| [绝区零 WIKI · Fairy](https://wiki.biligame.com/zzz/Fairy) | 角色全名「Ⅲ型总序式集成泛用人工智能」，HDD 系统 AI 助手；该页建模展示图的视觉为：深海军蓝圆形底板 + 蓝色全息辉光 + 白色厚光圈 + 深色核心与白色光点，表面有横向扫描线 |
| [萌娘百科 · Fairy](https://moegirl.icu/Fairy(%E7%BB%9D%E5%8C%BA%E9%9B%B6)) | 补充设定：AI 姬、蓝瞳、毒舌自恋；确认「蓝色全息」是角色主视觉，而不是人形立绘 |
| 造型取舍 | 图标采用「全息 AI 核心」而非人物剪影：小尺寸可读、与悬浮图标动效互补；所有形状重绘，不使用官方图片/切图 |

### 图标资产（`assets/fairy/`）
| 文件 | 说明 | 状态 |
|------|------|:--:|
| `fairy-icon.svg` | 512×512 矢量版（径向渐变、辉光滤镜、断环 dasharray、扫描线 clipPath） | ✅ |
| `fairy-icon-512.png` | 512px 透明背景 PNG | ✅ |
| `fairy-icon.ico` | 16/24/32/48/64/128/256 多尺寸 Windows 图标（PNG 压缩条目） | ✅ |
| `render-icon.ps1` | .NET System.Drawing 无依赖渲染器（任意尺寸，PNG） | ✅ |
| `build-ico.py` | 把多尺寸 PNG 打包为 ICO（仅标准库 struct） | ✅ |
| `README.md` | 造型参考、版权说明、重新生成命令、接入方式 | ✅ |

### 「Fairy 妖精」动画模组（`server/attach/packs/fairy.py`）
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 造型 | 圆形深色底板 + 蓝色辉光层 + 白色光圈 + 深色核心螺旋/光点 + HUD 断环；固定 Fairy 蓝配色（不随主题 accent 变），深底板保证浅色桌面上也可读 | ✅ |
| 动态（空闲） | HUD 断环慢速旋转、扫描横条上下扫过、光圈光点轻微脉动、偶发闪烁切片 | ✅ |
| 动态（预测中） | 断环加速、辉光增强、3 条 glitch 切片闪烁、两颗菱形卫星点沿轨道掠过 | ✅ |
| 交互 | 悬停提亮 + 整体放大约 3% + 外侧两段旋转光环；按下缩小 3% 并压暗；不随主题切换变色 | ✅ |
| 尺寸/契约 | 全几何归一化，44–128px 一致；未知尺寸/主题安全；伪 canvas 契约测试自动纳入（3 套模组 × 5 尺寸 × 2 主题 × 状态矩阵） | ✅ |
| 测试 | 模组注册表断言 Fairy 已注册；后端 311 / 前端 121 全绿 | ✅ |

---

## beta-0.3.5：图标与挂载运行分离 + 预测联动（🐟🔗）

### 图标独立（与挂载运行解耦）
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 独立生命周期 | `worker.start()` 不再因 `attach_enabled` 提前返回：overlay/图标按 `attach_ball_enabled` 启停，全局热键单独注册/移除；`reload_config` 只在两者都关时才 `stop()` | ✅ |
| 只开图标 | 挂载关、图标开：图标常驻；点击只弹提示卡说明如何开启抓取，**不触碰剪贴板**；挂载开、图标关：热键照常工作 | ✅ |
| 开关入口 | 设置/快捷面板的开关改名为「🐟 显示悬浮图标」，并新增说明「图标与挂载运行相互独立」；设置面板的尺寸/动画区不再要求挂载开启 | ✅ |
| 隐藏图标 | 图标右键菜单新增「🫥 隐藏图标」（持久化 + 提示从状态栏/设置恢复）；「🔒 关闭挂载运行（图标保留）」只在热键开启时出现 | ✅ |
| 状态栏 | `GET /api/attach/status` 新增 `icon`；`busy` 改为「任一预测进行中」；状态栏按钮「挂载开」显示 🪝、「仅图标」显示 🐟，提示同时标注图标显示状态 | ✅ |

### 正常预测 ↔ 图标动画联动
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 中间件 | [main.py](server/main.py) 的 `_note_web_prediction` 包住 `/api/hint*` 与 `/api/generate*`：继续记录站内让位时间戳，并 `note_web_prediction_start/end`；**包住响应的 `body_iterator`**，SSE 流要等最后一帧发完才结束 busy（只包 handler 会让流式预测提前熄灯） | ✅ |
| worker 合并状态 | 新增 `web_predictions` 计数，与挂载管线 `busy` 通过 `_sync_ball_state()` 合并去重：图标只在整体 busy 翻转时收到一次 busy/idle；多个请求重叠、异常、取消都不会让图标卡在忙碌 | ✅ |
| 覆盖范围 | 网页 F2 提示、指导、记忆上下文、草稿生成（含流式）全部计入；设置面板「试一下」同理 | ✅ |
| 前端 | 状态栏 `AttachStatus.icon`；快捷/设置面板文案更新；无新增端点 | ✅ |

### 测试
| 范围 | 说明 | 状态 |
|------|------|:--:|
| 后端 | worker：只开图标不加钩子、只关挂载保留图标、只关图标保留钩子、两者都关才 stop、图标关闭时挂载仍开、挂载关闭时点击只弹提示；busy：网页预测计数/重叠/异常释放/与管线合并/重复 end 不越界；中间件：SSE 包裹到 body 结束、异常仍释放、无关路径不动；共 307 例 | ✅ |
| 前端 | 121 例（类型与文案无回归） | ✅ |

---

## beta-0.3.4：动画模组化 + 现代几何图标（🐟✨）

### 动画模组接口（`server/attach/packs/`）
| 功能 | 说明 | 状态 |
|------|------|:--:|
| `BallPack` 契约 | 每个模组只实现 `draw(ctx)`：`PackContext` 提供 canvas / 尺寸 / 主题调色板 / 相位 / busy / hover / pressed / blinking；overlay 负责清屏、ticker、窗口与交互，模组完全无状态 | ✅ |
| 注册表 | `packs/__init__.py` 集中注册，提供 `available()` / `pack_ids()` / `get_pack()` / `resolve()`；未知 id（旧配置/手改/删包）自动回落默认模组，不炸图标 | ✅ |
| 共享工具 | `packs/base.py`：0..1 归一化坐标 → 像素（`points` / `box` / `circle_box`）、绕点旋转（`rotated`）、菱形粒子、以及单色阶 `tones()` 调色 | ✅ |
| 发现接口 | 新增 `GET /api/attach/packs`（id/label/label_en + default）；设置面板与快捷面板从该接口渲染「动画模组」选择器——新增模组无需改前端 | ✅ |
| 原生菜单 | 悬浮图标右键菜单新增「动画」子菜单，勾选镜像当前配置；`attach_ball_pack` 走与设置面板相同的持久化/热重载路径 | ✅ |
| 契约测试 | 伪 Canvas 记录绘制调用，遍历所有模组 × 5 档尺寸 × 明暗主题 × 相位 × busy/hover/pressed/blinking，断言不抛错、坐标全部落在画布内、模组不自行清屏、busy/hover 有可测差异；新增模组自动纳入测试 | ✅ |

### 默认模组「几何鱼」
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 几何造型 | 圆形鱼身 + 尖角尾鳍/背鳍/腹鳍、横向双色块（下半身深一档）、几何眼（浅色瞳 + 深色瞳孔）、鱼鳃弧线；全部为平涂几何图形，不再是圆润卡通鱼 | ✅ |
| 配色 | 只用主题 accent 派生的单色阶（`tones()`），去掉粉色腮红等互补撞色；明暗两套主题都保持同一色相 | ✅ |
| 尺寸 | 图形占满窗口（尾尖 x≈0.98、鳍到 y≈0.06/0.96）；默认直径 72，档位 56 / 72 / 96，上限 128 | ✅ |
| 动态特效 | 剪刀式尾鳍开合、整体正弦浮动、每 3~7 秒眨眼；一条扫描弧 + 卫星点绕身旋转，悬停光环脉冲；预测中全部加速并从吻部升起几何菱形粒子 | ✅ |
| 交互反馈 | 悬停提亮 + 放大约 3.5% + 光环；按下缩小 3%、下沉 1px、颜色加深 | ✅ |

### 「轨道环」模组
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 抽象几何 | 同心圆环 + 旋转强调弧 + 卫星点 + 脉冲核心，无鱼形；用于验证接口可替换（切换后无需重启） | ✅ |
| 动效 | busy 时弧更长/更快、卫星点变多、核心脉冲并向外抛菱形粒子 | ✅ |

### 配置 / 前端 / 文档
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 配置 | 新增 `attach_ball_pack`（默认 `geo-fish`，持久化到 config.json）；`attach_ball_size` 默认 44→72、范围 28–88→44–128 | ✅ |
| 前端 | `ConfigData` / `AttachPackInfo` 类型与 `getAttachPacks()`；快捷面板与设置面板均渲染模组选择器、尺寸档位改 56/72/96；悬停提示显示当前动画包 | ✅ |
| 文案 | 中英文说明改为「动画模组 / 图标大小」，说明新增模组会自动出现；🗑 无 | ✅ |
| 测试 | 后端 295 例（模组接口/注册表/边界契约 + 配置与 worker/router 更新）、前端 121 例全绿；tkinter 冒烟验证切换模组、未知包回落、滚轮档位、ticker/隐藏即停 | ✅ |

---

## beta-0.3.3：挂载运行与悬浮球体验优化（🪝 + 🐟）

### 悬浮卡（预测卡）
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 位置记忆 | 拖动后位置写入 `<可写根>/attach_card.json`，下次预测在同一位置打开（不再每次弹到鼠标旁） | ✅ |
| 尺寸记忆 + 拖拽缩放 | 右下角 ◢ 把手拖动改宽高，尺寸一并持久化；首次使用按内容自然尺寸固定 | ✅ |
| 不再自己长大 | 每次显示都固定窗口尺寸——流式中途「🧠 思考」块出现时窗口不再突然变高、把正在读的内容晃走 | ✅ |
| 多显示器钳制修复 | 拖到副屏不再被主屏逻辑弹回：钳制改用 Win32 虚拟屏边界（旧实现只按主屏 `winfo_screenwidth`） | ✅ |
| 关闭即取消生成 | Esc / ✕ 关掉卡片会中止正在流式生成的请求（`aclose` 关闭响应），不再「卡关了但 token 照烧」；取消的运行不写入项目/废纸篓 | ✅ |
| 模式徽章上下文 | 卡片 chip 显示「💡 续写 · 选中」等上下文来源（`start` 事件新增 `context` 字段） | ✅ |
| 提示自动关闭不误杀 | 3 秒自动消失的提示卡使用 `silent` 关闭，不会连带取消正在进行的生成 | ✅ |

### 悬浮球
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 滚轮调大小 | 滚轮在球上上下滚动，在 小 32 / 中 44 / 大 56 三档间切换（与右键菜单、快捷面板同一组档位），450ms 防抖后落盘并热重载 | ✅ |
| 提示浮层显示当前配置 | 悬停浮层第一行实时显示「💡 续写 · 选中文字 · 中 44」，第二行为用法；球尺寸变化时浮层同步刷新 | ✅ |
| 生成中再点 = 取消 | 预测进行中（⏳）再点悬浮球取消本次生成并关闭卡片，不再毫无反馈；空闲时仍是立即预测 | ✅ |
| 右键菜单不再被浮层遮挡 | 打开菜单前先收起使用提示（两者都是置顶窗口，旧版会叠在一起） | ✅ |
| 尺寸菜单项同步 | 滚轮改尺寸后，右键菜单的勾选值随之更新 | ✅ |

### 悬浮球：动态大肥鱼（🐟）
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 造型结构 | 透明色键窗口 + Canvas 分层绘制：尾鳍 → 背鳍/腹鳍（藏于身后）→ 鱼身 → 浅色肚皮 → 深色描边 → 侧胸鳍 → 背部高光 → 腮红 → 眼睛（眼白/瞳孔/高光）→ 微笑，三层鳍结构 + 分层的鱼身让平面图有体积感；不再使用 🪝/⏳ emoji 字形 | ✅ |
| 空闲动画 | 60ms 帧 ticker：尾鳍绕尾柄 ±9° 摆动、整体正弦上下浮动、每 3~7 秒眨眼一次（闭眼画成 ‿ 小弧）；ticker 仅在鱼可见时运行，隐藏即停 | ✅ |
| 预测反馈 | 摆尾幅度加倍（±13°）、从吻部上方升起 3 颗大小递减的泡泡（带浅色填充，避免盖住脸）；原先的 ⏳ + 旋转光弧被鱼本身的动态取代 | ✅ |
| 悬停/按下 | 悬停：鱼身向强调色提亮 + 整体放大约 3.5% + 淡光环淡入；按下：缩小 3%、下沉 1px、填充加深 10%，松开回弹 | ✅ |
| 尺寸与主题 | 全部几何按 0..1 归一化后按直径缩放，28–88px 下比例一致；Catppuccin Mocha/Latte 双主题，腮红用固定柔和粉（原先与 error 混色在浅色主题下会发紫） | ✅ |
| 测试 | 6 例纯几何测试：形状/尾鳍/缩放均在画布内、尾鳍绕定点旋转、泡泡只出现在吻部上方且上升；tkinter 冒烟驱动真实 ticker（相位推进、busy 加速、隐藏即停）并遍历明暗主题 × 4 档尺寸 × 悬停/按下/眨眼状态 | ✅ |

### 挂载模式（整体）
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 取消入口 | 新增 `POST /api/attach/cancel`（`cancel_current()`）；卡片 Esc/✕、悬浮球二次点击、关闭挂载运行三条路径共用同一取消原语 | ✅ |
| 关闭挂载即取消 | `stop()` 同时设置取消标记，关掉功能后不会仍有后台流在跑 | ✅ |
| 快捷面板逐字段保存 | 新增 `PATCH /api/config`（服务端合并 + 校验）；快捷面板每次只提交改动的字段。旧版会 PUT 整份配置快照——面板开着时从悬浮球「🔒 关闭挂载运行」，再点面板任意开关就会把 `attach_enabled: true` 写回去，**静默重新注册全局热键** | ✅ |
| 快捷面板渲染修正 | 改用 `createPortal` 渲染到 `document.body`：状态栏的 `backdrop-filter` 会成为 `position: fixed` 子元素的包含块与层叠上下文，旧版面板/遮罩被关在 26px 状态栏里 | ✅ |
| 快捷面板交互 | Esc 关闭（捕获阶段，先于应用内 Esc 焦点模式）、打开时焦点落到关闭按钮、`aria-modal`/`aria-labelledby`、加载失败可重试、关闭时清空旧配置避免闪现 | ✅ |
| 试一下可用 | 快捷面板「试一下」改为带示例上下文触发（`attachQuick.demoContext`）：面板在前台时真实剪贴板抓取本就抓不到东西，旧版几乎必然报「未检测到选中文本」；未启用时按钮禁用 | ✅ |
| 热键采集校验 | 前端按键名映射为 keyboard 库可注册的名字（ArrowUp→up、PageDown→page down、PrintScreen→print screen…），忽略自动重复、`stopPropagation` 防止录制 Ctrl+S/Ctrl+H 时顺带触发保存/历史；旧版会存下永远注册不上的热键 | ✅ |
| 分割控件样式 | 快捷面板的模式/上下文/球大小/配色改用 `.nf-aq-seg` 分段控件（旧版 inline `borderLeft` 全是 no-op，显示为散落按钮）；球大小增加标题行 | ✅ |
| 状态栏 🪝 | 网络抖动时不再误判为「未开启」（保留上次已知状态）；热键为空时不再显示空括号；补 `aria-label`/`aria-pressed` | ✅ |
| 设置面板小修 | 去掉「悬浮球 悬浮球启动器」重复前缀；热键采集复用同一映射 | ✅ |
| 测试 | 后端 284 例（新增取消/卡片几何/配置 PATCH 23 例 + 大肥鱼纯几何 6 例）；前端 120 例（新增 AttachQuickPanel 7 例：portal、逐字段 PATCH、不重发 `attach_enabled`、Esc、试一下、档位回显；热键采集 7 例：键名映射/组合键/拒绝 Win 组合/忽略 auto-repeat）；tkinter 冒烟脚本验证卡片/悬浮球无显示构造 + 事件面 + 缩放/滚轮，以及鱼的 ticker/busy 加速/隐藏即停 | ✅ |

---

## beta-0.3.2：悬浮球 + 全文上下文（🪝）

### 悬浮球启动器
| 功能 | 状态 |
|------|:--:|
| 屏幕常驻 🪝 悬浮球（44px 圆形，`transparentcolor` 抠出圆面），单击即触发预测 | ✅ |
| 拖动换位（4px 阈值区分点击/拖动），位置持久化到 `<writable_root>/attach_ball.json` | ✅ |
| 右键隐藏（会话级）；设置开关 `attach_ball_enabled` 为持久真源，保存即生效 | ✅ |
| 预测进行中球面 ⏳、完成后恢复 🪝（busy → idle 事件联动） | ✅ |
| 与预测卡同线程同队列（`ball_*` 事件路由），同样 `WS_EX_NOACTIVATE` 不抢焦点 | ✅ |
| 悬浮球/API 触发 `force=True`：显式动作不受站内让位影响（顺带修复设置页「试一下」在 NextFrame 前台被让位误杀的问题） | ✅ |

### 悬浮球体验优化（增补）
| 优化 | 说明 | 状态 |
|------|------|:--:|
| 悬停反馈 | 悬停时球面提亮（surface → chip 色）+ 手型光标，明确「这是个按钮」 | ✅ |
| 立体珠面美化 | 五层绘制：1px 柔和外圈光晕（accent→surface 预混色，弱化 canvas 硬边锯齿）→ accent 描边圆盘 → 右下内阴影弧 → 左上高光斑 → 字形；明暗主题全适配 | ✅ |
| 悬停渐变动画 | 填充色 3 帧（28ms/帧）向 accent 渐变而非跳变，快速进出悬停从当前值续接不跳色 | ✅ |
| 按压下沉 | 按住时圆盘内缩 1px + 填充加深 10%，松开回弹——物理手感 | ✅ |
| busy 彗尾旋转 | 预测中 ⏳ 外圈双弧彗星：亮头弧（70°）+ 暗尾弧（30°，accent→surface 半混）贴边同转，空闲自停 | ✅ |
| `_blend` 调色工具 | canvas 无 alpha，所有柔和色（光晕/高光/阴影/彗尾）由 `_blend(a,b,t)` 预混生成；输出永不命中透明键色（防止球面被抠洞）；6 例单元测试（端点恒等/中点/通道钳制/全调色板扫描） | ✅ |

### 隐私保护：默认关闭 + 一键关闭/退出（🛡）
| 功能 | 说明 | 状态 |
|------|------|:--:|
| 挂载默认关闭 | `attach_enabled` 默认 `False`——全局热键 + 剪贴板抓取是隐私敏感能力，开启必须是显式决定；已开启的老用户配置不受影响 | ✅ |
| 设置面板隐私警告 | 挂载区顶部常驻警告框：说明全局热键注册、Ctrl+C 剪贴板模拟（~0.25s 自动恢复）、置顶悬浮卡三类行为，明示「预测不写入任何文档」 | ✅ |
| 开启确认弹窗 | 设置面板把挂载开关从关拨到开会弹确认框（复用模态样式，警告全文 + 同意按钮），取消则保持关闭；关闭方向无需确认 | ✅ |
| 菜单 🔒 关闭挂载运行 | 悬浮球菜单一键关闭：走 `apply_ball_config` 配置路径持久化并热重载——热键卸载、球隐藏、卡片关闭一步到位；弹提示卡告知设置里可重新开启 | ✅ |
| 菜单 ⏻ 退出 NextFrame（二次确认） | 菜单选「退出」→ 球旁弹出确认小窗（退出/取消，主题配色、不抢焦点、8 秒自动取消），确认后才调用真退出；`quit_from_ball` 懒导入 `main._schedule_exit`（避免循环导入），与状态栏 ⏻、`/api/quit` 同一条退出路径；球隐藏时连带清理未决弹窗 | ✅ |
| 状态栏 🪝 快捷配置面板 | 状态栏钩子按钮**常驻**（监听中高亮、未开启置灰——默认关闭后新用户也有入口），点击直接弹出小型快捷面板（`AttachQuickPanel`），不再跳转完整设置：启用（内联隐私确认）/ 热键按键采集 / 模式 / 上下文三档 / 悬浮球+球大小 / 配色 / 试一下；整份 ConfigData 保存在状态中，每改一项即 PUT `/api/config`（后端 `attach.reload_config` 热重载），成功后刷新状态栏指示；面板底部「完整设置 →」跳转全量设置 | ✅ |
| 测试 | 后端 255 例：默认值断言更新；生命周期/触发/apply 用例显式开启；新增 `TestBallPrivacyActions`（关闭挂载=配置路径全停、退出回调触发、接线断言）；实机冒烟验证菜单结构/关闭路径/确认弹窗生命周期（显示→取消→确认→隐藏清理） | ✅ |
| 操作提示气泡 | 悬停 600ms 浮出「单击 预测 · 拖动 换位 · 右键 隐藏」提示（随主题配色、不抢焦点、永远不会盖住球本体）；离开/按下/隐藏即消失 | ✅ |
| busy 旋转光弧 | 预测进行中 ⏳ 字形外圈出现 70° accent 弧线持续旋转（`after` 循环驱动，空闲自动停止），活动状态一眼可辨 | ✅ |
| 尺寸三档可调 | 新配置 `attach_ball_size`（28–88px，默认 44），设置面板 小 32 / 中 44 / 大 56 三档按钮，保存即热生效（画布/窗口/字形同步缩放）；i18n 中英文齐备 | ✅ |
| 多显示器钳制 | 位置钳制改用 Win32 虚拟屏边界（`SM_*VIRTUALSCREEN`），副屏上的球不再被拉回主屏；查询失败回落主屏逻辑 | ✅ |
| 拖拽不出屏 | 拖动过程中实时钳制在虚拟屏内——野蛮甩动再也无法把球停到屏幕外（旧版只能靠删 `attach_ball.json` 找回） | ✅ |
| 右键树状快捷配置菜单 | 右键弹出级联菜单：⚡ 立即预测／模式（💡续写·🧭建议）／上下文来源（选中·光标前·全文）／球大小（小·中·大）／配色（暗·亮）／✕ 隐藏悬浮球；勾选由 StringVar 驱动、每次打开全量重建（始终镜像最新配置，设置面板改动也同步）；菜单样式随明暗主题 | ✅ |
| 菜单选择持久化+热重载 | `worker.apply_ball_config(patch)`：load → patch → `ConfigData(**data)` 校验 → `save_config` → `reload_config`，与设置面板保存同一条路径（热键/主题/球面全部热更新）；无效值（越界等）被校验拦截仅记日志；值未变化时跳过保存 | ✅ |
| 右键隐藏（菜单项）给指引 | 「✕ 隐藏悬浮球」移入菜单；隐藏的同时弹提示卡「悬浮球已隐藏 · 设置 → 🪝 挂载运行 可重新开启」 | ✅ |
| 菜单不抢编辑器焦点 | 球本征 `WS_EX_NOACTIVATE`，菜单交互纯鼠标（同托盘图标菜单），键盘焦点全程留在编辑器；贴球弹出、虚拟屏钳制、右缘自动左翻 | ✅ |
| 测试 | 新增 `test_attach_ball.py`（钳制函数 6 例：界内不动/负坐标/越界/副屏坐标/虚拟屏左界/屏小于球）；config 默认值+持久化+边界校验补 `attach_ball_size`；worker 验证尺寸/模式/上下文透传、config 回调接线、`apply_ball_config` 三例（持久化+热重载/无变化跳过/越界拦截）；实机 tkinter 冒烟（显示/tooltip/弧线/尺寸热更/菜单结构/拖拽钳制） | ✅ |

### 上下文来源：选中文本 / 光标前 / 全文
| 功能 | 状态 |
|------|:--:|
| `attach_context` 三档：selection（默认）/ **cursor（从光标处预测）** / document | ✅ |
| cursor 模式：`Ctrl+Shift+Home` 抓取光标前内容，`→` 折叠后**光标精确回原位**（选区右端即原光标） | ✅ |
| **关键修复**：keyboard 库注入扩展键（Home/End/方向）不带 EXTENDEDKEY 标志，Shift 组合永远不产生选区（实机复现）；自实现 `keybd_event`（shift 纯 wVk + 扩展键 wVk+扫描码+E0 标志）后实测选区/折叠全部生效 | ✅ |
| **实机验证矩阵**：记事本 ✓ / Edge（Chromium 输入管线）✓ / **Obsidian（Electron+CM6）沙盒 ✓**——生产 `capture_selection(mode="cursor")` 三端到端通过，折叠后光标精确回原位 | ✅ |
| 慢速编辑器容错：复制后首读为空自动再等一轮重读；选择与复制间加缓冲 | ✅ |
| 安全约束：只要选择组合键已发出，无论抓取成败都折叠选区——下一个按键永远不会误替换大段文字 | ✅ |
| 剪贴板照常保存/恢复；上下文超 4000 字取末尾（与流式端点一致）；非法配置值回落 selection | ✅ |
| 无可抓取内容时提示语按模式区分并给出可操作指引（光标不在文首/换模式/打开文档），提示卡停留 3 秒，抓取结果写入日志 | ✅ |
| 站内让位标题标记补 "frontend"（旧标签页也能正确让位） | ✅ |

### 实战修复：Obsidian 三个抓取陷阱（用户实测反馈）
| 问题 | 修复 | 状态 |
|------|------|:--:|
| F2 在 Obsidian 文件列表上是「重命名」→ 重命名框里的文件名被 Ctrl+C 抓走（「抓到的内容是标题」） | **F2 改为抑制钩子**：单键热键逐键决策——前台是站内页面时放行给浏览器（站内让位下沉到按键层），其他应用一律吞掉 F2，应用侧的 F2 绑定（重命名等）从此无从触发；组合键走库自带无条件抑制 | ✅ |
| Obsidian 无选区 Ctrl+C 会把**笔记名**（「未命名 1」）放上剪贴板 → 被当成上下文 | **collapse-diff 差分校验**：折叠选区后再复制一次，真选区会消失而位置无关垃圾原样重复；Chromium 折叠异步生效故采用两轮判定，每轮误移的光标用 ← 回补 | ✅ |
| 差分漏网（第二次复制为空/不同的垃圾） | **worker 层标题守卫**：笔记名必是前台窗口标题首段，精确匹配即判垃圾丢弃 | ✅ |
| 划线（选区）在 cursor 模式被忽略，上下文从文档开头抓取 | **选区优先**：`capture_for_mode` 先探测选区（划线即所得），无选区才回退光标/全文逻辑 | ✅ |
| 实机回归：记事本 ✓ / Edge ✓ / Obsidian 沙盒 ✓（F2→吞键→抓取→废纸篓全链路，上下文为正文非标题） | | ✅ |

---

## beta-0.3.1：挂载运行（🪝 外挂到任何文档工具预测）

### 挂载运行（系统级全局预测）
| 功能 | 状态 |
|------|:--:|
| `server/attach/` 伴生包：worker（热键监听+管线）/ capture（剪贴板抓取）/ overlay（悬浮卡） | ✅ |
| 系统级全局热键（默认 F2，`keyboard` 库），任意文档工具选中文本触发预测 | ✅ |
| 剪贴板哨兵抓取：保存 → 置空 → 模拟 Ctrl+C → 读取 → 恢复原剪贴板 | ✅ |
| 无选中文字 → 1.5s 轻提示卡「未检测到选中文本」 | ✅ |
| tkinter 置顶悬浮预测卡：无边框、可拖动、Catppuccin 明暗配色、流式逐字渲染 | ✅ |
| 卡片只读：Text disabled + 选择/复制绑定全部 break，「主权归作者」 | ✅ |
| `WS_EX_NOACTIVATE` + toolwindow：显示/点击都不抢编辑器焦点 | ✅ |
| 全局 Esc 关闭（窗口不激活收不到键盘事件，改用 keyboard 临时注册） | ✅ |
| 思考模式推理灰显区（仅在有推理内容时出现；终止帧推理补发不丢字） | ✅ |
| 复用 `LLMClient.stream` + `prompt_service`（hint/guidance × thinking 变体），不走 HTTP 自调用 | ✅ |
| 写作设定前缀：配置了保存项目时自动拼接该项目 `_setup` 设定 | ✅ |
| 站内让位：`/api/hint*`、`/api/generate*` 中间件记录时间戳 + 前台窗口标题双启发式，2s 内让位 | ✅ |
| 模式/字数/温度/热键/配色/复制延迟/保存项目全部可配（ConfigData → config.json） | ✅ |
| 设置面板「🪝 挂载运行」区 + 「试一下」按钮（`POST /api/attach/trigger`） | ✅ |
| 保存后热重载：热键变更即时重注册、开关即时启停（`attach.reload_config`） | ✅ |
| 可选保存预测到指定项目 `_提示记录/`（mode=attach），历史面板 🪝 图标 | ✅ |
| 状态栏 🪝 指示（随 15s 健康轮询刷新 `/api/attach/status`） | ✅ |
| 悬浮卡不可用（无 tkinter/无显示）优雅降级：仅日志告警 | ✅ |
| 新端点：`GET /api/attach/status`、`POST /api/attach/trigger` | ✅ |
| hint 记录写入抽取为 `services/hint_store.py`（web 与挂载共用同一模板） | ✅ |
| 新依赖 `keyboard` / `pyperclip`（均纯 Python）；spec 移除 tkinter exclude + hiddenimports | ✅ |
| 测试：test_attach_capture（8）/ guard（7）/ worker（24）/ router（8）/ config（4）+ main 接线 | ✅ |
| `frontend/index.html` 标题「frontend」→「下一帧 · NextFrame」（也让让位判断更可靠） | ✅ |

### 废纸篓（🗑 未保存预测的去处）
| 功能 | 状态 |
|------|:--:|
| 未指定保存项目时，挂载预测自动写入 `<可写根>/废纸篓/`（与提示记录同模板，mode=attach） | ✅ |
| 容量可配 `attach_scrap_capacity`（默认 100，1–1000），每次写入后自动清理最旧记录 | ✅ |
| 同秒多次预测文件名唯一化（-2/-3 后缀），避免互相覆盖 | ✅ |
| 新端点：`GET /api/scrap`（列表+容量）、`GET /api/scrap/read`（仅限篓内文件）、`DELETE /api/scrap/clear` | ✅ |
| 历史面板第三个标签页 🗑 废纸篓：列表/详情/容量计数（X/N）/双击确认清空，全局数据不依赖项目 | ✅ |
| 悬浮卡页脚区分「已存入 _提示记录/」（绿）与「已丢入废纸篓 · 文件名」（灰） | ✅ |
| 设置面板：废纸篓开关 + 容量输入；保存优先级 = 项目文件夹 > 废纸篓 > 丢弃 | ✅ |

### 悬浮预测卡 UI 美化
| 功能 | 状态 |
|------|:--:|
| Windows 11 DWM 圆角（`DWMWA_WINDOW_CORNER_PREFERENCE`，旧系统静默忽略） | ✅ |
| 顶部 accent 色条 + 模式徽章（chip：💡 续写 / 🧭 建议）+ 标题栏 ✕ 悬停变色 | ✅ |
| 流式输出闪烁光标 ▍（mark+tag 实现，随文本推进，结束自动移除） | ✅ |
| 推理区加「🧠 思考」小标题；正文加细滚动条（长文可回看） | ✅ |
| 间距/字号重排（正文 11 号、行距、hairline 分隔线 + 页脚），显式配色表替代树遍历重涂 | ✅ |

### 已知限制
| 事项 | 说明 |
|------|------|
| 管理员目标应用 | 模拟按键对以管理员运行的软件无效（UIPI 隔离） |
| 剪贴板占用 | 抓取瞬间（~0.25s）剪贴板被临时接管，仅恢复文本内容 |
| 依赖主程序 | 挂载运行不是独立进程，NextFrame 未运行时外挂不可用 |
| 发行体积 | tkinter 随包，release 约 +10 MB |

---

## beta-0.3.x：免安装发行版（📦）

### 打包发行版
| 功能 | 状态 |
|------|:--:|
| `build-release.ps1` / `build-release.bat` 一键发行（shared → frontend → 词表 → 冻结 → 组装 → zip） | ✅ |
| PyInstaller onedir 冻结（`packaging/nextframe.spec`），目标机免装 Python / Node | ✅ |
| 后端同源托管预构建前端（`StaticFiles` 挂 `/`，API 仍走 `/api/*`） | ✅ |
| `server/runtime.py`：可写根（exe 旁）/ 只读资源根（`_MEIPASS`）双根解析 | ✅ |
| tiktoken `cl100k_base` 词表随包（`seed_tiktoken_cache.py` 预热，离线可用） | ✅ |
| 首次运行自动生成 `.env` + `projects/` + `logs/`，并播种示例项目「示例：夜航」 | ✅ |
| 双击启动后自动打开浏览器（`webbrowser` + Windows `startfile` 回退） | ✅ |
| 重复双击复用已运行实例（探测 `/api/health` 的 `app` 字段） | ✅ |
| 冻结态重启：重新拉起 exe 并等待端口释放 | ✅ |
| 无控制台窗口，stdout/stderr 重定向到 `logs/nextframe.log` | ✅ |
| `NEXTFRAME_PORT` / `NEXTFRAME_HOME` 环境变量覆盖端口与数据目录 | ✅ |
| 前端非 dev 构建默认后端地址取 `window.location.origin`（同源，换端口不失效） | ✅ |
| 发行目录内附「使用说明.txt」 | ✅ |
| `server/tests/test_runtime.py`（18 例：双根解析 / 词表回退 / 首次播种幂等） | ✅ |
| `npm run build:release` / `build:release:fast`，以及 `npm test` 一键跑双端测试 | ✅ |

### 顺带修复的历史问题
| 问题 | 状态 |
|------|:--:|
| `npm run build` 因类型错误长期失败（`shared/dist` 陈旧、`useRef` 无参重载、`global` 未声明） | ✅ |
| 删除死代码 `HintHistory.tsx` / `.css`（引用了 `hintStore` 中不存在的导出，且无人引用） | ✅ |
| 文档端点数量漂移（README 写 35 / 22，实际 38） | ✅ |

### 修复：打开项目弹出「上传」对话框
| 问题 | 状态 |
|------|:--:|
| 「打开项目」误用 `<input type="file" webkitdirectory>`，浏览器按"上传"渲染确认按钮 | ✅ |
| 该控件本就拿不到绝对路径——旧代码选完还要 `prompt()` 让人手打路径，等于白选 | ✅ |
| 新增 `POST /api/system/pick-folder`：由本地后端弹出原生文件夹对话框并返回绝对路径 | ✅ |
| ProjectScreen 改用该端点；新增常驻「手动输入路径」输入框取代 `prompt()` | ✅ |
| 对话框阻塞期间不占住事件循环（`asyncio.to_thread`），API 不假死 | ✅ |
| 双击不叠弹窗（模块级互斥锁，占用时返回 `busy`） | ✅ |
| powershell.exe 按绝对路径解析（发行版不继承登录 shell 的 PATH，受限 PATH 下也能弹出） | ✅ |
| 路径经 UTF-8 文件中转，中文路径不受控制台代码页影响 | ✅ |
| 未实现平台返回 `unsupported`，前端回退手动输入（而非半坏的对话框） | ✅ |
| 构建脚本预检：检测到 NextFrame 正在运行就提前报错（否则复制 DLL 失败且信息难懂） | ✅ |
| 测试：`test_system_router.py`（18 例）+ `ProjectScreen.test.tsx`（14 例） | ✅ |

### 修复：选择框被网页挡住 / 无窗口不方便退出
| 问题 | 状态 |
|------|:--:|
| 文件夹选择框出现在浏览器**后面**（后台进程无权把窗口提到前台） | ✅ |
| 改为给选择框挂一个 1×1 的置顶离屏 owner 窗体：被拥有的窗口恒在其 owner 之上，置顶 owner 又在普通窗口之上 | ✅ |
| 主程序无窗口、只能靠任务管理器关闭；新增 `POST /api/quit`（真退出，区别于 `/api/shutdown` 的重启） | ✅ |
| 状态栏最右侧新增 ⏻ 按钮，二次点击确认（防误触），退出后显示「可关闭此页面」提示 | ✅ |
| 退出逻辑抽成 `_schedule_exit()`，测试可整体替换（否则真线程会 `os._exit` 掉测试进程） | ✅ |
| 新增 `--console`：附着父控制台或 `AllocConsole()`，发行包内附「控制台启动.bat」 | ✅ |
| 控制台标题设为「下一帧 · NextFrame」（默认是 `C:\WINDOWS\system32\cmd.exe`，无法分辨） | ✅ |
| `.bat` 必须**纯 ASCII**：cmd 按字节偏移解析批处理，UTF-8 中文会让它错行——实测 `echo` 与 `%~dp0` 被吞掉，exe 根本没启动 | ✅ |
| `.bat` 必须 CRLF：`Set-Content` 会沿用脚本自身的 LF，cmd 只对 CRLF 可靠 | ✅ |
| 中文提示改由 Python 打印（`chcp 65001` + UTF-8 输出，实测无乱码） | ✅ |
| 「使用说明.txt」写入 UTF-8 BOM + CRLF，保证记事本正确识别 | ✅ |
| 测试：`test_lifecycle.py`（13 例）+ `StatusBar.test.tsx`（7 例） | ✅ |

---

## beta-0.3.x：写作指导模式（🧭）

### 新模式：指导（第四模式）
| 功能 | 状态 |
|------|:--:|
| 工具栏第四模式按钮（💡提示 / 📚全文输入 / 🧭指导 / 📄草稿），F2 触发 | ✅ |
| AI 输出 2-3 条编号写作建议（情节/人物/冲突/伏笔/节奏），不续写正文 | ✅ |
| GuideCard 结构化列表渲染（复用提示卡 chrome：推理折叠/缓存命中/不可复制） | ✅ |
| 上下文来源二选一（QuickParams）：光标/选中（默认）或 前面章节 | ✅ |
| 「前面章节」复用全文输入的多章上下文构建 + 起始章节滑块 + 缓存优化 | ✅ |
| 流式/非流式双路径，思考模式自动切换 guidance* 提示词 | ✅ |
| 指导结果存入 `_提示记录/`（mode=guide，「## 建议」段），历史面板 🧭 图标 | ✅ |
| 中英双语提示词（guidance / guidance_thinking / guidance_memory / guidance_memory_thinking） | ✅ |
| i18n 文案（toolbar.guide / guideCard.* / quickParams.guide*） | ✅ |

### 新增后端端点（4 个）
| 端点 | 方法 | 状态 |
|------|------|:--:|
| `/api/hint/guidance` | POST | ✅ |
| `/api/hint/guidance/memory` | POST | ✅ |
| `/api/hint/guidance/stream` | POST | ✅ |
| `/api/hint/guidance/memory/stream` | POST | ✅ |

### 提示卡悬浮窗（🪟）
| 功能 | 状态 |
|------|:--:|
| 提示卡/指导卡双形态：停靠（默认）⇄ 悬浮窗，标题栏 ⧉/⇲ 一键切换 | ✅ |
| useFloatWindow hook：portal 渲染 + 标题栏拖动（⠿ 把手）+ 视口边界钳制 + resize 自适应 | ✅ |
| 右下角拖拽把手调节窗口大小（最小 260×120，放大钳制在视口内），尺寸随位置持久化 | ✅ |
| 悬浮卡 flex 窗口结构：标题栏/操作区固定，正文区域内部滚动 | ✅ |
| 视口 resize 钳制 200ms 防抖（防止面板动画瞬时尺寸写坏记忆位置） | ✅ |
| 形态与位置持久化（localStorage `nextframe-hint-float`），刷新/下次提示自动恢复 | ✅ |
| 悬浮时正文恢复满高，拖动不抢正文键盘焦点 | ✅ |
| 组件测试 10 例（HintCard.test.tsx：停靠默认/弹出/位置记忆/拖动/关闭/把手隐藏/尺寸恢复/缩放/最小钳制/防抖） | ✅ |

---

## v0.2.0 更新内容

### 记忆库模式（📚）
| 功能 | 状态 |
|------|:--:|
| 第三模式：前面章节全文上下文 + 小段输出 | ✅ |
| 上下文范围：从第 N 章到当前章（可配 1-50，默认从第 1 章） | ✅ |
| 光标位置 / 文档末尾两种上下文终点 | ✅ |
| 与提示模式共用 hintWordCount | ✅ |
| 章节数量滑块 + 一键选「全部章节」 | ✅ |
| 流式 + 非流式双路径 | ✅ |

### DeepSeek 硬盘缓存优化
| 功能 | 状态 |
|------|:--:|
| 解析 prompt_cache_hit_tokens / prompt_cache_miss_tokens | ✅ |
| HintResponse 新增 cache_hit_tokens / cache_miss_tokens 字段 | ✅ |
| 前端 HintCard 显示缓存命中率（🗄️ Cache: XX%） | ✅ |
| 后端日志打印缓存命中情况 | ✅ |
| 记忆库模式标注「DeepSeek 缓存优化」 | ✅ |
| SSE 流式路径也捕获缓存 token | ✅ |

### 章节编号规范化
| 功能 | 状态 |
|------|:--:|
| 5 位补全编号识别（00000-99999） | ✅ |
| 无合法前缀文件排除 + Toast 警告 | ✅ |
| 重复序号检测 + 按时间排序重命名建议 | ✅ |
| 中间缺失序号自动填充占位文件 | ✅ |
| 新建文件自动 00001_ 补全 | ✅ |
| /api/projects/validate — 诊断 gaps/dups/invalid | ✅ |
| /api/projects/repair — 填 gaps + 执行重命名 | ✅ |
| /api/projects/suggest-renames — 重命名建议 | ✅ |
| /api/scan 附带 invalid_files / has_invalid_files | ✅ |

### 交互修复
| 功能 | 状态 |
|------|:--:|
| 上下文范围切换改为清晰二选一按钮 | ✅ |
| LLM 自动补全选项对齐修复 | ✅ |
| QuickParams 嵌套 label 渲染修复 | ✅ |
| 后端错误信息国际化（zh/en） | ✅ |
| 记忆库无前缀文件提示精准化 | ✅ |

---

## v1.9 → beta 0.1.9 更新内容

### 多 LLM 提供商兼容
| 功能 | 状态 |
|------|:--:|
| 非 DeepSeek 接口兼容（OpenAI/Ollama/Groq） | ✅ |
| 环境变量支持 OPENAI_API_KEY / LLM_API_KEY | ✅ |
| Token 换算比可配置（0.2-2.0，适配不同分词器） | ✅ |
| API 地址自动补全 /v1/chat/completions（可开关） | ✅ |

### DeepSeek V4 支持
| 功能 | 状态 |
|------|:--:|
| 思考模式（thinking）开关 + 推理深度选择 | ✅ |
| reasoning_content 流式输出 + 折叠面板 | ✅ |
| 思考模式影响提示（temperature 忽略等） | ✅ |
| 思考模式 Token 预算倍增（×3~×5） | ✅ |

### 国际化
| 功能 | 状态 |
|------|:--:|
| i18next + react-i18next 中英文切换 | ✅ |
| 全部组件文本翻译（zh-CN/en JSON） | ✅ |
| 语言感知提示词（后端 prompt_service） | ✅ |
| Toast 消息 i18n key 动态翻译 | ✅ |
| 状态栏 EN/中 切换按钮 | ✅ |

### 配置 & 布局
| 功能 | 状态 |
|------|:--:|
| API 配置迁移到 .env（LLM_* 变量） | ✅ |
| .env 自动创建（从 .env.example） | ✅ |
| 前端设置双向同步 .env | ✅ |
| max_tokens 分离：提示/草稿独立配置 | ✅ |
| max_tokens 无上限约束，自由输入 | ✅ |

### 提示优化
| 功能 | 状态 |
|------|:--:|
| 提示流式输出（可开关） | ✅ |
| 提示字数直接控制（非 token） | ✅ |
| 推理过程流式展示（段落渲染） | ✅ |
| 提示记录保存推理内容（blockquote 格式） | ✅ |

### 草稿优化
| 功能 | 状态 |
|------|:--:|
| 后台生成（确认后弹窗关闭） | ✅ |
| 生成监视器（实时进度 + 推理，可随时调出） | ✅ |
| 必须达标停止（最多 5 轮续写） | ✅ |
| 字数「左右」模糊边界 | ✅ |
| max_tokens 提示/草稿分离 | ✅ |

### 数据管理
| 功能 | 状态 |
|------|:--:|
| 提示记录 ZIP 导出 | ✅ |
| API Key 明文/脱敏切换（眼图标） | ✅ |
| 推理过程与正文分离保存 | ✅ |

## ✅ 已完成

### 后端服务 (44 个 API 端点)

| 端点 | 方法 | 状态 |
|------|------|:--:|
| `/api/health` | GET | ✅ |
| `/api/config` | GET/PUT | ✅ |
| `/api/scan` | POST | ✅ |
| `/api/generate` | POST | ✅ |
| `/api/generate/stream` | POST | ✅ |
| `/api/hint` | POST | ✅ |
| `/api/hint/stream` | POST | ✅ |
| `/api/hint/memory` | POST | ✅ |
| `/api/hint/memory/stream` | POST | ✅ |
| `/api/hint/guidance` | POST | ✅ |
| `/api/hint/guidance/memory` | POST | ✅ |
| `/api/hint/guidance/stream` | POST | ✅ |
| `/api/hint/guidance/memory/stream` | POST | ✅ |
| `/api/files` | GET | ✅ |
| `/api/files/read` | GET | ✅ |
| `/api/files/save` | POST | ✅ |
| `/api/files/create` | POST | ✅ |
| `/api/files/rename` | POST | ✅ |
| `/api/drafts` | GET | ✅ |
| `/api/drafts/read` | GET | ✅ |
| `/api/hints/save` | POST | ✅ |
| `/api/hints` | GET | ✅ |
| `/api/hints/read` | GET | ✅ |
| `/api/hints/clear` | DELETE | ✅ |
| `/api/hints/export` | GET | ✅ |
| `/api/projects/create` | POST | ✅ |
| `/api/projects/default-path` | GET | ✅ |
| `/api/projects/list` | GET | ✅ |
| `/api/projects/validate` | POST | ✅ |
| `/api/projects/repair` | POST | ✅ |
| `/api/projects/suggest-renames` | GET | ✅ |
| `/api/llm/test` | POST | ✅ |
| `/api/system/open-folder` | POST | ✅ |
| `/api/shutdown` | POST | ✅ |
| `/api/backup/create` | POST | ✅ |

### 前端功能

| 功能 | 状态 |
|------|:--:|
| 双模式切换（提示/草稿） | ✅ |
| 三模式切换（提示/全文输入/草稿） | ✅ |
| 四模式切换（提示/全文输入/指导/草稿） | ✅ |
| F2 全局快捷键 + 200ms 防抖 | ✅ |
| 提示模式：光标续写 / 选中续写 | ✅ |
| 全文输入模式：前面章节全文上下文 + 小段输出 | ✅ |
| 提示流式输出（可开关） | ✅ |
| 推理过程展示（折叠面板，段落渲染） | ✅ |
| 草稿模式：后台生成 + 监视器 | ✅ |
| 草稿确认单（展示思考模式/推理参数） | ✅ |
| 文件管理：侧栏 + 新建/打开/保存 | ✅ |
| 项目选择界面 + 最近项目 | ✅ |
| 历史面板（提示+草稿，推理独立展示） | ✅ |
| 快捷参数面板（字数/章节数/上下文范围） | ✅ |
| 完整设置面板（LLM/.env/思考模式/全文输入） | ✅ |
| 草稿箱 + 打开文件夹 | ✅ |
| 提示记录 ZIP 导出 | ✅ |
| LLM 连接测试 | ✅ |
| 自动保存 (localStorage) | ✅ |
| 专注模式 | ✅ |
| 明暗主题切换 + 持久化 | ✅ |
| 字号调节 | ✅ |
| Session 计时 + 字数统计 | ✅ |
| 后端状态指示灯 + 重启 | ✅ |
| 毛玻璃工具栏/状态栏 | ✅ |
| 错误边界 | ✅ |
| 项目配置持久化 | ✅ |
| 提示记录文件化存储（含推理） | ✅ |
| 章节编号规范化（5位补全+验证+修复） | ✅ |
| DeepSeek 缓存命中显示 | ✅ |

### LLM 集成

| 功能 | 状态 |
|------|:--:|
| OpenAI 兼容 API | ✅ |
| 流式输出 (SSE) | ✅ |
| API Key 脱敏/明文切换 | ✅ |
| 模型 & 地址可配置 | ✅ |
| 多提供商环境变量支持 | ✅ |
| URL 自动补全（可开关） | ✅ |
| Token 换算比可配置 | ✅ |
| DeepSeek V4 思考模式 | ✅ |
| reasoning_content 流式 + 保存 | ✅ |
| max_tokens 提示/草稿分离 | ✅ |
| .env 配置双向同步 | ✅ |
| DeepSeek 硬盘缓存命中解析 + 前端显示 | ✅ |

### 启动器

| 功能 | 状态 |
|------|:--:|
| 一键启动 (npm run dev / start-all.bat) | ✅ |
| 自动检测安装依赖 | ✅ |
| 后端重启 | ✅ |

## ⏸️ 暂搁 / 📋 计划

| 平台 | 状态 | 说明 |
|------|:--:|------|
| Obsidian 插件 | ⏸️ | 核心逻辑已完成，待适配 Plugin API |
| VS Code 扩展 | 📋 | 计划复用共享层 |
| 桌面应用 (Tauri) | 📋 | 原生文件访问 + 系统托盘 |

## 📊 统计

| 指标 | 数值 |
|------|------|
| 后端 Python 文件 | 85 个（含 27 个测试文件与 runtime.py） |
| 前端 TypeScript/CSS 文件 | 66 个 TS/TSX + 18 个 CSS |
| 共享类型文件 | 3 个 |
| 总源文件 | 150+ 个 |
| API 端点 | 63 个 |
| 前端组件 | 21 个（另含 7 个组件单测文件；前端测试文件共 17 个） |
| 自定义 Hook | 10 个 |
| 测试用例 | 966 个（后端 704 / 前端 262） |
| 免安装发行版 | 见「当前状态」发行版行（0.3.16） |
| 编辑模式 | 4 个（💡提示 / 📚全文输入 / 🧭指导 / 📄草稿） |
