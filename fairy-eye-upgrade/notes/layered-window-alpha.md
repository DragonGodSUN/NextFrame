# 预研：Win32 分层窗口 + 逐像素 alpha

> 结论：**可行，已在本机跑通**。demo 见 [`../tools/layered_window_demo.py`](../tools/layered_window_demo.py)，
> 证据见 [`../refs/visual/layered-window-proof.png`](../refs/visual/layered-window-proof.png)
> （桌面文字透过半透明光晕可见）与 [`layered-window-frame.png`](../refs/visual/layered-window-frame.png)（RGBA 帧本身）。

## 1. 为什么必须换窗口

| 方案 | 结果 |
|------|------|
| Tk `-transparentcolor` | **二值透明**：每个像素要么完全显示、要么完全透明（色键色被抠掉） |
| Tk `-alpha` | 只能整窗统一透明度，不能逐像素 |
| Tk `stipple` | 本机实测被忽略（画成实心） |
| Canvas 抗锯齿 | 无（硬边） |
| **Win32 `WS_EX_LAYERED` + `UpdateLayeredWindow`** | **支持 32bpp ARGB，逐像素 alpha + 边缘抗锯齿** |

参考实现的柔和效果（径向渐变、masked 扫描线光晕、2.78× 半透明脉冲、flicker overlay）
都依赖 alpha，所以这是画质上限的关键。

## 2. 关键技术点

1. 窗口样式：`WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`，
   窗口类型 `WS_POPUP`，无边框；保持和现有悬浮球一样不抢焦点。
2. 画布：`CreateDIBSection`，`BITMAPINFOHEADER` 32bpp、**top-down**（`biHeight = -h`）、`BI_RGB`。
3. 像素格式：**预乘 alpha 的 BGRA**（`r*a/255` 等），`BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)`，
   `UpdateLayeredWindow(..., ULW_ALPHA)`。不预乘会出现亮边/白边。
4. 重绘：`SetTimer`（与现有 `_BALL_ANIM_MS = 60` 对齐），每次 `WM_TIMER` 重新画一帧、拷进 DIB、推给窗口；
   不要用 `WM_PAINT`（分层窗口不走 GDI 绘制）。
5. 内存与清理：`DeleteObject(dib)`、`DeleteDC(mem_dc)`、`ReleaseDC(screen_dc)`、
   `KillTimer`；`WM_DESTROY` 里 `PostQuitMessage`。
6. 只 `UpdateLayeredWindow` 时窗口本身不接收绘制；鼠标点击仍会收到 `WM_LBUTTON*`（除非 `WS_EX_TRANSPARENT`）。

## 3. demo 实测（本机，Windows 11，220–256 px）

| 尺寸 | 超采样 | 平均帧时 | p95 | 说明 |
|------|--------|----------|-----|------|
| 96 px | 3× | 7.8 ms | 8.6 ms | 全质量（光晕 + 扫描线 + 旋转睫毛） |
| 160 px | 3× | 21.8 ms | 26.1 ms | 全质量 |
| 256 px | 3× | 52.7 ms | 66.0 ms | 接近 60 ms tick 上限 |
| 256 px | 2× | **25.0 ms** | 28.8 ms | 推荐档：仍有抗锯齿，余量充足 |

> 帧时包含：Pillow 合成（旋转睫毛层 + 静态层 + 光晕）、降采样、预乘、`UpdateLayeredWindow`。
> 生产可进一步优化：静态层缓存、睫毛层只在 2× 画、只重绘变化区域、必要时降到 30 fps tick。

demo 还验证了：
- 半透明光晕下桌面文字可见（真 alpha，不是色键）；
- 点击关闭、Esc 轮询关闭、`duration` 自动关闭都正常；
- `SetProcessDPIAware` 后尺寸按物理像素，无模糊。

## 4. 与现有代码的接入设计（两种）

### A1 混合（推荐先做）

```
overlay thread
├─ Tk 隐藏/透明输入窗口（现有 _Ball：绑定点击/拖拽/滚轮/右键菜单/tooltip）
└─ Win32 分层视觉窗口（新）：WS_EX_TRANSPARENT，仅显示 RGBA 帧
```

- 视觉窗口 `WS_EX_TRANSPARENT` 让鼠标事件穿透到 Tk 输入层（或直接由 Tk 窗口处理）。
- 层级：视觉窗口以 `HWND_TOPMOST` 挂在输入窗口上方；输入窗口可用 `-alpha 0`（不可见但可点击）
  或保持完全透明色键（点击热区仍可命中）。
- 位置/尺寸/钳制复用 `_Ball` 现有逻辑，视觉窗口跟随移动。
- 风险：两个窗口的 z-order、DPI、拖动时同步、隐藏/显示需要一起处理。

### A2 全 Win32

- 分层窗口自己处理 `WM_LBUTTONDOWN/UP`、拖动、滚轮、右键；右键菜单可用隐藏的 Tk `Menu` 弹出。
- 最干净但交互面大（tooltip/二次确认/菜单勾选状态都要迁移）。

## 5. 生产化待办

- [ ] `server/attach/render/fairy_eye_rgba.py`：Pillow 版渲染器（超采样 2×，160 视口语义）。
- [ ] 静态层缓存（圆盘渐变、扫描线、光晕底图只算一次）。
- [ ] 每帧只重绘动态层（睫毛旋转、呼吸层、脉冲、故障切片）再合成。
- [ ] DPI/多显示器：沿用 `_virtual_screen_bounds` / `_clamp_into_bounds` 的规则。
- [ ] 回退：`WS_EX_LAYERED` 创建失败 / 非 Windows → 自动用现有 Tk 渲染。
- [ ] 打包：Pillow 进 `packaging/nextframe.spec` hiddenimports；`build-release.ps1` 体积提示更新。
- [ ] 测试：渲染器边界（0..size、alpha 非空）、尺寸扫描、模式回归；交互层人工冒烟清单。

## 6. 风险清单

| 风险 | 缓解 |
|------|------|
| 分层窗口与 Tk 窗口 z-order/焦点打架 | 先做 A1 原型，确认 `WS_EX_NOACTIVATE` + `TOPMOST` 行为 |
| 拖动时视觉窗口滞后 | 同一 tick 内先 `SetWindowPos` 再 `UpdateLayeredWindow` |
| 256 px 帧时超 tick | 2× 超采样 25 ms；禁用不必要的每帧全量重绘 |
| 高 DPI 下光栅模糊 | `SetProcessDPIAware` + 按物理像素渲染（demo 已做） |
| 打包体积/依赖 | Pillow 仅 Windows 发行版；`DEPENDENCIES.md` 记录 |
| Linux/macOS | 走 Tk 回退分支；配置文件可强制 `renderer=tk` |
| 版权 | 上游 Apache-2.0，保留 `LICENSE`/`NOTICE`；重写实现而非逐行翻译 |
