"use client";

import { useEffect, useRef } from "react";

// A set of translucent contours around a softly twisting sphere.
function draw(
  ctx: CanvasRenderingContext2D,
  phase: number,
  ink: CanvasGradient,
) {
  ctx.clearRect(-126, -126, 252, 252);
  ctx.globalCompositeOperation = "lighter";
  ctx.strokeStyle = ink;
  for (let i = 0; i <= 118; i++) {
    const u = i / 118;
    const turn = u * 4.65 + phase;
    const theta = Math.sin(turn) * 0.46;
    const cos = Math.cos(theta);
    const sin = Math.sin(theta);
    ctx.beginPath();
    for (let j = 0; j <= 180; j++) {
      const a = (j * Math.PI) / 90;
      const r = 76 + 9 * Math.cos(3 * a + turn) + 6 * Math.sin(2 * a + phase);
      const x = r * Math.cos(a) + 10 * Math.cos(2 * a - turn);
      const y =
        r * Math.sin(a) * (0.67 + 0.33 * Math.cos(turn + 0.9)) +
        12 * Math.sin(2 * a + turn);
      ctx.lineTo(x * cos - y * sin, x * sin + y * cos);
    }
    ctx.closePath();
    ctx.globalAlpha = 0.17 + 0.115 * Math.sin(9 * u + 0.5);
    ctx.lineWidth = i % 9 ? 0.8 : 1.6;
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

export function Aurora() {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const element = canvas.current;
    const ctx = element?.getContext("2d");
    if (!element || !ctx) return;
    ctx.setTransform(2, 0, 0, 2, 252, 252);
    const ink = ctx.createLinearGradient(-86, 36, 85, -42);
    ink.addColorStop(0, "#1edbff");
    ink.addColorStop(0.26, "#4274ff");
    ink.addColorStop(0.54, "#8a3fff");
    ink.addColorStop(0.8, "#ec51fa");
    ink.addColorStop(1, "#ff92bc");
    const reduced = matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0,
      started = 0,
      last = 0;
    function tick(now: number) {
      const progress = Math.min(1, (now - started) / 4000);
      if (now - last >= 1000 / 30 || progress === 1) {
        draw(ctx!, Math.sin(progress * Math.PI) ** 2 * 0.88, ink);
        last = now;
      }
      frame = progress < 1 ? requestAnimationFrame(tick) : 0;
    }
    function animate() {
      if (frame || reduced.matches) return;
      started = performance.now();
      frame = requestAnimationFrame(tick);
    }
    function reset() {
      cancelAnimationFrame(frame);
      frame = 0;
      draw(ctx!, 0, ink);
      animate();
    }
    reset();
    reduced.addEventListener("change", reset);
    element.addEventListener("pointerenter", animate);
    return () => {
      cancelAnimationFrame(frame);
      reduced.removeEventListener("change", reset);
      element.removeEventListener("pointerenter", animate);
    };
  }, []);
  return (
    <div className="aurora" aria-hidden="true">
      <svg
        className="waves"
        viewBox="0 0 1200 300"
        preserveAspectRatio="none"
        fill="none"
      >
        <defs>
          <linearGradient id="spectrum">
            <stop stopColor="#3f7bff" stopOpacity="0" />
            <stop offset=".26" stopColor="#488eff" />
            <stop offset=".45" stopColor="#7c6aff" />
            <stop offset=".56" stopColor="#b36cff" />
            <stop offset=".72" stopColor="#c261ff" />
            <stop offset="1" stopColor="#915cff" stopOpacity="0" />
          </linearGradient>
        </defs>
        {Array.from({ length: 29 }, (_, i) => {
          const t = i / 28;
          return (
            <path
              key={i}
              stroke="url(#spectrum)"
              strokeWidth=".85"
              opacity={0.12 + 0.14 * (1 - t)}
              d={`M0 ${138 + 60 * t} C 220 ${52 + 238 * t}, 305 ${292 - 250 * t}, 600 ${140 + 15 * t} S 940 ${268 - 225 * t}, 1200 ${93 + 95 * t}`}
            />
          );
        })}
      </svg>
      <div className="stars" />
      <div className="core">
        <canvas width="504" height="504" ref={canvas} />
      </div>
    </div>
  );
}
