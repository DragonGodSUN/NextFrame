# Fairy 之眼 · 预览资产

这里是动画模组 `fairy-eye`（「Fairy 之眼」）的**真实渲染**截图，不是手绘示意：
`render-preview.py` 在一个真实的 `tkinter.Canvas` 上调用动画包，再用 Pillow
截屏，所以图中的取舍（无抗锯齿、色键透明、虚线光晕）就是悬浮球实际的样子。
它也是应用内的**默认动画模组**（设置里可切回几何鱼 / 轨道环 / Fairy 妖精）；
设置面板的「动画强度」（0.4×–1.6×）与「显示故障特效」会分别对应
`PackContext.intensity` / `glitch`，下面的预览图使用默认值（1.0×、故障开）。

| 文件 | 内容 |
|------|------|
| `preview-states.png` | 八种状态：空闲呼吸 / 脉冲环 / 思考（预测中）/ 安抚（悬停）/ 故障 blocks / 故障 threads / 状态切换故障 / 眨眼闪烁 |
| `preview-sizes.png` | 32 / 40 / 56 / 72 / 96 / 128 / 160 / 256 px 八档预设（4×2 网格、1:1 实际像素居中，覆盖新的 32–256 可调范围） |
| `preview-motion-strip.png` | 从两个 GIF 各抽 5 帧，对比睫毛旋转、呼吸与思考闭眼 |
| `preview-idle.gif` | 4 秒空闲循环（12.5 fps） |
| `preview-thinking.gif` | 2.2 秒思考循环 |
| `preview-light.png` | 浅色桌面背景下的可读性 |
| `preview-reference.png` | **参考基准**：上游 Fairy-DSH 的 SVG 用 resvg 渲染（480px），用于比对轮廓 |
| `preview-vs-reference.png` | 参考（上）vs 本实现（下）在 480 / 256 / 128 px 的并排对比 |
| `render-preview.py` | 重新生成本实现的所有预览与 GIF |

## 重新生成

需要 `tkinter` 与 Pillow（仅生成预览需要，运行时不需要）。DSH 自带 Python
两者都有：

```powershell
& "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe" `
  assets\fairy-eye\render-preview.py
```

`preview-reference.png` / `preview-vs-reference.png` 由
`@resvg/resvg-js` 渲染上游 SVG 后与本实现拼接（resvg 只在生成对比图时需要，
不是项目依赖）。

## 参考与取舍

视觉与动画节奏复刻自 DSH 插件套件 **Fairy-DSH** 的大眼舞台
（[Chengzhibense/Fairy-DSH](https://github.com/Chengzhibense/Fairy-DSH)，
`fairy-visual/dsh-fairy-visual/src/client/mascot-eye-svg.js` /
`mascot-style.js` / `mascot-runtime.js` / `mascot-geometry.js`，Apache-2.0）。

`server/attach/packs/fairy_eye.py` 是独立重写的 tkinter 版本，不是复制上游
代码。轮廓与节奏直接取自上游几何常量与运行时代码：

- 圆盘 68 / 白眼 48 / 灰蓝层 33 / 白层 24.15 / 虹膜 23.5 / 瞳孔 16 / 高光 11
  （160 视口），眼睛整体再乘 `.9`；
- 睫毛 = 深色圆 ∪ 旋转圆角方块（15 秒一圈），方块圆角在 Tk 里用八边形倒角近似；
- 呼吸 1.44 秒，四层相位差 45 / 90 / 180 ms；高光跟随第二层缩放；
- 思考 / 安抚眼睑直接由参考 clipPath 的二次曲线与 CSS transform 推导；
- 状态切换后的 0.26 秒按参考播放 threads→blocks→threads 的三段故障。

受挂载运行窗口限制，以下效果做了近似（文件头有完整说明）：

- **没有 alpha 通道**：外发光、脉冲环用预混合色 + 虚线（dash）实现，
  虚实之间的空隙才是真正的透明像素；
- 本机 Tk 实测**忽略 stipple**（`-stipple` / `-outlinestipple` 都画成实心），
  所以没有采用点阵透明的常见做法；
- 参考的**横向扫描线光晕场**在 Tk 里会变成一格格点阵，因此改用两圈虚线光环近似；
- 圆盘的**线性渐变**用横向弦带绘制；巩膜与高光的**径向光晕**按 SVG 的
  渐变 stop 采样成多层预混合色；
- 参考里 2.78× 的脉冲环在 32–256 px 的悬浮球里会立刻出框，因此压缩成
  贴住盘缘的一圈脉冲；扫描线也只画在盘面/睫毛/眼睑上，避免把巩膜画成条纹；
- 参考的 threads / blocks 故障依赖 SVG clipPath 复制五条位移切片；Tk 没有
  裁剪路径，改成「整体抖动 + 按巩膜/虹膜/瞳孔弦线重绘的横向位移切片」；
- Tk Canvas 没有抗锯齿，边缘比参考硬；44–56 px 下会关闭脉冲与盘外光环。
