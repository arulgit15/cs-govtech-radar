import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import type { InkColor, NotebookSlide } from "../types";
import { ClassroomCharacters } from "./ClassroomCharacters";
import {
  INK_HEX,
  RoughBox,
  RoughCircleBadge,
  RoughUnderline,
  SketchDiagram,
  YellowHighlightText,
} from "./SketchPrimitives";

function fontForInk(ink: InkColor | undefined, isHeading = false): string {
  if (isHeading) return "'Caveat', cursive";
  if (ink === "green") return "'Architects Daughter', cursive";
  return "'Patrick Hand', cursive";
}

export const NotebookSlideView: React.FC<{
  slide: NotebookSlide;
  slideIndex: number;
}> = ({ slide, slideIndex }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const hasDiagram = Boolean(slide.diagram);
  const isQuiz = slide.slideType === "quiz" && Boolean(slide.quiz);

  const titleOp = interpolate(frame, [0, 10], [0, 1], { extrapolateRight: "clamp" });

  // Timed interactive quiz reveal logic
  const countdownSec = slide.quiz?.countdownSec ?? 5;
  const totalSec = slide.durationSec;
  const revealAtSec = Math.max(4, totalSec - 4.5);
  const quizStartFrame = Math.round(2 * fps);
  const quizRevealFrame = Math.round(revealAtSec * fps);
  const isRevealed = frame >= quizRevealFrame;
  const secondsLeft = Math.max(
    0,
    Math.ceil(countdownSec - (frame - quizStartFrame) / Math.max(1, fps))
  );

  return (
    <div style={{ position: "relative", flex: 1, display: "flex", flexDirection: "column", justifyContent: "space-between", paddingBottom: slide.doubt ? 148 : 26 }}>
      {/* Slide Title + Handwritten Clarifier + Rough Underline */}
      <div style={{ opacity: titleOp, marginBottom: 14 }}>
        <div style={{ display: "flex", alignItems: "baseline", gap: 18, flexWrap: "wrap" }}>
          <h1
            style={{
              margin: 0,
              fontFamily: "'Caveat', cursive",
              fontSize: 60,
              fontWeight: 700,
              lineHeight: 1.05,
              color: INK_HEX.blue,
            }}
          >
            {slide.title}
          </h1>
          {slide.titleClarifier && (
            <span
              style={{
                fontFamily: "'Architects Daughter', cursive",
                fontSize: 28,
                color: INK_HEX.red,
                background: "rgba(253,224,71,0.55)",
                padding: "2px 14px",
                borderRadius: 10,
                transform: "rotate(-1deg)",
              }}
            >
              ↳ ({slide.titleClarifier})
            </span>
          )}
        </div>
        <RoughUnderline width={Math.min(1100, Math.max(420, slide.title.length * 24))} ink="blue" double seed={10 + slideIndex} />
      </div>

      {/* Interactive MCQ Quiz Mode OR 1/2-Column Notebook Layout */}
      {isQuiz && slide.quiz ? (
        <div style={{ display: "flex", gap: 36, alignItems: "flex-start", flex: 1, paddingTop: 6 }}>
          <div style={{ flex: 1.35 }}>
            <RoughBox width={940} height={120} ink="black" startFrame={4} seed={91} fillTint="rgba(255,255,255,0.88)">
              <div style={{ fontFamily: "'Caveat', cursive", fontSize: 38, fontWeight: 700, color: INK_HEX.black, lineHeight: 1.2 }}>
                Q. {slide.quiz.question}
              </div>
            </RoughBox>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 18, marginTop: 22, width: 940 }}>
              {slide.quiz.options.map((opt, idx) => {
                const isCorrect = idx === slide.quiz!.correctIndex;
                const ink: InkColor = isRevealed ? (isCorrect ? "green" : "red") : "blue";
                const fillTint = isRevealed
                  ? isCorrect
                    ? "rgba(220,252,231,0.92)"
                    : "rgba(254,226,226,0.55)"
                  : "rgba(255,255,255,0.82)";
                const startF = 12 + idx * 7;
                return (
                  <div key={idx} style={{ position: "relative" }}>
                    <RoughBox width={455} height={86} ink={ink} startFrame={startF} seed={30 + idx} fillTint={fillTint}>
                      <div
                        style={{
                          fontFamily: "'Patrick Hand', cursive",
                          fontSize: 31,
                          color: INK_HEX[ink],
                          textDecoration: isRevealed && !isCorrect ? "line-through" : "none",
                          fontWeight: isRevealed && isCorrect ? 700 : 400,
                        }}
                      >
                        ({String.fromCharCode(65 + idx)}) {opt}
                      </div>
                    </RoughBox>
                    {isRevealed && isCorrect && (
                      <RoughCircleBadge width={462} height={92} ink="green" startFrame={quizRevealFrame} seed={71} />
                    )}
                  </div>
                );
              })}
            </div>

            {isRevealed && (
              <div style={{ marginTop: 20, width: 940 }}>
                <RoughBox width={940} height={84} ink="red" startFrame={quizRevealFrame + 4} seed={105} fillTint="rgba(253,224,71,0.45)">
                  <div style={{ fontFamily: "'Architects Daughter', cursive", fontSize: 27, color: INK_HEX.red }}>
                    ★ Exam Trap Alert (-ve marking): {slide.quiz.trapNote}
                  </div>
                </RoughBox>
              </div>
            )}
          </div>

          {/* Right Timer & Quiz Rule Box */}
          <div style={{ flex: 0.75, display: "flex", flexDirection: "column", gap: 20, alignItems: "center", paddingTop: 12 }}>
            <div style={{ position: "relative" }}>
              <RoughBox
                width={320}
                height={180}
                ink={isRevealed ? "green" : "red"}
                startFrame={6}
                seed={52}
                fillTint={isRevealed ? "#DCFCE7" : "#FEF9C3"}
              >
                <div style={{ textAlign: "center" }}>
                  <div style={{ fontFamily: "'Architects Daughter', cursive", fontSize: 24, color: INK_HEX.black }}>
                    {isRevealed ? "ANSWER LOCKED" : "THINK & COMMENT!"}
                  </div>
                  <div style={{ fontFamily: "'Caveat', cursive", fontSize: 82, fontWeight: 700, color: isRevealed ? INK_HEX.green : INK_HEX.red, lineHeight: 1.05 }}>
                    {isRevealed ? `✓ (${String.fromCharCode(65 + slide.quiz.correctIndex)})` : `${secondsLeft}s`}
                  </div>
                </div>
              </RoughBox>
            </div>
            {slide.sideNotes.map((sn, i) => (
              <RoughBox key={i} width={340} height={86} ink={sn.ink || "green"} startFrame={18 + i * 10} seed={60 + i} fillTint="#FEFCE8">
                <div style={{ fontFamily: "'Architects Daughter', cursive", fontSize: 24, color: INK_HEX[sn.ink || "green"] }}>
                  ✎ {sn.text}
                </div>
              </RoughBox>
            ))}
          </div>
        </div>
      ) : (
        <div style={{ display: "flex", gap: 38, alignItems: "flex-start", flex: 1 }}>
          {/* Left Column: Handwritten Notebook Points */}
          <div style={{ flex: hasDiagram ? 1.15 : 1.5, display: "flex", flexDirection: "column", gap: 16 }}>
            {slide.points.map((pt, idx) => {
              const ink: InkColor = pt.ink || (idx % 3 === 0 ? "blue" : idx % 3 === 1 ? "black" : "green");
              const startF = pt.revealAtSec !== undefined ? Math.round(pt.revealAtSec * fps) : 8 + idx * 14;
              const op = interpolate(frame, [startF, startF + 10], [0, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
              });
              const slideY = interpolate(frame, [startF, startF + 10], [10, 0], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
              });

              const pointBody = (
                <div style={{ display: "flex", alignItems: "flex-start", gap: 14 }}>
                  <span style={{ fontFamily: "'Caveat', cursive", fontSize: 38, fontWeight: 700, color: INK_HEX.red, lineHeight: 1.05 }}>
                    →
                  </span>
                  <div style={{ flex: 1 }}>
                    <div
                      style={{
                        fontFamily: fontForInk(ink),
                        fontSize: hasDiagram ? 32 : 36,
                        lineHeight: 1.25,
                        color: INK_HEX[ink],
                      }}
                    >
                      <YellowHighlightText
                        text={pt.text}
                        highlightPhrase={pt.annotation === "highlight" ? pt.highlightPhrase : undefined}
                        startFrame={startF + 4}
                      />
                    </div>
                    {pt.clarifier && (
                      <div
                        style={{
                          fontFamily: "'Architects Daughter', cursive",
                          fontSize: 23,
                          color: INK_HEX.green,
                          marginTop: 3,
                        }}
                      >
                        ↳ i.e., {pt.clarifier}
                      </div>
                    )}
                    {pt.annotation === "underline" && (
                      <RoughUnderline width={380} ink="red" startFrame={startF + 6} seed={idx + 12} />
                    )}
                  </div>
                </div>
              );

              return (
                <div
                  key={idx}
                  style={{
                    position: "relative",
                    opacity: op,
                    transform: `translateY(${slideY}px)`,
                  }}
                >
                  {pt.annotation === "box" ? (
                    <RoughBox width={hasDiagram ? 780 : 1220} height={82} ink={ink} startFrame={startF} seed={70 + idx} fillTint="rgba(255,255,255,0.78)">
                      {pointBody}
                    </RoughBox>
                  ) : (
                    <div style={{ padding: "4px 6px", position: "relative" }}>
                      {pointBody}
                      {pt.annotation === "circle" && (
                        <RoughCircleBadge width={300} height={64} ink="red" startFrame={startF + 6} seed={55 + idx} />
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Right Column: Sketch Diagram + Sticky Side Notes */}
          <div style={{ flex: hasDiagram ? 0.95 : 0.45, display: "flex", flexDirection: "column", gap: 18, alignItems: "flex-end", paddingRight: 16 }}>
            {slide.diagram && <SketchDiagram diagram={slide.diagram} baseFrame={12} />}

            {slide.sideNotes.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 12, alignItems: "flex-end", marginTop: 4 }}>
                {slide.sideNotes.map((sn, i) => {
                  const sInk: InkColor = sn.ink || (i % 2 === 0 ? "red" : "green");
                  const tilt = i % 2 === 0 ? "-1.5deg" : "1.2deg";
                  return (
                    <div key={i} style={{ transform: `rotate(${tilt})` }}>
                      <RoughBox
                        width={hasDiagram ? 460 : 380}
                        height={74}
                        ink={sInk}
                        startFrame={20 + i * 10}
                        seed={110 + i * 3}
                        fillTint="#FEFCE8"
                      >
                        <div style={{ fontFamily: "'Architects Daughter', cursive", fontSize: 24, color: INK_HEX[sInk], lineHeight: 1.2 }}>
                          ★ Margin Tip: {sn.text}
                        </div>
                      </RoughBox>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Teacher Doodle & Optional Student Doubt Bubble */}
      <ClassroomCharacters doubt={slide.doubt} isQuiz={isQuiz} />
    </div>
  );
};
