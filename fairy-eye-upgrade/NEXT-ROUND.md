# 下回合启动清单（Fairy 之眼升级）

目标：把默认动画包 `fairy-eye` 升到「真半透明 + 抗锯齿 + 更接近上游」的版本。
本页只放**开始干活需要的最小信息**；细节都在 `notes/` 里。

## 0. 先看三份文件（约 10 分钟）

1. [`notes/current-implementation.md`](notes/current-implementation.md) — 现在画的是什么、怎么画的、哪里是近似。
2. [`notes/upgrade-candidates.md`](notes/upgrade-candidates.md) — 六条路线与推荐组合。
3. [`notes/open-questions.md`](notes/open-questions.md) — **先找用户拍板 6 个问题**，别直接开写。
   同时打开 [`refs/eye-stage.html`](refs/eye-stage.html) 看一眼上游动画长什么样。

## 1. 开工前必须先定的决策

| # | 问题 | 推荐默认 |
|---|------|----------|
| Q1 | 升级范围：只 fairy-eye 一个包，还是顺手抽双后端 | 先只 fairy-eye，抽象留给 M2 |
| Q2 | 是否接受 Pillow 进运行时依赖（发行包 +3~4 MB） | 接受（仅 Windows 发行版；预览工具已依赖 Pillow） |
| Q3 | 窗口方案：混合（Tk 管输入 + 分层窗口只管画）还是全 Win32 | 先做混合，风险低、可回退 |
| Q4 | 是否保留 `fairy-eye` id 直接替换，还是新 id `fairy-eye-hd` | 直接替换 + 配置开关回退旧渲染，不新增 id |
| Q5 | 保真目标：1:1 复刻上游，还是「神似 + 小尺寸更清晰」 | 先 1:1（有上游 SVG 可比），小尺寸单独优化 |
| Q6 | 动画参数：沿用现有 intensity 0.4–1.6，还是改成上游的 .7/1/1.5 三档 | 沿用现有连续倍率，映射到上游节奏 |

## 2. 起步任务（按推荐路线）

**M1 — 渲染后端（Pillow 画一帧）**
- [ ] 新建 `server/attach/render/fairy_eye_rgba.py`，用 Pillow 画 160 视口（超采样 2~3×），
      输出 RGBA；形状/时序照 `refs/upstream/mascot-eye-svg.js`。
- [ ] 先不接窗口：离线出 PNG，和 [`refs/visual/eye-stage.png`](refs/visual/eye-stage.png)
      逐层对（圆盘 / 睫毛 / 巩膜光晕 / 虹膜层 / 高光 / 扫描线 / 光晕场）。
- [ ] 加纯函数测试：边界 0..size、alpha 通道非全 0、尺寸扫描 32–256 全过。

**M2 — 窗口与交互（混合方案）**
- [ ] `overlay.py` 加 `LayeredBallWindow`（参考 [`tools/layered_window_demo.py`](tools/layered_window_demo.py)）：
      `WS_EX_LAYERED|TOPMOST|TOOLWINDOW|NOACTIVATE`，`UpdateLayeredWindow` 推帧，60 ms tick。
- [ ] 把现有 Tk 窗口降级为「输入层」（`-alpha 0` 或移到视觉窗口下方），保留点击/拖拽/滚轮/右键菜单/提示。
- [ ] 位置记忆、多显示器钳制、隐藏/显示、退出清理照旧；关闭视觉窗口不得影响热键。
- [ ] 失败回退：分层窗口创建失败 → 自动退回现有 Tk 渲染（配置里可强制）。

**M3 — 保真与打磨**
- [ ] 光晕：上游的 masked scanline field（`refs/upstream/mascot-effects-svg.js` 的 `HALO_LINES`）
      用 Pillow 生成一次静态底图 + 每帧叠呼吸变化。
- [ ] 脉冲：5 层同心圆 + opacity keyframes，恢复 2.78× 但按窗口裁切（上游用 3× viewport）。
- [ ] 故障：threads 用「逐行随机位移」（Pillow 切片重绘），blocks 用 5 条切片 + 交替极性；
      调度改成上游的 2.3–4.6 s 随机、threads 4 脉冲 30–42 ms、blocks 2–4 脉冲 56–104 ms。
- [ ] 眨眼/闪烁：用真 alpha overlay（155–255 ms，峰值 opacity 0.026–0.048），替换现在的调色板提亮。
- [ ] 32–40 px：单独简化档（无光晕场、无脉冲、睫毛减层），保证不糊。
- [ ] 性能：256 px 目标 ≤ 60 ms/帧（实测 2× 超采样 ≈ 25 ms，有余量）。

**M4 — 验收与发布**
- [ ] 后端全量 + 前端 121 例全绿；新增 RGBA 渲染器测试。
- [ ] 截图对比：`tools/capture_frame.py` 同参数 before/after，人工过一遍。
- [ ] 0.3.8 发版（版本号四处同步，见 PROGRESS 坑位 #20）。

## 3. 常用命令

```powershell
# 开发（后端 :8001 + 前端 :5173）
npm run dev

# 测试
npm run test:backend
npm run test:frontend

# 抓一帧现有实现（任意状态/尺寸/强度）
$py = "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
& $py fairy-eye-upgrade\tools\capture_frame.py --size 96 --clock 0.42 --out .\tmp\idle.png
& $py fairy-eye-upgrade\tools\capture_frame.py --size 56 --state fault --mode blocks --scale 4 --out .\tmp\fault.png

# 看上游实时动画：直接浏览器打开
start fairy-eye-upgrade\refs\eye-stage.html

# 分层窗口 alpha demo（3 秒，可截图取证）
& $py fairy-eye-upgrade\tools\layered_window_demo.py --size 256 --supersample 2 --duration 3 ``
    --snapshot .\tmp\frame.png --screenshot .\tmp\proof.png

# 重新生成参考 SVG / HTML（改了 refs/upstream 之后）
node fairy-eye-upgrade\tools\build_reference_assets.mjs
```

## 4. 验收标准（Definition of Done）

- 视觉：与上游 SVG 渲染（`assets/fairy-eye/preview-reference.png`）并排，轮廓/配色/节奏无明显差异；
  光晕在深色桌面上有连续透明度过渡（不再是虚线环）；32/40 px 仍能认出是 Fairy 之眼。
- 行为：点击/拖拽/滚轮/右键菜单/悬停提示/位置记忆/退出全部与 0.3.7 一致；不抢焦点。
- 性能：256 px 平均帧时 ≤ 60 ms，32 px ≤ 10 ms（参考 0.3.7 的 4.9 / 14.3 ms）。
- 回退：分层窗口不可用时自动回 Tk 渲染，应用不崩。
- 打包：`npm run build:release` 通过，exe 冒烟（`/api/health` + 动画包列表）正常。

## 5. 风险与回退

| 风险 | 处理 |
|------|------|
| 分层窗口 + Tk 菜单/提示交互冲突 | 先做混合方案；保留旧渲染开关，一配置回退 |
| Pillow 进运行时依赖 | PyInstaller 已能处理；发行版体积 +3~4 MB，`DEPENDENCIES.md` 说明 |
| 跨平台（macOS/Linux） | 分层窗口仅 Windows；其他平台走 Tk 回退分支 |
| 高 DPI / 多屏 | demo 已用 `SetProcessDPIAware`；生产按 `_virtual_screen_bounds` 同规则钳制 |
| 性能回退（256 px） | 2× 超采样实测 25 ms；必要时缓存静态层、只重绘变化区域 |
| 改动破坏现有契约测试 | `test_attach_ball.py` 的 4 模组 × 8 尺寸契约继续跑；新渲染器另加单测 |
