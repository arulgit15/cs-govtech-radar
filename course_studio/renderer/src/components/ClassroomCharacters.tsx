import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { StudentDoubt } from "../types";
import { INK_HEX, RoughBox } from "./SketchPrimitives";

export const ClassroomCharacters: React.FC<{
  doubt?: StudentDoubt;
  isQuiz?: boolean;
}> = ({ doubt, isQuiz = false }) => {
  const frame = useCurrentFrame();
  // Gentle 2.4s loop gesture (30fps -> 72 frames) tied to teaching performance
  const armAngle = Math.sin((frame / 72) * Math.PI * 2) * 7;
  const bobY = Math.sin((frame / 72) * Math.PI * 2) * 3.5;

  const doubtFade = doubt
    ? interpolate(frame, [28, 38], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
    : 0;

  return (
    <>
      {/* Student Doubt Speech Bubble (when active on slide) */}
      {doubt && (
        <div
          style={{
            position: "absolute",
            left: 0,
            bottom: 8,
            width: 560,
            zIndex: 6,
            opacity: doubtFade,
            transform: `translateY(${(1 - doubtFade) * 14}px) rotate(-0.8deg)`,
          }}
        >
          <RoughBox width={560} height={134} ink="red" seed={88} fillTint="#FEF2F2">
            <div style={{ fontFamily: "'Caveat', cursive", fontSize: 26, fontWeight: 700, color: INK_HEX.red }}>
              Student Doubt: "{doubt.question}"
            </div>
            <div style={{ fontFamily: "'Patrick Hand', cursive", fontSize: 24, color: INK_HEX.green, marginTop: 4 }}>
              ✓ Teacher Tip: {doubt.teacherReply}
            </div>
          </RoughBox>
        </div>
      )}

      {/* Teacher Doodle Character + Pointer (bottom right margin, safe from main notes) */}
      <div
        style={{
          position: "absolute",
          right: -12,
          bottom: 4,
          zIndex: 5,
          transform: `translateY(${bobY}px)`,
          pointerEvents: "none",
        }}
      >
        <svg width="210" height="235" viewBox="0 0 230 260" xmlns="http://www.w3.org/2000/svg">
          <ellipse cx="118" cy="246" rx="48" ry="7" fill="rgba(15,23,42,0.14)" />
          {/* Legs */}
          <path d="M106,182 L90,240 L76,242" fill="none" stroke="#18181B" strokeWidth="6.5" strokeLinecap="round" />
          <path d="M130,182 L146,240 L162,242" fill="none" stroke="#18181B" strokeWidth="6.5" strokeLinecap="round" />
          {/* Teacher Blue Pen Hoodie / Coat */}
          <path d="M90,104 C90,94 146,94 146,104 L152,182 C152,188 84,188 84,182 Z" fill="#1D4ED8" stroke="#18181B" strokeWidth="4.5" />
          {/* Red Tie / Notebook Pen Pocket */}
          <polygon points="118,104 124,138 118,150 112,138" fill="#DC2626" />
          {/* Animated Pointing Arm & Pointer Stick */}
          <g transform={`rotate(${armAngle} 96 116)`}>
            <path d="M96,118 Q64,108 42,88" fill="none" stroke="#18181B" strokeWidth="6.5" strokeLinecap="round" />
            <line x1="42" y1="88" x2="10" y2="54" stroke="#DC2626" strokeWidth="4.5" strokeLinecap="round" />
          </g>
          {/* Other Arm holding Red/Yellow Chalk Marker */}
          <path d="M140,118 Q166,138 172,158" fill="none" stroke="#18181B" strokeWidth="6.5" strokeLinecap="round" />
          {/* Hand-drawn Head with Glasses */}
          <circle cx="118" cy="64" r="34" fill="#FFFFFF" stroke="#18181B" strokeWidth="4.5" />
          <rect x="93" y="56" width="20" height="15" rx="4" fill="none" stroke="#18181B" strokeWidth="3" />
          <rect x="123" y="56" width="20" height="15" rx="4" fill="none" stroke="#18181B" strokeWidth="3" />
          <line x1="113" y1="64" x2="123" y2="64" stroke="#18181B" strokeWidth="3" />
          <circle cx="103" cy="64" r="3.5" fill="#18181B" />
          <circle cx="133" cy="64" r="3.5" fill="#18181B" />
          <path d={isQuiz ? "M108,82 Q118,76 128,82" : "M107,78 Q118,88 129,78"} fill="none" stroke="#18181B" strokeWidth="3.5" strokeLinecap="round" />
        </svg>
      </div>
    </>
  );
};
