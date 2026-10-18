param(
    [int]$Size = 512,
    [string]$OutDir = $PSScriptRoot
)

Add-Type -AssemblyName System.Drawing

$bmp = New-Object System.Drawing.Bitmap($Size, $Size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
$g.Clear([System.Drawing.Color]::Transparent)

$cx = $Size / 2.0
$cy = $Size / 2.0
$plate = $Size * 0.418
$blue = [System.Drawing.Color]::FromArgb(255, 62, 155, 255)
$cyan = [System.Drawing.Color]::FromArgb(255, 120, 205, 255)
$pale = [System.Drawing.Color]::FromArgb(255, 234, 246, 255)
$coreColor = [System.Drawing.Color]::FromArgb(255, 2, 6, 14)
$deepBlue = [System.Drawing.Color]::FromArgb(255, 10, 30, 62)

# ── outer holographic bloom (subtle; alpha keeps it a halo, not a box) ─────
for ($i = 3; $i -ge 1; $i--) {
    $r = $plate * (1.0 + 0.075 * $i)
    $alpha = 10 - 2 * $i
    $brush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb($alpha, 62, 155, 255))
    $g.FillEllipse($brush, $cx - $r, $cy - $r, 2 * $r, 2 * $r)
    $brush.Dispose()
}

# ── dark plate with radial navy glow toward the centre ─────────────────────
$platePath = New-Object System.Drawing.Drawing2D.GraphicsPath
$platePath.AddEllipse($cx - $plate, $cy - $plate, 2 * $plate, 2 * $plate)
$grad = New-Object System.Drawing.Drawing2D.PathGradientBrush($platePath)
$grad.CenterColor = [System.Drawing.Color]::FromArgb(255, 8, 24, 50)
$grad.SurroundColors = [System.Drawing.Color[]]@([System.Drawing.Color]::FromArgb(255, 2, 4, 10))
$grad.CenterPoint = New-Object System.Drawing.PointF($cx, $cy)
$g.FillPath($grad, $platePath)
$grad.Dispose()

# ── glow band around the aperture (rings of translucent blue) ─────────────
for ($i = 0; $i -lt 5; $i++) {
    $r = $Size * (0.372 - 0.021 * $i)
    $alpha = 13 + 6 * $i
    $brush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb($alpha, 62, 155, 255))
    $g.FillEllipse($brush, $cx - $r, $cy - $r, 2 * $r, 2 * $r)
    $brush.Dispose()
}

# thin bright guidance rings riding on the glow
$guidePen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(225, 110, 195, 255), [Math]::Max(1.0, $Size * 0.0055))
$rg = $Size * 0.272
$g.DrawEllipse($guidePen, $cx - $rg, $cy - $rg, 2 * $rg, 2 * $rg)
$guidePen.Dispose()

$guidePen2 = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(140, 62, 155, 255), [Math]::Max(1.0, $Size * 0.0035))
$rg2 = $Size * 0.312
$g.DrawEllipse($guidePen2, $cx - $rg2, $cy - $rg2, 2 * $rg2, 2 * $rg2)
$guidePen2.Dispose()

# dark separation ring between glow and white aperture
$sepPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(255, 4, 12, 28), [Math]::Max(2.0, $Size * 0.012))
$g.DrawEllipse($sepPen, $cx - $Size * 0.249, $cy - $Size * 0.249, $Size * 0.498, $Size * 0.498)
$sepPen.Dispose()

$clip = New-Object System.Drawing.Drawing2D.GraphicsPath
$clip.AddEllipse($cx - $plate, $cy - $plate, 2 * $plate, 2 * $plate)
$g.SetClip($clip)

# ── scanlines across the plate ─────────────────────────────────────────────
$scanPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(14, 90, 170, 255), [Math]::Max(1.0, $Size / 512.0))
$step = $Size * 0.015
for ($y = $cy - $plate + $step; $y -lt $cy + $plate; $y += $step) {
    $g.DrawLine($scanPen, $cx - $plate, $y, $cx + $plate, $y)
}
$scanPen.Dispose()
$g.ResetClip()

# ── HUD rings (broken arcs, like the reference render) ─────────────────────
$ringPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(210, 62, 155, 255), [Math]::Max(1.0, $Size * 0.006))
$ringPen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
$ringPen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
$r1 = $Size * 0.392
$g.DrawArc($ringPen, $cx - $r1, $cy - $r1, 2 * $r1, 2 * $r1, 188, 104)
$g.DrawArc($ringPen, $cx - $r1, $cy - $r1, 2 * $r1, 2 * $r1, 12, 62)
$ringPen.Dispose()

$ringPen2 = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(150, 120, 205, 255), [Math]::Max(1.0, $Size * 0.004))
$r2 = $Size * 0.356
$g.DrawArc($ringPen2, $cx - $r2, $cy - $r2, 2 * $r2, 2 * $r2, 92, 88)
$g.DrawArc($ringPen2, $cx - $r2, $cy - $r2, 2 * $r2, 2 * $r2, 300, 46)
$ringPen2.Dispose()

$r3 = $Size * 0.326
$ringPen3 = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(120, 62, 155, 255), [Math]::Max(1.0, $Size * 0.003))
$g.DrawArc($ringPen3, $cx - $r3, $cy - $r3, 2 * $r3, 2 * $r3, 210, 90)
$g.DrawArc($ringPen3, $cx - $r3, $cy - $r3, 2 * $r3, 2 * $r3, 40, 52)
$ringPen3.Dispose()

# ── white aperture ring ────────────────────────────────────────────────────
$whiteR = $Size * 0.228
$whiteBrush = New-Object System.Drawing.SolidBrush($pale)
$g.FillEllipse($whiteBrush, $cx - $whiteR, $cy - $whiteR, 2 * $whiteR, 2 * $whiteR)
$whiteBrush.Dispose()

$innerR = $Size * 0.116
$coreBrush = New-Object System.Drawing.SolidBrush($coreColor)
$g.FillEllipse($coreBrush, $cx - $innerR, $cy - $innerR, 2 * $innerR, 2 * $innerR)
$coreBrush.Dispose()

# a faint blue rim inside the white ring
$innerRim = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(120, 62, 155, 255), [Math]::Max(1.0, $Size * 0.003))
$g.DrawEllipse($innerRim, $cx - $innerR, $cy - $innerR, 2 * $innerR, 2 * $innerR)
$innerRim.Dispose()

# ── spiral inside the core + pupil dot ─────────────────────────────────────
$spiralPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(225, 62, 155, 255), [Math]::Max(1.0, $Size * 0.008))
$sr = $Size * 0.055
$g.DrawArc($spiralPen, $cx - $sr, $cy - $sr, 2 * $sr, 2 * $sr, 200, 250)
$spiralPen.Dispose()

$dotR = $Size * 0.030
$dotBrush = New-Object System.Drawing.SolidBrush($pale)
$g.FillEllipse($dotBrush, $cx + $Size * 0.046 - $dotR, $cy + $Size * 0.046 - $dotR, 2 * $dotR, 2 * $dotR)
$dotBrush.Dispose()

# ── rim + top scan highlight ───────────────────────────────────────────────
$rimPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(200, 40, 110, 220), [Math]::Max(1.0, $Size * 0.004))
$g.DrawEllipse($rimPen, $cx - $plate, $cy - $plate, 2 * $plate, 2 * $plate)
$rimPen.Dispose()

$highlightPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(30, 150, 220, 255), [Math]::Max(1.0, $Size * 0.012))
$g.DrawArc($highlightPen, $cx - $plate * 0.9, $cy - $plate * 0.9, 2 * $plate * 0.9, 2 * $plate * 0.9, 115, 55)
$highlightPen.Dispose()

$g.Dispose()
$outPath = Join-Path $OutDir ("fairy-icon-{0}.png" -f $Size)
$bmp.Save($outPath, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
Write-Output $outPath
