'use client'

import { useEffect, useRef } from "react";

interface Star {
  x: number;
  y: number;
  vx: number;
  vy: number;
  drift: number;
  size: number;
  opacity: number;
  twinkleSpeed: number;
  twinkleOffset: number;
}

interface Nebula {
  x: number;
  y: number;
  size: number;
  color: string;
  opacity: number;
}

export function GalaxyBackground() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const animationRef = useRef<number | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const resizeCanvas = () => {
      canvas.width = window.innerWidth;
      canvas.height = window.innerHeight;
    };

    resizeCanvas();
    window.addEventListener("resize", resizeCanvas);

    const stars: Star[] = [];
    const starCount = Math.floor((canvas.width * canvas.height) / 3000);

    for (let i = 0; i < starCount; i++) {
      // Subtle drifting motion (parallax): smaller stars move slower, bigger stars move a bit faster.
      const size = Math.random() * 2 + 0.5;
      const drift = (size - 0.5) / 2.0; // 0..1
      const baseSpeed = 0.22; // pixels/frame-ish (more noticeable drift)
      stars.push({
        x: Math.random() * canvas.width,
        y: Math.random() * canvas.height,
        vx: (Math.random() * 2 - 1) * baseSpeed * (0.45 + drift),
        vy: (Math.random() * 2 - 1) * baseSpeed * (0.45 + drift),
        drift,
        size,
        opacity: Math.random() * 0.8 + 0.2,
        twinkleSpeed: Math.random() * 0.02 + 0.005,
        twinkleOffset: Math.random() * Math.PI * 2,
      });
    }

    const nebulae: Nebula[] = [
      { x: canvas.width * 0.2, y: canvas.height * 0.3, size: 400, color: "138, 43, 226", opacity: 0.08 },
      { x: canvas.width * 0.8, y: canvas.height * 0.7, size: 500, color: "75, 0, 130", opacity: 0.06 },
      { x: canvas.width * 0.5, y: canvas.height * 0.5, size: 600, color: "30, 144, 255", opacity: 0.04 },
      { x: canvas.width * 0.1, y: canvas.height * 0.8, size: 350, color: "255, 20, 147", opacity: 0.05 },
      { x: canvas.width * 0.9, y: canvas.height * 0.2, size: 300, color: "0, 191, 255", opacity: 0.05 },
    ];

    let time = 0;

    const animate = () => {
      const gradient = ctx.createRadialGradient(
        canvas.width / 2,
        canvas.height / 2,
        0,
        canvas.width / 2,
        canvas.height / 2,
        canvas.width
      );
      gradient.addColorStop(0, "#0a0a1a");
      gradient.addColorStop(0.5, "#050510");
      gradient.addColorStop(1, "#020208");
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      nebulae.forEach((nebula, index) => {
        const offsetX = Math.sin(time * 0.0003 + index) * 20;
        const offsetY = Math.cos(time * 0.0002 + index) * 15;

        const nebulaGradient = ctx.createRadialGradient(
          nebula.x + offsetX,
          nebula.y + offsetY,
          0,
          nebula.x + offsetX,
          nebula.y + offsetY,
          nebula.size
        );
        nebulaGradient.addColorStop(0, `rgba(${nebula.color}, ${nebula.opacity})`);
        nebulaGradient.addColorStop(0.4, `rgba(${nebula.color}, ${nebula.opacity * 0.5})`);
        nebulaGradient.addColorStop(1, "rgba(0, 0, 0, 0)");

        ctx.fillStyle = nebulaGradient;
        ctx.fillRect(0, 0, canvas.width, canvas.height);
      });

      stars.forEach((star) => {
        // Move stars a tiny bit each frame and wrap around edges.
        star.x += star.vx;
        star.y += star.vy;
        if (star.x < -10) star.x = canvas.width + 10;
        if (star.x > canvas.width + 10) star.x = -10;
        if (star.y < -10) star.y = canvas.height + 10;
        if (star.y > canvas.height + 10) star.y = -10;

        const twinkle = Math.sin(time * star.twinkleSpeed + star.twinkleOffset) * 0.5 + 0.5;
        const currentOpacity = star.opacity * (0.5 + twinkle * 0.5);

        const starGlow = ctx.createRadialGradient(star.x, star.y, 0, star.x, star.y, star.size * 3);
        starGlow.addColorStop(0, `rgba(255, 255, 255, ${currentOpacity})`);
        starGlow.addColorStop(0.5, `rgba(200, 220, 255, ${currentOpacity * 0.3})`);
        starGlow.addColorStop(1, "rgba(0, 0, 0, 0)");

        ctx.beginPath();
        ctx.arc(star.x, star.y, star.size, 0, Math.PI * 2);
        ctx.fillStyle = starGlow;
        ctx.fill();

        ctx.beginPath();
        ctx.arc(star.x, star.y, star.size * 0.5, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(255, 255, 255, ${currentOpacity})`;
        ctx.fill();
      });

      if (Math.random() < 0.001) {
        const shootingStar = {
          x: Math.random() * canvas.width,
          y: Math.random() * canvas.height * 0.5,
          length: 100 + Math.random() * 100,
          angle: Math.PI / 4 + Math.random() * 0.5,
        };

        const shootingGradient = ctx.createLinearGradient(
          shootingStar.x,
          shootingStar.y,
          shootingStar.x + Math.cos(shootingStar.angle) * shootingStar.length,
          shootingStar.y + Math.sin(shootingStar.angle) * shootingStar.length
        );
        shootingGradient.addColorStop(0, "rgba(255, 255, 255, 0.8)");
        shootingGradient.addColorStop(1, "rgba(255, 255, 255, 0)");

        ctx.strokeStyle = shootingGradient;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(shootingStar.x, shootingStar.y);
        ctx.lineTo(
          shootingStar.x + Math.cos(shootingStar.angle) * shootingStar.length,
          shootingStar.y + Math.sin(shootingStar.angle) * shootingStar.length
        );
        ctx.stroke();
      }

      time++;
      animationRef.current = requestAnimationFrame(animate);
    };

    animate();

    return () => {
      window.removeEventListener("resize", resizeCanvas);
      if (animationRef.current) cancelAnimationFrame(animationRef.current);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      className="fixed inset-0 pointer-events-none"
      style={{ zIndex: -1 }}
      aria-hidden="true"
    />
  );
}

