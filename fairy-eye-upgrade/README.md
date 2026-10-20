# Fairy 之眼 · 升级准备区

> 给「Fairy 之眼」（`fairy-eye`，当前默认动画模组）的下一次升级准备的工作区。
> 下个回合从这里开始：先读 [`NEXT-ROUND.md`](NEXT-ROUND.md)，五分钟即可接上上下文。

当前基线：**NextFrame beta-0.3.7**（提交 `9e3cde8`），后端 353 例 / 前端 121 例全绿；
`fairy-eye` 自 0.3.7 起是默认动画包，实现在
[`server/attach/packs/fairy_eye.py`](../server/attach/packs/fairy_eye.py)（661 行）。

## 这个区域里有什么

| 路径 | 用途 |
|------|------|
| [`NEXT-ROUND.md`](NEXT-ROUND.md) | **一页纸启动清单**：先读什么、先定什么、怎么跑、怎么验收 |
| [`refs/SOURCES.md`](refs/SOURCES.md) | 参考来源、许可证、上游提交号、每个文件的作用 |
| [`refs/upstream/`](refs/upstream/) | 上游 Fairy-DSH 的关键源码快照（Apache-2.0）+ LICENSE / NOTICE |
| [`refs/eye-main.svg`](refs/eye-main.svg) · [`eye-halo.svg`](refs/eye-halo.svg) · [`eye-pulse.svg`](refs/eye-pulse.svg) | 从上游源码生成的独立 SVG 参考层 |
| [`refs/eye-stage.html`](refs/eye-stage.html) | **浏览器里直接看上游动画**（睫毛 15 s / 呼吸 1.44 s / 脉冲 4 s / 思考·安抚 / threads 故障），离线可用 |
| [`refs/visual/`](refs/visual/) | 参考截图、实际渲染截图、分层窗口 demo 的 alpha 证据 |
| [`refs/inbox/`](refs/inbox/) | **你的投放区**：截图 / 录屏 / 想要的效果说明丢这里（默认不入库） |
| [`notes/current-implementation.md`](notes/current-implementation.md) | 现有 661 行实现的逐层拆解：几何、时序、近似取舍、性能、测试接入点 |
| [`notes/upgrade-candidates.md`](notes/upgrade-candidates.md) | 升级路线 A–F：逐像素 alpha / 纯 Tk 逼近 / 时序对齐 / 小尺寸 / 主题 / 结构，含取舍与里程碑 |
| [`notes/layered-window-alpha.md`](notes/layered-window-alpha.md) | **关键预研**：Win32 分层窗口逐像素 alpha 的可行性、demo 实测、生产化设计 |
| [`notes/open-questions.md`](notes/open-questions.md) | 下回合需要拍板的 6 个问题（含推荐默认值） |
| [`tools/`](tools/) | 可运行工具：画面抓帧、参考资产重建、分层窗口 demo |

## 已跑通的两件事（不是纸面方案）

1. **上游动画可在本机离线看**：打开 [`refs/eye-stage.html`](refs/eye-stage.html)（Edge/Chrome），
   睫毛旋转、四层呼吸、脉冲、思考/安抚眼形都在跑；截图见
   [`refs/visual/eye-stage.png`](refs/visual/eye-stage.png)。
2. **逐像素 alpha 的落地原型**：[`tools/layered_window_demo.py`](tools/layered_window_demo.py)
   用 `UpdateLayeredWindow` 显示 Pillow 画的 RGBA 帧，桌面文字能从半透明光晕里透出来
   （[`refs/visual/layered-window-proof.png`](refs/visual/layered-window-proof.png)）。
   实测渲染成本：96 px ≈ 7.8 ms、160 px ≈ 21.8 ms、256 px ≈ 53 ms（3× 超采样）；
   256 px 用 2× 超采样降到 ≈ 25 ms，仍满足 60 ms tick。

## 三条主路线（细节见 upgrade-candidates）

- **A. 换渲染后端**（推荐先评估）：Pillow + Win32 分层窗口，真 alpha、真抗锯齿，
  可 1:1 复刻上游的扫描线光晕 / 2.78× 脉冲 / 半透明故障。代价是要改窗口与交互架构，
  且 Pillow 会进入运行时依赖（发行包 +3~4 MB）。
- **B. 留在 Tk 内做增强**：不动架构，只对齐时序/缓动、加强故障切片、优化小尺寸。
  收益有限（alpha 根本缺口解决不了），但零风险、可立即做。
- **C. 两条腿走**：把绘制原语抽象成「Tk 后端 + Pillow 后端」，默认用 Pil，
  Windows 上启用分层窗口；其他平台/异常时回退 Tk。工作量最大，但可控。

## 约定

- 参考素材的版权与许可见 [`refs/SOURCES.md`](refs/SOURCES.md)：上游代码是 Apache-2.0，
  使用时要保留 `LICENSE` / `NOTICE`；`refs/inbox/` 里的官方游戏截图等仅作本地参考，
  **不要提交进仓库**（该目录默认被 `.gitignore` 忽略）。
- 本区域只放**升级准备**材料；真正的实现改动仍然落在 `server/attach/` 与
  `frontend/src/`，沿用现有 `BallPack` 接口与测试。
