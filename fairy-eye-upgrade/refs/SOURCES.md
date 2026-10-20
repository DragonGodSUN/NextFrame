# 参考来源与许可

## 上游

| 项 | 值 |
|----|----|
| 仓库 | [Chengzhibense/Fairy-DSH](https://github.com/Chengzhibense/Fairy-DSH) |
| 目录 | `fairy-visual/dsh-fairy-visual` |
| 快照提交 | `d639887a386b0de6fef2e61c97dc268631854591`（`main`，2026-10-20 抓取） |
| 许可证 | Apache License 2.0（见 `upstream/LICENSE`、`upstream/NOTICE`） |
| 抓取方式 | GitHub API `git/blobs`（raw.githubusercontent 在本机超时）；文件内容原样保存 |

## 快照文件（`refs/upstream/`）

| 文件 | 上游路径 | 用途 |
|------|----------|------|
| `README-upstream.md` | `README.md` | 仓库说明/许可边界 |
| `LICENSE` / `NOTICE` / `THIRD_PARTY_NOTICES.md` | 同路径 | 许可与第三方声明（保留） |
| `package.upstream.json` | `fairy-visual/dsh-fairy-visual/package.json` | 插件包信息（原样，改名避免 Node 按 ESM 解析） |
| `mascot-geometry.js` | `src/client/mascot-geometry.js` | 几何常量与校验（disc/sclera/highlight/halo 半径比例） |
| `mascot-eye-svg.js` | `src/client/mascot-eye-svg.js` | 主 SVG：渐变、clipPath、故障切片、扫描线 |
| `mascot-effects-svg.js` | `src/client/mascot-effects-svg.js` | 独立光晕层（masked 扫描线场）+ 5 环脉冲层 |
| `mascot-style.js` | `src/client/mascot-style.js` | 全部 CSS keyframes：呼吸/睫毛/脉冲/眼睑/闪烁/故障 |
| `mascot-runtime.js` | `src/client/mascot-runtime.js` | 状态机、故障随机调度、transition 两段、flicker 计时 |
| `mascot-motion-clock.js` | `src/client/mascot-motion-clock.js` | 单一归一化 phase（1440 ms 周期） |
| `mascot-animation-speed-control.js` | `src/client/mascot-animation-speed-control.js` | 动画倍率 UI 逻辑 |
| `constants.js` / `mode-theme.js` | 同目录 | 常量/主题（light halo 色） |
| `visual-transitions.js` | 同目录 | 页面级过渡（低优先，仅备查） |
| `_download-index.json` | — | 文件名 → 上游路径/size/sha 的下载清单 |

> 这些文件只作为**阅读参考**。升级实现是独立重写（tkinter/Pillow），不直接复制上游代码；
> 若未来直接复用其中片段，必须保留 Apache-2.0 许可与 NOTICE 声明。

## 本目录生成的参考资产（`refs/`）

| 文件 | 内容 | 生成方式 |
|------|------|----------|
| `eye-main.svg` | 上游主眼 SVG（正常状态，隐藏故障/闪烁层，`.dsh-fairy-eye` scale(.9)） | `node tools/build_reference_assets.mjs` |
| `eye-halo.svg` | 上游 masked 扫描线光晕层 | 同上 |
| `eye-pulse.svg` | 上游 5 环脉冲层（static 一帧） | 同上 |
| `eye-stage.html` | 三层组合 + 上游 CSS；浏览器里直接看 lash 15 s / 呼吸 1.44 s / 脉冲 4 s / 思考·安抚 / threads 故障 | 同上，双击打开 |
| `visual/eye-stage.png` | `eye-stage.html` 的 headless Edge 截图（760×900） | `msedge --headless --screenshot` |
| `visual/layered-window-frame.png` | 分层窗口 demo 的 RGBA 帧（256 px） | `tools/layered_window_demo.py --snapshot` |
| `visual/layered-window-proof.png` | 桌面截图：文字透过半透明光晕（真 alpha 证据） | `tools/layered_window_demo.py --screenshot` |

## 已有视觉参考（不重复拷贝）

| 位置 | 内容 |
|------|------|
| `../../assets/fairy-eye/preview-reference.png` | 上游 SVG 用 resvg 渲染的 480 px 基准图 |
| `../../assets/fairy-eye/preview-vs-reference.png` | 参考 vs 当前实现并排（480/256/128 px） |
| `../../assets/fairy-eye/preview-states.png` | 当前实现的 8 种状态真实渲染 |
| `../../assets/fairy-eye/preview-sizes.png` | 32–256 px 八档 1:1 对照 |
| `../../assets/fairy-eye/preview-idle.gif` / `preview-thinking.gif` | 当前实现动图 |

## 素材投放区（`refs/inbox/`）

用户自己的截图、录屏、官方动画参考、想要的效果描述都放这里。约定：

- 文件名建议 `YYYYMMDD-来源-内容.png`，例如 `20261020-b站-眨眼特写.png`。
- 写一个同名 `.md` 说明"想看什么/哪里不对"更好。
- **`inbox/` 默认被 `.gitignore` 忽略**（官方游戏素材/录屏不随仓库分发）；
  需要入库的参考资料请先确认版权，再移到 `refs/` 下并在此登记。
