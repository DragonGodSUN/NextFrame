# Fairy 图标（粉丝向原创设计）

基于《绝区零》AI 助手 **Fairy（妖精）** 的全息形象，为下一帧的悬浮图标（动画模组）与外部使用制作的原创占位图标。
**不是官方素材**，没有直接使用游戏内的图片、切图或模型资源；造型参考公开资料中的视觉特征后重绘：

- 蓝色全息圆环 + 深海军蓝圆盘 + 白色光圈 + 深色核心与光点（核心参考：[绝区零 WIKI · Fairy](https://wiki.biligame.com/zzz/Fairy) 的建模展示图）
- 角色设定（Ⅲ型总序式集成泛用人工智能、蓝瞳、AI 助手）：[萌娘百科 · Fairy](https://moegirl.icu/Fairy(%E7%BB%9D%E5%8C%BA%E9%9B%B6))

> 版权归 miHoYo / HoYoverse 所有；本目录仅用于个人玩具项目的非商业性粉丝作品。若要公开发布，请自行评估授权风险或替换为原创形象。

## 文件

| 文件 | 说明 |
|---|---|
| `fairy-icon.svg` | 矢量版（512×512 viewBox），可直接用于网页 / 设计稿 |
| `fairy-icon-512.png` | 512px 透明背景 PNG |
| `fairy-icon.ico` | Windows 多尺寸图标（16/24/32/48/64/128/256，PNG 压缩条目） |
| `render-icon.ps1` | 用 .NET `System.Drawing` 渲染任意尺寸 PNG，无第三方依赖 |
| `build-ico.py` | 把各尺寸 PNG 打包成 `.ico` |

## 重新生成

```powershell
cd assets/fairy
pwsh -NoProfile -File render-icon.ps1 -Size 512

# 多尺寸 + ICO（示例）
$tmp = Join-Path $env:TEMP 'fairy-icon-build'
New-Item -ItemType Directory -Force $tmp | Out-Null
16,24,32,48,64,128,256 | ForEach-Object {
  pwsh -NoProfile -File render-icon.ps1 -Size $_ -OutDir $tmp | Out-Null
}
../../server/.venv/Scripts/python.exe build-ico.py $tmp ./fairy-icon.ico
Remove-Item -Recurse -Force $tmp
```

## 在应用里使用

- 悬浮图标：`设置 → 🪝 挂载运行 → 动画模组 → Fairy 妖精`（右键图标菜单「动画」里也能切换）。
- 程序图标（可选，目前未启用）：`packaging/nextframe.spec` 的 `EXE(...)` 增加 `icon='../assets/fairy/fairy-icon.ico'` 即可。
