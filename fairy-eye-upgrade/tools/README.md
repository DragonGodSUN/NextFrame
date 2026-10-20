# 工具

三个可运行的小工具。除 `build_reference_assets.mjs` 用 Node 外，其余都只需要
**DSH 自带 Python**（含 Pillow 与 tkinter；项目运行时不依赖 Pillow）：

```powershell
$py = "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
```

## capture_frame.py — 抓当前实现的一帧

用来做升级前后的同参数对比，或看任意状态/尺寸。

```powershell
# 空闲，96 px，t=0.42 s
& $py fairy-eye-upgrade\tools\capture_frame.py --size 96 --clock 0.42 --out .\tmp\idle.png

# 思考态（预测中，上眼睑 + busy 故障周期）
& $py fairy-eye-upgrade\tools\capture_frame.py --size 128 --state thinking --out .\tmp\thinking.png

# 故障 blocks 的第 2 个脉冲，56 px，4× 最近邻放大（保留 Tk 硬边）
& $py fairy-eye-upgrade\tools\capture_frame.py --size 56 --state fault --mode blocks `
    --pulse 1 --scale 4 --out .\tmp\fault.png

# 关掉故障特效 / 调动画强度 / 浅色桌面
& $py fairy-eye-upgrade\tools\capture_frame.py --size 160 --no-glitch --intensity 1.4 --bg light --out .\tmp\calm.png
```

状态：`idle`（默认）/ `thinking` / `comforting` / `blink` / `transition`（state_age=0.05）/ `fault` / `fault-busy`。
参数：`--size 32–256`、`--clock`、`--intensity 0.4–1.6`、`--no-glitch`、`--bg dark|light`、`--scale`。

## layered_window_demo.py — 逐像素 alpha 可行性原型

Win32 分层窗口显示 Pillow 画的 RGBA 帧（真 alpha + 抗锯齿）。详见
[`../notes/layered-window-alpha.md`](../notes/layered-window-alpha.md)。

```powershell
# 256 px、2× 超采样、显示 3 秒；同时存一帧 RGBA 和一张桌面合成截图
& $py fairy-eye-upgrade\tools\layered_window_demo.py --size 256 --supersample 2 --duration 3 `
    --snapshot .\tmp\frame.png --screenshot .\tmp\proof.png

# 只测性能（会打印 avg/p95 帧时）
& $py fairy-eye-upgrade\tools\layered_window_demo.py --size 160 --duration 3
```

操作：点击窗口或按 Esc 提前关闭；`--duration` 秒后自动关闭。打印的 `frame time` 是
「Pillow 合成 + 降采样 + 预乘 + UpdateLayeredWindow」的整帧成本。

## build_reference_assets.mjs — 重建参考 SVG / HTML

需要 Node 18+，直接读取 `../refs/upstream/` 下的上游快照：

```powershell
node fairy-eye-upgrade\tools\build_reference_assets.mjs
```

输出：`refs/eye-main.svg`、`refs/eye-halo.svg`、`refs/eye-pulse.svg`、`refs/eye-stage.html`。
改了快照或想调整组合时重跑即可。

## 备注

- 这些工具都**不参与**应用运行与发行包构建。
- `capture_frame.py` / `layered_window_demo.py` 会短暂弹出置顶窗口（正常现象，自动关闭）。
- 生成物（`tmp/`、`out/`、`*.gif` 等）默认被 `.gitignore` 排除。
