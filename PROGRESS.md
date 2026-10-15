# 下一帧 · 开发进度

**版本**: beta-0.3.2 | **更新日期**: 2026-10-14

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

### 后端服务 (31 个 API 端点)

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
| 后端 Python 文件 | 30 个（含 runtime.py） |
| 前端 TypeScript/CSS 文件 | 38 个 |
| 共享类型文件 | 3 个 |
| 总源文件 | 100+ 个 |
| API 端点 | 40 个 |
| 前端组件 | 16 个 |
| 自定义 Hook | 8 个 |
| 测试用例 | 361 个（后端 255 / 前端 106） |
| 免安装发行版 | 38.5 MB（zip 约 20 MB） |
| 编辑模式 | 4 个（💡提示 / 📚全文输入 / 🧭指导 / 📄草稿） |
