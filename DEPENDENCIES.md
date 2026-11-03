# 下一帧 · 依赖配置
# 首次运行 npm run dev 或 start-all.bat 会自动安装
# 以下列出全部依赖供手动检查

# ── Python 后端 ──
# pip install -r server/requirements.txt
#   fastapi>=0.115.0          Web 框架
#   uvicorn[standard]>=0.30.0  ASGI 服务器
#   httpx>=0.27.0             HTTP 客户端（LLM 调用）
#   tiktoken>=0.7.0           Token 计数
#   pydantic>=2.0.0           数据验证
#   python-dotenv             .env 环境变量加载
#   keyboard>=0.13.5          挂载运行：全局热键监听/按键注入
#   pyperclip>=1.8.0          挂载运行：剪贴板读写
#   Pillow>=10.0.0            挂载图标 RGBA 渲染（Fairy 之眼真半透明分层窗口，0.3.8+；
#                             缺失时自动回退 Tk 色键渲染）

# ── Node.js 根级 ──
# npm install
#   concurrently              前后端并行启动

# ── Node.js 前端 ──
# cd frontend && npm install
#   react>=19                 UI 框架
#   react-dom>=19             React DOM
#   @nextframe/shared         共享类型 & API Client (本地包)
#   vite                     构建工具
#   typescript               类型检查

# ── Node.js 共享层 ──
# cd shared && npm install
#   typescript               类型编译

# ── Node.js Obsidian 插件 (暂搁) ──
# cd obsidian-plugin && npm install
#   obsidian                 Obsidian API 类型
#   esbuild                  打包工具
