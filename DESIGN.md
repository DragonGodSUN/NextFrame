# 下一帧 · 进一步开发设计意见

> **方向**：架构重构与代码质量 + 产品功能演进
> **更新日期**：2026-07-06
> **基于**：通读 server（13 router / 8 service / 3 model）、frontend（App.tsx 722 行 + 16 组件 + i18n）、shared 类型层、PROGRESS.md / DEPENDENCIES.md / .env.example，以及 git 历史。

---

## 目录

- [一、现状诊断](#一现状诊断问题的根因不是症状)
- [二、架构重构方案](#二架构重构方案代码质量)
- [三、产品功能演进方案](#三产品功能演进方案)
- [四、建议执行顺序](#四建议执行顺序优先级排序)
- [五、待拍板的取舍点](#五待拍板的取舍点)

---

## 一、现状诊断（问题的根因，不是症状）

### 🔴 P0 架构问题

#### 1. 前端 App.tsx 是上帝组件（722 行）

`frontend/src/App.tsx` 一个组件同时持有：F2 三模式调度、文件 CRUD、自动保存/备份定时器、Ctrl+S/Ctrl+H 快捷键、字号、专注模式、记忆库/提示/草稿三套流式回调……

- 后果：任何改动都要读 700 行才能定位，`handleF2`（`App.tsx:236`）一个 `useCallback` 依赖 11 个状态，极易产生闭包陈旧值 bug（已能看到多处 `eslint-disable react-hooks/exhaustive-deps`）。
- 根因：缺少业务逻辑与视图的分层。

#### 2. 后端三处重复的 LLM 调用逻辑

- `server/services/generate_service.py:51` `_call_llm()`（非流式草稿）
- `server/routers/stream_router.py:24` `_stream_llm()`（流式草稿/提示/记忆库）
- `server/services/hint_service.py:43` 内联 httpx（非流式提示/记忆库）

三处都重复：payload 构建、`thinking` / `reasoning_effort` 注入、`prompt_cache_hit_tokens` 解析、错误信息拼接。改一处（如支持新 provider）要改三处。

- 根因：没有 `LLMClient` 抽象层。

#### 3. 配置三源且同步脆弱

| 来源 | 存储内容 | 位置 |
|------|---------|------|
| `config.json` | 非 LLM（draft_word_count 等 4 字段） | `~/.nextframe/config.json` |
| `.env` | LLM（key/url/model/thinking/max_tokens） | 项目根目录 |
| `localStorage` | 项目级参数 + 主题 + backendUrl | 浏览器 |

- `config_service.load_config()`（`server/services/config_service.py:40`）每次请求都重读 .env + 重算 `normalize_llm_url`，fallback 链复杂（`DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `LLM_API_KEY`）。
- 前端 `loadProjectConfig`（`frontend/src/api/projectStore.ts:60`）存了 `hintWordCount` / `temperature`，但后端 `NON_LLM_FIELDS`（`config_service.py:21`）不包含这些——**前后端字段集不一致**。

### 🟡 P1 工程债

#### 4. 草稿生成无任务模型

`server/routers/generate_router.py` 是单次阻塞请求 + 最多 6 轮串行 `_call_llm`（`generate_service.py:146`）。无 `task_id`、无取消、刷新页面即丢失。前端只能靠 `generating` 布尔位猜状态。`DraftMonitor` 实际是"打开就查一次"，不是真进度。

#### 5. 完全无测试

`reasonix.toml` 记录的"验证"全是手敲 import + ad-hoc httpx 脚本。prompt 模板、章节扫描/编号、token 估算这些**纯函数**最该有单测却一个都没有。重构无安全网。

#### 6. 提示词系统过于简陋

`server/services/prompt_service.py` 仅 7 个写死的模板字符串，无变量、无项目级 override。写作工具的核心竞争力应是 prompt 工程的灵活度——目前是全项目最薄弱处。

#### 7. 全局 hack 与硬编码

- `(window as any).__nf_reload_files?.()`（`App.tsx:141` 等）—— 用 window 全局函数做跨组件通信
- `'新章节'`（`App.tsx:139`）、`'💾 已保存：'`（`App.tsx:154`）、`'⏳ 正在生成续写草稿…'`（`App.tsx:470`）等中文硬编码散落 App.tsx（i18n 做了一半）
- `print()` 调试残留遍布 services（应换 logging）

### 🟢 P2 隐患

#### 8. 安全

- CORS `allow_origins=["*"]`（`main.py:39`）
- `/api/files/read?file_path=` 与 `/api/system/open-folder` 无路径边界校验（任意文件读取/目录遍历）
- API Key 明文存 `.env`

#### 9. 估算失真

`scan_service.py:18` 注释说 DeepSeek 用 `cl100k_base`，但已加 `token_ratio`（0.2-2.0）软补偿，仍是猜。`MAX_CONTEXT_TOKENS=1_000_000`（`generate_service.py:13`）硬编码，不同模型窗口差异大。

#### 10. Obsidian 插件

`obsidian-plugin/` 半成品骨架已在仓库（main.ts / settings.ts / ConfirmModal.ts），但与 web 端零复用——再不抽取共享层，会变成第二套要维护的代码。

---

## 二、架构重构方案（代码质量）

### 重构 1：前端 — 拆 App.tsx，引入 hooks 分层

把 App.tsx 的副作用按领域抽成自定义 hooks，组件只做渲染：

```
frontend/src/hooks/
├── useEditor.ts          # 编辑器文本、dirty、字号、光标位置
├── useFileManager.ts     # 文件 CRUD + 保存逻辑（吸收现有 handleFileSelect/NewFile/saveFile）
├── useHintGeneration.ts  # 三模式 F2 调度（吸收 handleF2，按 mode 分派）
├── useAutoPersist.ts     # 合并 useAutoSave + 自动备份定时器
└── useShortcuts.ts       # F2/Ctrl+S/Ctrl+H/Esc 统一注册
```

- `useHintGeneration` 内部按 `mode` 调用 `runHintMode()` / `runMemoryMode()` / `runDraftMode()` 三个子函数，每个 ≤50 行。
- 移除 `(window as any).__nf_reload_files`，改用 FileSidebar 通过 context 订阅的 `reloadKey` 或 lift state up。
- **目标：App.tsx < 200 行，只剩布局编排。**

### 重构 2：后端 — 统一 LLMClient 抽象

新建 `server/services/llm_client.py`，把三处重复逻辑收敛：

```python
class LLMClient:
    def __init__(self, cfg: ConfigData): ...

    async def complete(self, system, user, *, max_tokens, temperature,
                       stream=False) -> LLMResponse | AsyncIterator[LLMChunk]:
        # 统一 payload 构建 + thinking 注入 + cache 解析
```

- `generate_service` / `hint_service` / `stream_router` 全部改为依赖注入 `LLMClient`。
- 缓存解析、`reasoning_content` 处理、provider 差异（OpenAI vs DeepSeek vs Ollama）集中一处。
- 为 provider 适配（如 Ollama 不返回 cache 字段、OpenAI 用 `reasoning` 而非 `reasoning_content`）留出单一扩展点。

### 重构 3：配置统一 — 单一真相源

- **后端**：`ConfigData` 扩展为完整配置（含项目级参数），持久化到 `~/.nextframe/config.json` + 每项目 `<project>/.nextframe.json`。`.env` 只保留 LLM 密钥（敏感）。
- **前端**：`localStorage` 只存 UI 偏好（主题、字号、backendUrl），业务配置全部以后端为准，启动时 `GET /api/config` 拉取。
- 消除前后端字段集不一致——`shared/src/types.ts` 作为唯一契约（已存在，需补全 `memoryStartChapter` / `hintStreaming` 等字段）。

### 重构 4：草稿生成引入任务模型

- 新增 `server/tasks/` 内存任务表（单机够用，无需 Celery）：`{task_id, status, progress, text, reasoning, error}`。
- `POST /api/generate` 立即返回 `task_id`，后台 `asyncio.Task` 执行多轮续写，逐轮上报进度。
- `GET /api/tasks/{id}/stream`（SSE）推进度；`POST /api/tasks/{id}/cancel` 取消。
- 前端 DraftMonitor 订阅 task stream，显示真实轮次进度。

### 重构 5：补测试安全网（优先纯函数）

```
server/tests/
├── test_scan_service.py    # 章节编号解析/排序/gap/duplicate（纯逻辑，最高 ROI）
├── test_prompt_service.py  # 模板渲染 + 语言回退
└── test_llm_client.py      # 用 respx mock httpx

frontend/src/**/*.test.tsx  # useHintGeneration 分派逻辑、streamFromBackend 解析
```

**目标：重构前先给核心纯函数铺测试，再做上面 4 项重构。**

---

## 三、产品功能演进方案

### 功能 A：项目级「写作设定」（最高优先级写作增强）

**痛点**：当前 prompt 只有"续写 N 字"，模型对角色性格、文风、世界观一无所知，导致续写"形似神不似"。

**方案**：每个项目根目录新增 `.nextframe/设定.md`（YAML front matter + Markdown），结构：

```yaml
---
title: 我的小说
genre: 玄幻
style: 古典白话，短句为主，多用环境描写
taboos: [现代词汇, 网络用语]
characters:
  - name: 林晚
    personality: 外冷内热，话少
---
```

- `_build_context()`（`generate_service.py:17`）/ `_build_memory_context()`（`hint_router.py:38`）在章节文本前自动注入设定作为 system prompt 的一部分。
- 前端 SettingsPanel 增加「写作设定」编辑区（Markdown 编辑器）。
- 与 DeepSeek 硬盘缓存天然契合——设定是稳定前缀，cache 命中率会显著提升。

### 功能 B：提示词模板可自定义

- `prompt_service.py` 的 7 个模板改为可在「设置 → 提示词」中编辑，存到项目 `.nextframe/prompts.json`。
- 支持变量占位符：`{words}` `{chapters}` `{style}` `{character}`。
- 内置模板作为默认值，用户可重置。
- 进阶：为不同场景预设多套模板（战斗/对话/景色/心理），F2 时快速切换。

### 功能 C：多版本提示对比（"再来一次"）

- 提示卡增加「🎲 换一个」按钮：相同上下文 + 提高 temperature 重抽，保留最近 3 个版本横向对比。
- 强化"灵感发生器"定位——核心交互仍是 F2，但给"不满意"一个低成本出口。

### 功能 D：选中文本改写/润色模式

- 当前「单句模式」只续写。扩展为：选中文字后右键/快捷键 → 「改写」「润色」「换种语气」「缩写」「扩写」。
- 复用现有 stream 基础设施，新增 prompt_key（rewrite/polish/...），输出仍走 HintCard（不进正文）。
- 这是"主权归作者"理念的延伸——AI 帮你打磨，但落笔仍是你。

### 功能 E：大纲/章节卡片视图

- FileSidebar 升级：除文件列表外，增加「大纲视图」，每章抽取首段或用户标注的摘要作为卡片。
- 既辅助导航，也为记忆库模式提供"只读摘要"的轻量上下文选项（避免每次喂全部章节）。

---

## 四、建议执行顺序（优先级排序）

| 阶段 | 内容 | 价值 | 风险 |
|------|------|------|------|
| **第 1 步** | 重构 5（测试）+ 重构 2（LLMClient） | 先铺安全网再动核心 | 低 |
| **第 2 步** | 功能 A（写作设定） | 用户感知最强的写作质量提升 | 低，纯增量 |
| **第 3 步** | 重构 1（拆 App.tsx）+ 重构 3（配置统一） | 解除前端债务，为后续功能腾空间 | 中，需测试护航 |
| **第 4 步** | 功能 B（自定义 prompt）+ 功能 C（多版本对比） | 提升 prompt 灵活度，强化核心体验 | 低 |
| **第 5 步** | 重构 4（任务模型）+ 功能 D（改写模式） | 草稿可靠化 + 扩展交互面 | 中 |
| **第 6 步** | 功能 E（大纲视图）+ Obsidian 插件复活 | 横向扩展 | 中 |

**核心原则**：每一步都保持"绿色"——先测试再重构，重构与功能交替进行，避免一次性大改导致回归。

---

## 五、待拍板的取舍点

1. **桌面化是否提上日程？**
   Tauri 化能解决 CORS / 路径越权 / 明文 key 等安全问题，同时获得原生文件访问，但会改变部署形态。若要做，建议在第 3 步重构配置时一并考虑。

2. **是否坚持"纯 web + 本地 Python 后端"形态？**
   这决定了上面 P2 安全项（路径校验、CORS）是"加校验"还是"换形态"。

3. **Obsidian 插件复活优先级？**
   若要复活，shared 层的抽取（LLMClient、prompt 模板、章节扫描）应提前到第 1 步一起做，避免重复实现。
