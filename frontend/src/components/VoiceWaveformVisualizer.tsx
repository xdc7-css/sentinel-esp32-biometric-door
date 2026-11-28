import React, { useEffect, useRef } from 'react';

interface VoiceWaveformVisualizerProps {
  isListening: boolean;
  isProcessing: boolean;
  audioLevel: number;
}

export const VoiceWaveformVisualizer: React.FC<VoiceWaveformVisualizerProps> = ({
  isListening,
  isProcessing,
  audioLevel,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const levelRef = useRef<number>(audioLevel);
  levelRef.current = audioLevel;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const prefersReducedMotion =
      window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    let animId: number;
    let phase = 0;

    const render = () => {
      const dpr = window.devicePixelRatio || 1;
      const rect = canvas.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        canvas.width = rect.width * dpr;
        canvas.height = rect.height * dpr;
        ctx.scale(dpr, dpr);
      }

      const w = rect.width || 280;
      const h = rect.height || 48;
      const midY = h / 2;

      ctx.clearRect(0, 0, w, h);

      // Subtle resting baseline
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.06)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, midY);
      ctx.lineTo(w, midY);
      ctx.stroke();

      if (isListening) {
        const amp = Math.max(0.14, Math.min(1.0, levelRef.current));
        const bars = 32;
        const gap = w / bars;

        for (let i = 0; i < bars; i++) {
          const norm = (i / bars) * Math.PI;
          const envelope = Math.sin(norm);
          const dynamicWave = prefersReducedMotion
            ? 0.55
            : Math.abs(Math.sin(phase * 1.35 + i * 0.42));
          const barH = Math.max(3, envelope * (h * 0.78) * amp * (0.45 + 0.55 * dynamicWave));
          const x = i * gap + gap * 0.28;
          const barW = Math.max(2, gap * 0.44);

          ctx.fillStyle = amp > 0.65 ? '#FF8A26' : '#F59E0B';
          ctx.beginPath();
          ctx.roundRect(x, midY - barH / 2, barW, barH, 1.5);
          ctx.fill();
        }
        phase += 0.14;
      } else if (isProcessing) {
        ctx.strokeStyle = '#FFB84D';
        ctx.lineWidth = 1.75;
        ctx.beginPath();
        for (let x = 0; x <= w; x += 3) {
          const norm = (x / w) * Math.PI;
          const y = midY + Math.sin(x * 0.055 + phase * 1.8) * Math.sin(norm) * (h * 0.26);
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
        phase += 0.16;
      } else {
        ctx.strokeStyle = 'rgba(245, 158, 11, 0.22)';
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.moveTo(0, midY);
        ctx.lineTo(w, midY);
        ctx.stroke();
      }

      if (!prefersReducedMotion && (isListening || isProcessing)) {
        animId = requestAnimationFrame(render);
      }
    };

    render();
    return () => {
      if (animId) cancelAnimationFrame(animId);
    };
  }, [isListening, isProcessing, audioLevel]);

  return (
    <canvas
      ref={canvasRef}
      className="w-full h-12 block rounded-lg bg-[#090B0F] border border-white/[0.055]"
    />
  );
};
