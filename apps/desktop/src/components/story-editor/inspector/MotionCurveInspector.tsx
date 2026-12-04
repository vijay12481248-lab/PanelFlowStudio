import React, { useRef, useState, useCallback, useMemo } from "react";

export interface BezierControlPoints {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface MotionCurveInspectorProps {
  presetName?: string;
  easingType?: "linear" | "smoothstep" | "ease_in_out" | "custom_bezier" | string;
  controlPoints?: BezierControlPoints;
  playheadProgress?: number; // 0.0 .. 1.0
  onChange?: (easing: string, points: BezierControlPoints) => void;
}

export const EASING_PRESETS: { id: string; name: string; points: BezierControlPoints }[] = [
  { id: "smoothstep", name: "Smoothstep", points: { x1: 0.25, y1: 0.1, x2: 0.25, y2: 1.0 } },
  { id: "linear", name: "Linear", points: { x1: 0.0, y1: 0.0, x2: 1.0, y2: 1.0 } },
  { id: "ease_in_out", name: "Ease In-Out", points: { x1: 0.42, y1: 0.0, x2: 0.58, y2: 1.0 } },
  { id: "snappy_keynote", name: "Snappy Pop", points: { x1: 0.15, y1: 0.0, x2: 0.15, y2: 1.0 } },
  { id: "cinematic_drift", name: "Cinematic Drift", points: { x1: 0.33, y1: 0.0, x2: 0.67, y2: 1.0 } },
];

/**
 * Newton-Raphson Bezier Solver for continuous evaluation of t in [0, 1]
 */
export function solveBezierValue(t: number, x1: number, y1: number, x2: number, y2: number): number {
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  let bt = t;
  for (let i = 0; i < 8; i++) {
    const u = 1 - bt;
    const x = 3 * u * u * bt * x1 + 3 * u * bt * bt * x2 + bt * bt * bt - t;
    if (Math.abs(x) < 0.001) break;
    const dx = 3 * u * u * x1 + 6 * u * bt * (x2 - x1) + 3 * bt * bt * (1 - x2);
    if (Math.abs(dx) < 0.0001) break;
    bt -= x / dx;
  }
  bt = Math.max(0, Math.min(1, bt));
  const u = 1 - bt;
  return 3 * u * u * bt * y1 + 3 * u * bt * bt * y2 + bt * bt * bt;
}

export const MotionCurveInspector: React.FC<MotionCurveInspectorProps> = ({
  presetName = "Camera Motion",
  easingType = "smoothstep",
  controlPoints = { x1: 0.25, y1: 0.1, x2: 0.25, y2: 1.0 },
  playheadProgress = 0,
  onChange,
}) => {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [activeHandle, setActiveHandle] = useState<"p1" | "p2" | null>(null);

  const { x1, y1, x2, y2 } = controlPoints;

  // Coordinate mapping helper: (x, y) in [0, 1] -> SVG viewBox [10, 10, 180, 180]
  // In SVG, y=0 is top, so inverted y mapping
  const toSvgX = (x: number) => 20 + x * 160;
  const toSvgY = (y: number) => 180 - y * 160;

  const p0 = { x: toSvgX(0), y: toSvgY(0) };
  const p1 = { x: toSvgX(x1), y: toSvgY(y1) };
  const p2 = { x: toSvgX(x2), y: toSvgY(y2) };
  const p3 = { x: toSvgX(1), y: toSvgY(1) };

  const pathD = `M ${p0.x} ${p0.y} C ${p1.x} ${p1.y}, ${p2.x} ${p2.y}, ${p3.x} ${p3.y}`;

  // Current playhead evaluated position
  const clampedProgress = Math.max(0, Math.min(1, playheadProgress));
  const evaluatedY = solveBezierValue(clampedProgress, x1, y1, x2, y2);
  const currentCursor = {
    x: toSvgX(clampedProgress),
    y: toSvgY(evaluatedY),
  };

  const handlePointerDown = (handle: "p1" | "p2") => (e: React.PointerEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setActiveHandle(handle);

    const onPointerMove = (ev: PointerEvent) => {
      const svg = svgRef.current;
      if (!svg) return;
      const rect = svg.getBoundingClientRect();
      const normX = Math.max(0, Math.min(1, (ev.clientX - rect.left - 20) / 160));
      const normY = Math.max(0, Math.min(1, (180 - (ev.clientY - rect.top)) / 160));

      const updated = {
        x1: handle === "p1" ? Math.round(normX * 100) / 100 : x1,
        y1: handle === "p1" ? Math.round(normY * 100) / 100 : y1,
        x2: handle === "p2" ? Math.round(normX * 100) / 100 : x2,
        y2: handle === "p2" ? Math.round(normY * 100) / 100 : y2,
      };
      onChange?.("custom_bezier", updated);
    };

    const onPointerUp = () => {
      setActiveHandle(null);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
    };

    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
  };

  return (
    <div className="bg-ink/80 border border-edge rounded-xl p-3 space-y-3 select-none">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-fg">{presetName} Easing Curve</span>
        <span className="text-[10px] font-mono text-accent uppercase">{easingType}</span>
      </div>

      {/* SVG Bezier Canvas */}
      <div className="relative w-full aspect-square max-w-[200px] mx-auto bg-navy/60 border border-edge rounded-lg overflow-hidden flex items-center justify-center">
        <svg
          ref={svgRef}
          viewBox="0 0 200 200"
          className="w-full h-full cursor-crosshair touch-none"
        >
          {/* Grid lines */}
          <line x1="20" y1="20" x2="180" y2="20" stroke="rgba(255,255,255,0.08)" strokeDasharray="2 2" />
          <line x1="20" y1="100" x2="180" y2="100" stroke="rgba(255,255,255,0.08)" strokeDasharray="2 2" />
          <line x1="20" y1="180" x2="180" y2="180" stroke="rgba(255,255,255,0.15)" />
          <line x1="20" y1="20" x2="20" y2="180" stroke="rgba(255,255,255,0.15)" />
          <line x1="100" y1="20" x2="100" y2="180" stroke="rgba(255,255,255,0.08)" strokeDasharray="2 2" />
          <line x1="180" y1="20" x2="180" y2="180" stroke="rgba(255,255,255,0.08)" strokeDasharray="2 2" />

          {/* Reference linear diagonal */}
          <line x1="20" y1="180" x2="180" y2="20" stroke="rgba(255,255,255,0.12)" strokeWidth="1" strokeDasharray="3 3" />

          {/* Tangent Stalks */}
          <line x1={p0.x} y1={p0.y} x2={p1.x} y2={p1.y} stroke="#7aa2ff" strokeWidth="1.2" strokeOpacity="0.6" />
          <line x1={p3.x} y1={p3.y} x2={p2.x} y2={p2.y} stroke="#f2667a" strokeWidth="1.2" strokeOpacity="0.6" />

          {/* Bezier Curve */}
          <path d={pathD} fill="none" stroke="#3b6bf5" strokeWidth="2.5" strokeLinecap="round" />

          {/* Start and End Anchors */}
          <circle cx={p0.x} cy={p0.y} r="3" fill="#ffffff" />
          <circle cx={p3.x} cy={p3.y} r="3" fill="#ffffff" />

          {/* Control Handle P1 */}
          <circle
            cx={p1.x}
            cy={p1.y}
            r="6"
            fill="#7aa2ff"
            stroke="#ffffff"
            strokeWidth="1.5"
            className="cursor-grab active:cursor-grabbing hover:scale-125 transition-transform"
            onPointerDown={handlePointerDown("p1")}
          />

          {/* Control Handle P2 */}
          <circle
            cx={p2.x}
            cy={p2.y}
            r="6"
            fill="#f2667a"
            stroke="#ffffff"
            strokeWidth="1.5"
            className="cursor-grab active:cursor-grabbing hover:scale-125 transition-transform"
            onPointerDown={handlePointerDown("p2")}
          />

          {/* Live Playhead Marker */}
          {clampedProgress > 0 && clampedProgress < 1 && (
            <circle
              cx={currentCursor.x}
              cy={currentCursor.y}
              r="4.5"
              fill="#46d6a3"
              stroke="#ffffff"
              strokeWidth="1.5"
              className="animate-pulse"
            />
          )}
        </svg>
      </div>

      {/* Preset Pill Buttons */}
      <div className="grid grid-cols-2 gap-1.5 pt-1">
        {EASING_PRESETS.map((p) => {
          const isActive =
            Math.abs(p.points.x1 - x1) < 0.05 &&
            Math.abs(p.points.y1 - y1) < 0.05 &&
            Math.abs(p.points.x2 - x2) < 0.05 &&
            Math.abs(p.points.y2 - y2) < 0.05;

          return (
            <button
              key={p.id}
              type="button"
              onClick={() => onChange?.(p.id, p.points)}
              className={`px-2 py-1.5 rounded text-[10px] font-medium text-left transition-colors border ${
                isActive
                  ? "bg-accent/30 border-accent text-white"
                  : "bg-navy/40 border-edge text-fg-dim hover:bg-flat/60"
              }`}
            >
              {p.name}
            </button>
          );
        })}
      </div>
    </div>
  );
};
