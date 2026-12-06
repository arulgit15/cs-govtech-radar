import React, { useMemo } from "react";
import { interpolate, useCurrentFrame } from "remotion";
import rough from "roughjs";
import type { DiagramSpec, InkColor } from "../types";

export const INK_HEX: Record<InkColor, string> = {
  blue: "#1D4ED8",
  black: "#18181B",
  red: "#DC2626",
  green: "#15803D",
};

interface RoughPathSet {
  d: string;
  stroke: string;
  strokeWidth: number;
  fill?: string;
}

function opsToPaths(drawable: any, defaultStroke: string, defaultWidth: number): RoughPathSet[] {
  const paths: RoughPathSet[] = [];
  for (const set of drawable.sets || []) {
    const parts: string[] = [];
    for (const op of set.ops || []) {
      const d = op.data;
      if (op.op === "move") parts.push(`M${d[0].toFixed(1)},${d[1].toFixed(1)}`);
      else if (op.op === "lineTo") parts.push(`L${d[0].toFixed(1)},${d[1].toFixed(1)}`);
      else if (op.op === "bcurveTo")
        parts.push(
          `C${d[0].toFixed(1)},${d[1].toFixed(1)} ${d[2].toFixed(1)},${d[3].toFixed(1)} ${d[4].toFixed(1)},${d[5].toFixed(1)}`
        );
    }
    if (parts.length > 0) {
      paths.push({
        d: parts.join(" "),
        stroke: set.type === "fillSketch" ? defaultStroke : defaultStroke,
        strokeWidth: set.type === "fillSketch" ? Math.max(1.2, defaultWidth * 0.55) : defaultWidth,
      });
    }
  }
  return paths;
}

export const RoughBox: React.FC<{
  width: number;
  height: number;
  ink?: InkColor;
  fillTint?: string;
  startFrame?: number;
  drawFrames?: number;
  seed?: number;
  strokeWidth?: number;
  style?: React.CSSProperties;
  children?: React.ReactNode;
}> = ({
  width,
  height,
  ink = "blue",
  fillTint = "rgba(255,255,255,0.65)",
  startFrame = 0,
  drawFrames = 14,
  seed = 17,
  strokeWidth = 2.8,
  style,
  children,
}) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame, [startFrame, startFrame + Math.max(1, drawFrames)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const paths = useMemo(() => {
    const gen = rough.generator();
    const drawable = gen.rectangle(6, 6, Math.max(20, width - 12), Math.max(20, height - 12), {
      roughness: 1.65,
      bowing: 1.8,
      seed,
      strokeWidth,
    });
    return opsToPaths(drawable, INK_HEX[ink], strokeWidth);
  }, [width, height, ink, seed, strokeWidth]);

  const perim = (width + height) * 2.4;

  return (
    <div
      style={{
        position: "relative",
        width,
        minHeight: height,
        background: fillTint,
        borderRadius: 8,
        padding: "18px 24px",
        opacity: interpolate(frame, [startFrame, startFrame + 5], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        }),
        ...style,
      }}
    >
      <svg
        width="100%"
        height="100%"
        preserveAspectRatio="none"
        viewBox={`0 0 ${width} ${height}`}
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}
      >
        {paths.map((p, i) => (
          <path
            key={i}
            d={p.d}
            fill="none"
            stroke={p.stroke}
            strokeWidth={p.strokeWidth}
            vectorEffect="non-scaling-stroke"
            strokeLinecap="round"
            strokeLinejoin="round"
            strokeDasharray={perim}
            strokeDashoffset={perim * (1 - progress)}
          />
        ))}
      </svg>
      <div style={{ position: "relative", zIndex: 2 }}>{children}</div>
    </div>
  );
};

export const RoughUnderline: React.FC<{
  width: number;
  ink?: InkColor;
  startFrame?: number;
  seed?: number;
  double?: boolean;
}> = ({ width, ink = "red", startFrame = 4, seed = 9, double = false }) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame, [startFrame, startFrame + 14], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const paths = useMemo(() => {
    const gen = rough.generator();
    const p1 = opsToPaths(
      gen.line(2, 7, width - 2, 5, { roughness: 1.4, bowing: 1.9, seed }),
      INK_HEX[ink],
      3.0
    );
    if (!double) return p1;
    const p2 = opsToPaths(
      gen.line(4, 14, width - 4, 12, { roughness: 1.4, bowing: 1.5, seed: seed + 3 }),
      INK_HEX[ink],
      2.2
    );
    return [...p1, ...p2];
  }, [width, ink, seed, double]);

  return (
    <svg width={width} height={double ? 18 : 12} style={{ display: "block", overflow: "visible" }}>
      {paths.map((p, i) => (
        <path
          key={i}
          d={p.d}
          fill="none"
          stroke={p.stroke}
          strokeWidth={p.strokeWidth}
          strokeLinecap="round"
          strokeDasharray={width * 1.3}
          strokeDashoffset={width * 1.3 * (1 - progress)}
        />
      ))}
    </svg>
  );
};

export const RoughCircleBadge: React.FC<{
  width?: number;
  height?: number;
  ink?: InkColor;
  startFrame?: number;
  seed?: number;
}> = ({ width = 220, height = 64, ink = "red", startFrame = 6, seed = 23 }) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame, [startFrame, startFrame + 16], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const paths = useMemo(() => {
    const gen = rough.generator();
    return opsToPaths(
      gen.ellipse(width / 2, height / 2, width - 10, height - 10, {
        roughness: 1.8,
        bowing: 2.0,
        seed,
      }),
      INK_HEX[ink],
      3.2
    );
  }, [width, height, ink, seed]);
  const perim = (width + height) * 2.1;

  return (
    <svg
      width={width}
      height={height}
      style={{ position: "absolute", inset: -4, pointerEvents: "none", overflow: "visible" }}
    >
      {paths.map((p, i) => (
        <path
          key={i}
          d={p.d}
          fill="none"
          stroke={p.stroke}
          strokeWidth={p.strokeWidth}
          strokeLinecap="round"
          strokeDasharray={perim}
          strokeDashoffset={perim * (1 - progress)}
        />
      ))}
    </svg>
  );
};

export const YellowHighlightText: React.FC<{
  text: string;
  highlightPhrase?: string;
  startFrame?: number;
}> = ({ text, highlightPhrase, startFrame = 4 }) => {
  const frame = useCurrentFrame();
  const pct = interpolate(frame, [startFrame, startFrame + 14], [0, 100], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  if (!highlightPhrase || !text.toLowerCase().includes(highlightPhrase.toLowerCase())) {
    return (
      <span
        style={{
          backgroundImage: `linear-gradient(104deg, rgba(253,224,71,0) 0%, rgba(253,224,71,0.58) 4%, rgba(253,224,71,0.58) ${pct}%, transparent ${pct}%)`,
          padding: "2px 6px",
          borderRadius: 4,
        }}
      >
        {text}
      </span>
    );
  }

  const idx = text.toLowerCase().indexOf(highlightPhrase.toLowerCase());
  const before = text.slice(0, idx);
  const hit = text.slice(idx, idx + highlightPhrase.length);
  const after = text.slice(idx + highlightPhrase.length);
  return (
    <span>
      {before}
      <span
        style={{
          backgroundImage: `linear-gradient(104deg, rgba(253,224,71,0.62) 0%, rgba(253,224,71,0.62) ${pct}%, transparent ${pct}%)`,
          padding: "1px 6px",
          borderRadius: 5,
        }}
      >
        {hit}
      </span>
      {after}
    </span>
  );
};

export const SketchArrow: React.FC<{
  vertical?: boolean;
  length?: number;
  ink?: InkColor;
  startFrame?: number;
  seed?: number;
}> = ({ vertical = true, length = 36, ink = "red", startFrame = 8, seed = 11 }) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame, [startFrame, startFrame + 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const w = vertical ? 28 : length;
  const h = vertical ? length : 28;
  const paths = useMemo(() => {
    const gen = rough.generator();
    const x1 = vertical ? 14 : 2;
    const y1 = vertical ? 2 : 14;
    const x2 = vertical ? 14 : length - 4;
    const y2 = vertical ? length - 4 : 14;
    const shaft = opsToPaths(gen.line(x1, y1, x2, y2, { roughness: 1.4, seed }), INK_HEX[ink], 2.8);
    const head1 = opsToPaths(
      gen.line(x2, y2, vertical ? x2 - 7 : x2 - 8, vertical ? y2 - 8 : y2 - 7, { roughness: 1.1, seed: seed + 1 }),
      INK_HEX[ink],
      2.6
    );
    const head2 = opsToPaths(
      gen.line(x2, y2, vertical ? x2 + 7 : x2 - 8, vertical ? y2 - 8 : y2 + 7, { roughness: 1.1, seed: seed + 2 }),
      INK_HEX[ink],
      2.6
    );
    return [...shaft, ...head1, ...head2];
  }, [vertical, length, ink, seed]);

  return (
    <svg width={w} height={h} style={{ display: "block", margin: vertical ? "2px auto" : "0 2px" }}>
      {paths.map((p, i) => (
        <path
          key={i}
          d={p.d}
          fill="none"
          stroke={p.stroke}
          strokeWidth={p.strokeWidth}
          strokeLinecap="round"
          strokeDasharray={length * 1.4}
          strokeDashoffset={length * 1.4 * (1 - progress)}
        />
      ))}
    </svg>
  );
};

export const SketchDiagram: React.FC<{ diagram: DiagramSpec; baseFrame?: number }> = ({
  diagram,
  baseFrame = 10,
}) => {
  const frame = useCurrentFrame();
  const ink: InkColor = diagram.ink || "blue";

  if (diagram.kind === "table" && diagram.headers && diagram.rows) {
    const headers = diagram.headers;
    const rows = diagram.rows;
    return (
      <RoughBox width={700} height={90 + rows.length * 68} ink="black" startFrame={baseFrame} seed={45} fillTint="rgba(255,255,255,0.82)">
        {diagram.title && (
          <div style={{ fontFamily: "'Caveat', cursive", fontSize: 34, fontWeight: 700, color: INK_HEX.blue, marginBottom: 8 }}>
            {diagram.title}
          </div>
        )}
        <div style={{ display: "grid", gridTemplateColumns: `repeat(${headers.length}, 1fr)`, gap: 10, borderBottom: "2.5px dashed #1D4ED8", paddingBottom: 8 }}>
          {headers.map((h, i) => (
            <div key={i} style={{ fontFamily: "'Caveat', cursive", fontSize: 30, fontWeight: 700, color: INK_HEX.blue }}>
              {h}
            </div>
          ))}
        </div>
        {rows.map((r, rIdx) => {
          const op = interpolate(frame, [baseFrame + 8 + rIdx * 8, baseFrame + 16 + rIdx * 8], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          const isHl = diagram.highlightRow === rIdx;
          return (
            <div
              key={rIdx}
              style={{
                display: "grid",
                gridTemplateColumns: `repeat(${headers.length}, 1fr)`,
                gap: 10,
                padding: "9px 6px",
                borderBottom: "1.5px dashed rgba(24,24,27,0.22)",
                background: isHl ? "rgba(253,224,71,0.48)" : "transparent",
                borderRadius: 6,
                opacity: op,
              }}
            >
              {r.map((cell, cIdx) => (
                <div
                  key={cIdx}
                  style={{
                    fontFamily: "'Patrick Hand', cursive",
                    fontSize: 27,
                    color: isHl ? INK_HEX.red : INK_HEX.black,
                    fontWeight: isHl ? 700 : 400,
                  }}
                >
                  {cell}
                </div>
              ))}
            </div>
          );
        })}
      </RoughBox>
    );
  }

  const items = diagram.items || [];
  if (diagram.kind === "code_trace") {
    return (
      <RoughBox width={680} height={84 + items.length * 46} ink="black" startFrame={baseFrame} seed={63} fillTint="rgba(241,245,249,0.9)">
        <div style={{ fontFamily: "'Caveat', cursive", fontSize: 32, fontWeight: 700, color: INK_HEX.red, marginBottom: 8 }}>
          {diagram.title || "Hand-Trace Code / Steps:"}
        </div>
        {items.map((line, i) => {
          const op = interpolate(frame, [baseFrame + i * 10, baseFrame + 8 + i * 10], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          return (
            <div
              key={i}
              style={{
                fontFamily: "'Patrick Hand', cursive",
                fontSize: 28,
                color: line.includes("//") || line.includes("#") ? INK_HEX.green : INK_HEX.black,
                padding: "4px 8px",
                opacity: op,
              }}
            >
              {line}
            </div>
          );
        })}
      </RoughBox>
    );
  }

  // Flowchart / Layers / Timeline stack drawn step by step with sketchy boxes & arrows
  const showArrows = diagram.kind === "flowchart" || diagram.kind === "timeline";
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4 }}>
      {diagram.title && (
        <div style={{ fontFamily: "'Caveat', cursive", fontSize: 36, fontWeight: 700, color: INK_HEX[ink], marginBottom: 6 }}>
          {diagram.title}
        </div>
      )}
      {items.map((label, idx) => {
        const start = baseFrame + idx * 10;
        const paletteCycle: InkColor[] = ["blue", "black", "green", "red"];
        const boxInk = diagram.kind === "layers" ? paletteCycle[idx % paletteCycle.length] : ink;
        return (
          <React.Fragment key={idx}>
            <RoughBox width={580} height={68} ink={boxInk} startFrame={start} seed={20 + idx * 7} fillTint={idx === 0 ? "rgba(253,224,71,0.35)" : "rgba(255,255,255,0.78)"}>
              <div style={{ fontFamily: "'Patrick Hand', cursive", fontSize: 30, color: INK_HEX.black, textAlign: "center" }}>
                {label}
              </div>
            </RoughBox>
            {showArrows && idx < items.length - 1 && (
              <SketchArrow vertical length={28} ink="red" startFrame={start + 6} seed={90 + idx} />
            )}
          </React.Fragment>
        );
      })}
    </div>
  );
};
