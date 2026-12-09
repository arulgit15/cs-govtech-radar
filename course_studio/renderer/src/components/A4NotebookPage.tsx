import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import type { ExamTier } from "../types";
import { INK_HEX, RoughUnderline } from "./SketchPrimitives";

const TIER_BADGE: Record<ExamTier, { label: string; bg: string; color: string; border: string }> = {
  foundation: { label: "FOUNDATION 0->1", bg: "#EFF6FF", color: "#1D4ED8", border: "#1D4ED8" },
  tier1_icar_ibps: { label: "TIER 1: ICAR / IBPS SO", bg: "#DCFCE7", color: "#15803D", border: "#15803D" },
  tier2_net_nic: { label: "TIER 2: UGC NET / NIC", bg: "#FEF9C3", color: "#92400E", border: "#D97706" },
  tier3_gate: { label: "TIER 3: GATE / BARC", bg: "#FEE2E2", color: "#DC2626", border: "#DC2626" },
};

export const A4NotebookPage: React.FC<{
  examName: string;
  subjectName: string;
  chapterTitle: string;
  topicTag: string;
  examTier?: ExamTier;
  pageNumber: number;
  totalPages: number;
  children: React.ReactNode;
}> = ({ examName, subjectName, chapterTitle, topicTag, examTier, pageNumber, totalPages, children }) => {
  const frame = useCurrentFrame();
  const progressPct = Math.round((pageNumber / Math.max(1, totalPages)) * 100);
  const fadeIn = interpolate(frame, [0, 8], [0.85, 1], { extrapolateRight: "clamp" });

  return (
    <div
      style={{
        position: "relative",
        width: 1920,
        height: 1080,
        overflow: "hidden",
        opacity: fadeIn,
        backgroundColor: "#FDFBF7",
        // Classic A4 Student Notebook: faint pale-blue horizontal ruled lines + vertical pink/red double margin
        backgroundImage: `
          linear-gradient(90deg, transparent 142px, #FCA5A5 142px, #FCA5A5 144px, transparent 144px, transparent 150px, #FCA5A5 150px, #FCA5A5 152px, transparent 152px),
          linear-gradient(#DBEAFE 1.5px, transparent 1.5px)
        `,
        backgroundSize: "100% 100%, 100% 48px",
        backgroundPosition: "0 0, 0 26px",
        display: "flex",
        flexDirection: "column",
        padding: "32px 68px 34px 176px",
      }}
    >
      {/* Subtle 3 A4 spiral/binder ring holes on the far left margin */}
      {[180, 540, 900].map((y) => (
        <div
          key={y}
          style={{
            position: "absolute",
            left: 44,
            top: y,
            width: 34,
            height: 34,
            borderRadius: "50%",
            background: "#E2E8F0",
            border: "2px solid #94A3B8",
            boxShadow: "inset 0 2px 6px rgba(15,23,42,0.22)",
          }}
        />
      ))}

      {/* Top Margin Notebook Header (Page tag, Date box & progress bar) */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-end",
          marginBottom: 14,
          paddingBottom: 6,
        }}
      >
        <div>
          <div style={{ fontFamily: "'Architects Daughter', cursive", fontSize: 22, color: INK_HEX.red, fontWeight: 700 }}>
            {examName}  •  {subjectName}  •  {topicTag}
          </div>
          <RoughUnderline width={540} ink="red" double seed={pageNumber * 5} />
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          {examTier && TIER_BADGE[examTier] && (
            <div
              style={{
                fontFamily: "'Architects Daughter', cursive",
                fontSize: 22,
                fontWeight: 700,
                color: TIER_BADGE[examTier].color,
                background: TIER_BADGE[examTier].bg,
                border: `2.5px solid ${TIER_BADGE[examTier].border}`,
                borderRadius: 10,
                padding: "3px 14px",
                transform: "rotate(0.8deg)",
              }}
            >
              {TIER_BADGE[examTier].label}
            </div>
          )}
          <div
            style={{
              fontFamily: "'Caveat', cursive",
              fontSize: 30,
              fontWeight: 700,
              color: INK_HEX.blue,
              border: "2px solid #1D4ED8",
              borderRadius: 10,
              padding: "3px 16px",
              background: "rgba(255,255,255,0.85)",
              transform: "rotate(-1deg)",
            }}
          >
            {chapterTitle}
          </div>
          <div
            style={{
              fontFamily: "'Caveat', cursive",
              fontSize: 32,
              fontWeight: 700,
              color: INK_HEX.black,
              border: "2px dashed #DC2626",
              borderRadius: 10,
              padding: "2px 16px",
              background: "#FEF9C3",
            }}
          >
            Page {pageNumber}/{totalPages}
          </div>
        </div>
      </div>

      {/* Main Notebook Body Area */}
      <div style={{ flex: 1, position: "relative", display: "flex", flexDirection: "column", justifyContent: "center" }}>
        {children}
      </div>

      {/* Bottom Thin Ink Progress Tracker */}
      <div style={{ display: "flex", alignItems: "center", gap: 16, marginTop: 8 }}>
        <span style={{ fontFamily: "'Patrick Hand', cursive", fontSize: 22, color: INK_HEX.blue }}>
          CS GovTech Radar Classroom Notes
        </span>
        <div style={{ flex: 1, height: 7, background: "rgba(29,78,216,0.14)", borderRadius: 99, overflow: "hidden" }}>
          <div style={{ width: `${progressPct}%`, height: "100%", background: "#DC2626" }} />
        </div>
        <span style={{ fontFamily: "'Patrick Hand', cursive", fontSize: 22, color: INK_HEX.green }}>
          Foundation + Exam PYQs
        </span>
      </div>
    </div>
  );
};
