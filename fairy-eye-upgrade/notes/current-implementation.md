# 现有实现拆解：`fairy-eye`

> 对象：[`server/attach/packs/fairy_eye.py`](../../server/attach/packs/fairy_eye.py)（661 行，`id="fairy-eye"`，0.3.7 起为默认模组）
> 所有"上游"指 Fairy-DSH `fairy-visual/dsh-fairy-visual`（Apache-2.0，快照见 `../refs/upstream/`）。

## 1. 它在系统里怎么跑

```
_overlay 线程 (tkinter mainloop)
  └─ _Ball (overlay.py)
       ├─ 60 ms ticker：_anim_clock += Δt × intensity；phase += 步进 × intensity
       ├─ 窗口：Toplevel + overrideredirect + topmost + -transparentcolor
       ├─ Canvas 每帧 delete("all")
       └─ PackContext(...) → pack.draw(ctx)      ← 本文件
```

- **无状态 painter**：`draw` 不缓存跨帧状态；慢周期一律读 `ctx.clock`（`time.monotonic()` 累计 × intensity），
  状态切换用 `ctx.state_age`（`_Ball._busy_changed_at` 起算），故障开关 `ctx.glitch`，强度 `ctx.intensity`。
- 交互与状态：`busy`（挂载预测 **或** 网页 F2/草稿流式）、`hover`（0→1 三步 tween）、`pressed`、`blinking`（每 70–120 tick 闪 2 帧）、
  `pressed` 缩放 0.965，`hover` 放大 1.03。
- 主题：Catppuccin dark/light 两套 palette 会传进来，**但本包完全没用**（固定 Fairy 蓝），
  颜色只走 `attach.colors.blend()` 预混合，禁止输出透明键色 `#010203`。

## 2. 几何（上游 160 视口 → 0..1 归一化）

| 元素 | 上游 | 本地常量 | 状态 |
|------|------|----------|:--:|
| 外圆盘 | r=68, stroke 1.2 | `_DISC_R=.425` / `_DISC_RIM_W=.0075` | ✅ |
| 睫毛圆 | r=51.75 | `_LASH_R=.3234375` | ✅ |
| 睫毛方块 | 86×86, rx=2, 先静态 rotate(3°) 再整组转 | `_LASH_HALF=.26875` / `_LASH_BEVEL=.0125`（八边形倒角） | ✅（少了 3° 初始角） |
| 巩膜 | r=48，整体 ×.9 | `_SCLERA_R=.3 × _EYE_SCALE(.9)` | ✅ |
| 巩膜光晕 | r=56 径向渐变 7 stop | `_SCLERA_HALO_R=.35` + 14 层预混环 | ⚠️ 近似 |
| 灰蓝层 | r=33 `#9daee0` | `_LAYER3_R=.20625` | ✅ |
| 白眼层 | r=24.15 `#eef0f5` | `_LAYER2_R=.1509375` | ✅ |
| 虹膜 | r=23.5 `#317bcf` | `_IRIS_R=.146875` | ✅ |
| 内圈描边 | r=16.6, stroke .1, `#f5f8fd` | —（第二轮删掉，参考里几乎不可见） | ⚠️ 省略 |
| 瞳孔 | r=16 `#3b3d8a` | `_PUPIL_R=.1` | ✅ |
| 高光 | 中心 (98,100.5), r=11, halo 18 | `_HIGHLIGHT_X/Y/R/HALO_R` | ✅ |
| 盘外光晕 | r=79 径向渐变 + masked 扫描线场 | 两圈虚线环 (r .445/.478)，仅 ≥96 px | ⚠️ 近似 |
| 扫描线 | 4×4 pattern，1px，opacity .055，组 .42，盖在盘面 + 眼睛上 | 逐行实线，色 `blend(_DISC_MID,_HALO,.05)`，只盖盘/睫毛，不盖眼睛 | ⚠️ 有意偏离 |
| 故障切片 | 5 条 clipPath（y=12/37/65/91/121，高 25/28/26/30/27） | 无 clip，按眼层重绘弦线位移 | ⚠️ 近似 |

## 3. 时序（上游 CSS/JS 常量 vs 本地）

| 动画 | 上游 | 本地 | 差异 |
|------|------|------|------|
| 睫毛旋转 | 15 s/圈，linear；方块初始 3° | `clock/15×360°` | 无初始 3°；方向/速度一致 |
| 呼吸 | 1.44 s（.72 s alternate），cubic-bezier(.72,0,.28,1) | `_breathe` 1.44 s，smoothstep（三角²·(3−2t)） | 节奏一致，缓动曲线略不同 |
| 四层缩放 | 巩膜 .985→.91；层3 1→.90；层2 1→.87；层1 1→.85 | 同左 | ✅ |
| 层间相位 | 0 / −45 / −90 / −180 ms | `_LEAD` 同值 | ✅ |
| 脉冲 | 4 s，scale .98→2.78，opacity 0→.72(5%)→.52(12%)→.19(20%)→0(27%)，窗体内 3× viewport | `_PULSE_CYCLE=4`，只画前 27%，半径压到 .428→.486，虚线随透明度变密 | ⚠️ 幅度/形态近似 |
| 故障调度 | 2.3–4.6 s 随机，threads/blocks 交替 | idle 4.6 s / busy 3.2 s 固定周期 + 确定性噪声 `_rand` | ⚠️ 可重复但非随机 |
| threads | turbulence 位移，scale 17–29（idle）/30–46（transition），4 脉冲，间隔 30–42 ms | 整体抖动 + 4 行弦线位移 ±(.035) | ⚠️ 幅度小很多 |
| blocks | 5 切片，位移 1.4–3（idle）/4.2–6.8（transition），2–4 脉冲，间隔 56–104 ms | 3 条切片，±.08 | ⚠️ 幅度小很多 |
| 状态切换 | 2 段：2×threads，然后 6×（前 2 blocks + threads），间隔 40 ms，尾 28 ms | `state_age<.26`：8 段，按 threads→blocks→threads | ⚠️ 近似 |
| 闪烁 | 155–255 ms overlay，峰值 opacity .026–.048；间隔 1.75–3.6 s | 眨眼 2 帧整帧调亮 +.12×intensity；间隔 4.2–7.2 s | ⚠️ 亮度强、时长近似 |
| 眼睑 | thinking：`translateY(14.5) scaleY(.55)`→`translateY(15.5)`；comforting：`translateY(-4)`→`(4)`，.72 s alternate | `_lid_polygon` 求交 + 多边形填充 + 逐行扫描线 | ✅ 形似 |
| 动画倍率 | CSS var `--dsh-fairy-steady-rate`，预设 .7 / 1 / 1.5 | `intensity` 0.4–1.6 连续，同时缩放 phase 与 clock | 本地更自由 |

## 4. 颜色

| 角色 | 色值 |
|------|------|
| 圆盘渐变 | `#4053f0` → `#3045dc`(.54) → `#3d50c8` |
| 白边 | `#f2fbff` |
| 睫毛/眼睑 | `#2b3388` |
| 巩膜 | `#eef0f5` |
| 灰蓝层 | `#9daee0` |
| 虹膜 | `#317bcf` |
| 瞳孔 | `#3b3d8a` |
| 高光 | `#f5f8fd` |
| 扫描线/脉冲 | `#c9f8ff` |
| 盘外光晕 | `#c9efff` |

hover / pressed / 闪烁都通过 `_tint()` 向白色混合实现（最多 +0.45），因为色键窗口没有 alpha。

## 5. 性能（当前 Tk 渲染，60 ms tick）

| 尺寸 | 32 | 56 | 96 | 128 | 160 | 192 | 256 |
|------|----|----|----|-----|-----|-----|-----|
| 平均 ms/帧 | 4.9 | 6.4 | 9.0 | 10.1 | 11.1 | 11.7 | 14.3 |

小尺寸简化：<56 px 光晕 4 层 / 高光 3 层 / 圆盘渐变最少 8 条 / 扫描线更疏；32–40 px 无脉冲环与盘外光环。

## 6. 测试与预览

- 契约测试：`server/tests/test_attach_ball.py` 自动遍历 **4 个模组 × 8 尺寸(32–256) × 2 主题 × 全状态**，
  伪 canvas 记录调用并断言坐标在画布内、不输出透明键色。
- 专项：`server/tests/test_fairy_eye_pack.py`（23 例）：注册表、clock 驱动睫毛、thinking/comforting 眼形、
  state_age 故障、glitch 开关、强度缩放、无状态、调色板、小尺寸省略装饰。
- 预览：`assets/fairy-eye/render-preview.py` 生成 `preview-states.png` / `preview-sizes.png` /
  `preview-idle.gif` / `preview-thinking.gif` / `preview-light.png` / `preview-motion-strip.png`；
  `preview-reference.png` 是上游 SVG 用 resvg 渲染的基准，`preview-vs-reference.png` 是并排对比。
- 升级专用抓帧：`../tools/capture_frame.py`（任意 clock/size/state/intensity/glitch，单帧输出）。

## 7. 改代码时的接入点

| 想改什么 | 改哪里 |
|----------|--------|
| 单帧绘制 | `packs/fairy_eye.py::draw` 及 `_disc/_sclera_halo/_highlight/_outer_halo/_pulse/_lid_texture/_fault` |
| 新配置项 | `server/models/config.py`（校验）→ `services/config_service.NON_LLM_FIELDS`（持久化）→ `worker.start` → `overlay.set_ball`（热重载）→ `PackContext` |
| 窗口/透明方案 | `server/attach/overlay.py` 的 `_Ball` 窗口创建、`_draw/_tick`、no-activate 样式 |
| 模组注册/默认值 | `packs/__init__.py` 的 `DEFAULT_PACK_ID` 与注册表；`ConfigData.attach_ball_pack` 默认值；前端 `DEFAULT_ATTACH.attach_ball_pack` |
| 设置 UI | `frontend/src/components/SettingsPanel.tsx` 挂载区 + i18n 两份 JSON |
| 契约 | `test_attach_ball.py`（遍历注册表）会自动覆盖新包/新尺寸 |

## 8. 已知取舍（写进代码注释与 PROGRESS）

1. 色键窗口没有 alpha，所有柔和效果只能用预混合色 + 虚线 + 整帧调色近似。
2. 本机 Tk 忽略 `stipple`（实测实心），没有点阵透明方案。
3. Tk Canvas 无抗锯齿，44–56 px 以下细节会糊。
4. 外发光场（扫描线光晕）在 Tk 里会变成点阵 → 用两圈虚线环代替。
5. 故障比参考克制（无 SVG filter/clipPath 的逐切片位移）。
