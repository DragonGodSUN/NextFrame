# 下一帧 · 开发进度

**版本**: v1.8 | **更新日期**: 2026-07-01

## ✅ 已完成

### 后端服务 (14 个 API 端点)

| 端点 | 方法 | 状态 |
|------|------|:--:|
| `/api/health` | GET | ✅ |
| `/api/config` | GET/PUT | ✅ |
| `/api/scan` | POST | ✅ |
| `/api/generate` | POST | ✅ |
| `/api/generate/stream` | POST | ✅ |
| `/api/hint` | POST | ✅ |
| `/api/hint/stream` | POST | ✅ |
| `/api/files` | GET | ✅ |
| `/api/files/read` | GET | ✅ |
| `/api/files/save` | POST | ✅ |
| `/api/files/create` | POST | ✅ |
| `/api/drafts` | GET | ✅ |
| `/api/drafts/read` | GET | ✅ |
| `/api/hints/save` | POST | ✅ |
| `/api/hints` | GET | ✅ |
| `/api/hints/read` | GET | ✅ |
| `/api/hints/clear` | DELETE | ✅ |
| `/api/projects/create` | POST | ✅ |
| `/api/projects/default-path` | GET | ✅ |
| `/api/llm/test` | POST | ✅ |
| `/api/system/open-folder` | POST | ✅ |
| `/api/shutdown` | POST | ✅ |

### 前端功能

| 功能 | 状态 |
|------|:--:|
| 双模式切换（提示/草稿） | ✅ |
| F2 全局快捷键 + 200ms 防抖 | ✅ |
| 提示模式：光标续写 / 选中续写 | ✅ |
| 草稿模式：确认单 + 流式预览 | ✅ |
| 文件管理：侧栏 + 新建/打开/保存 | ✅ |
| 项目选择界面 + 最近项目 | ✅ |
| 历史面板（提示+草稿，标签切换） | ✅ |
| 快捷参数面板 | ✅ |
| 完整设置面板（项目/LLM/后端） | ✅ |
| 草稿箱 + 打开文件夹 | ✅ |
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
| 提示记录文件化存储 | ✅ |

### LLM 集成

| 功能 | 状态 |
|------|:--:|
| OpenAI 兼容 API | ✅ |
| 流式输出 (SSE) | ✅ |
| API Key 脱敏显示 | ✅ |
| 模型 & 地址可配置 | ✅ |
| Token 换算 (0.6 token/中文字符) | ✅ |
| 推理模型兼容 (content/reasoning_content) | ✅ |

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
| 后端 Python 文件 | 26 个 |
| 前端 TypeScript/CSS 文件 | 33 个 |
| 共享类型文件 | 3 个 |
| 总源文件 | 92 个 |
| 总代码量 | ~285 KB |
| API 端点 | 22 个 |
| 前端组件 | 15 个 |
