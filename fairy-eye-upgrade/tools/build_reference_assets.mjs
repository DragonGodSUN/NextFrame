#!/usr/bin/env node
/**
 * Rebuild the browser-viewable reference assets from the upstream Fairy-DSH
 * snapshots in ../refs/upstream/.
 *
 * Outputs (all in ../refs/):
 *   eye-main.svg    normal-state eye, glitch/flicker layers hidden
 *   eye-halo.svg    upstream masked scanline halo
 *   eye-pulse.svg   upstream five-ring lash pulse
 *   eye-stage.html  main + halo + pulse composed with the upstream CSS, so the
 *                   lash rotation / breathing / pulse can be watched locally
 *
 * Usage (Node 18+):
 *   node fairy-eye-upgrade/tools/build_reference_assets.mjs
 */

import { createRequire } from "node:module";
import { writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const upstream = join(here, "..", "refs", "upstream");
const outDir = join(here, "..", "refs");
const require = createRequire(import.meta.url);

const MAIN_SVG = require(join(upstream, "mascot-eye-svg.js"));
const CSS = require(join(upstream, "mascot-style.js"));
const { PULSE_SVG, HALO_SVG } = require(join(upstream, "mascot-effects-svg.js"));

/** The standalone SVG needs the two rules the plugin normally gets from CSS. */
function withStaticCss(svg) {
  const style = `<style>
    :root { --dsh-fairy-outer-halo-color: #c9f8ff; }
    .dsh-fairy-eye { transform: scale(.9); transform-origin: 80px 80px; }
    .dsh-fairy-eye-flicker { opacity: 0; }
    .dsh-fairy-glitch-blocks { display: none; }
  </style>`;
  return svg.replace(/(<svg[^>]*>)/, `$1${style}`);
}

const main = withStaticCss(MAIN_SVG.trim());
const halo = HALO_SVG.trim();
const pulse = PULSE_SVG.trim();

writeFileSync(join(outDir, "eye-main.svg"), main + "\n", "utf8");
writeFileSync(join(outDir, "eye-halo.svg"), halo + "\n", "utf8");
writeFileSync(join(outDir, "eye-pulse.svg"), pulse + "\n", "utf8");

const html = `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>Fairy 之眼 · 上游实时参考</title>
<style>
  body { margin: 0; min-height: 100vh; background: #0b1020; color: #cdd6f4;
         display: flex; flex-direction: column; align-items: center; justify-content: center;
         font-family: "Microsoft YaHei UI", system-ui, sans-serif; gap: 14px; }
  .stage { display: flex; align-items: center; justify-content: center; width: 520px; height: 520px; }
  .controls { display: flex; gap: 8px; }
  .controls button { background: #1e1e2e; color: #cdd6f4; border: 1px solid #313244;
                     border-radius: 6px; padding: 6px 12px; cursor: pointer; }
  .controls button:hover { border-color: #89b4fa; }
  .note { color: #6c7086; font-size: 12px; max-width: 640px; line-height: 1.6; text-align: center; }
${CSS}
</style>
</head>
<body>
<div class="stage">
  <div data-dsh-fairy-mascot-root="true">
    <div class="dsh-fairy-float">
      ${halo}
      ${main}
      ${pulse}
    </div>
  </div>
</div>
<div class="controls">
  <button data-state="normal">普通</button>
  <button data-state="thinking">思考</button>
  <button data-state="comforting">安抚</button>
  <button id="glitch">故障 · threads</button>
</div>
<div class="note">
  本地离线参考：上游 Fairy-DSH 的 SVG 结构与 CSS 动画（lash 15s / breathing 1.44s / pulse 4s）。
  故障按钮只演示 CSS displacement 位移；上游完整的随机调度与 block 切片在
  <code>mascot-runtime.js</code> 里，运行时补上即可。
</div>
<script>
  const root = document.querySelector('[data-dsh-fairy-mascot-root="true"]');
  const signal = root.querySelector('.dsh-fairy-signal');
  document.querySelectorAll('.controls button[data-state]').forEach((button) => {
    button.addEventListener('click', () => {
      root.setAttribute('data-state', button.dataset.state);
    });
  });
  document.getElementById('glitch').addEventListener('click', () => {
    signal.style.setProperty('--dsh-g-x', (Math.random() * 3 - 1.5).toFixed(2) + 'px');
    signal.style.setProperty('--dsh-g-skew', (Math.random() * 0.6 - 0.3).toFixed(2) + 'deg');
    signal.setAttribute('data-glitch', 'threads');
    setTimeout(() => signal.removeAttribute('data-glitch'), 380);
  });
</script>
</body>
</html>
`;
writeFileSync(join(outDir, "eye-stage.html"), html, "utf8");

console.log("written:", ["eye-main.svg", "eye-halo.svg", "eye-pulse.svg", "eye-stage.html"].join(", "));
