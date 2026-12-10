import React from "react";
import { Audio, Sequence, staticFile, useCurrentFrame } from "remotion";
import type { LessonManifest } from "./types";
import { A4NotebookPage } from "./components/A4NotebookPage";
import { NotebookSlideView } from "./components/NotebookSlideView";

export const ChapterComposition: React.FC<LessonManifest> = ({
  examName,
  subjectName,
  chapterTitle,
  fps,
  slides,
  masterAudioFile,
  captions,
}) => {
  const safeFps = fps || 30;
  const frame = useCurrentFrame();
  const currentSec = frame / safeFps;
  const activeCue = (captions || []).find(
    (c) => currentSec >= c.startSec && currentSec <= c.endSec
  );

  let runningFrame = 0;

  return (
    <div style={{ position: "relative", width: 1920, height: 1080, backgroundColor: "#FDFBF7" }}>
      {masterAudioFile && <Audio src={staticFile(masterAudioFile)} />}

      {slides.map((slide, idx) => {
        const durationFrames = Math.max(safeFps * 2, Math.ceil((slide.durationSec || 6) * safeFps));
        const fromFrame = runningFrame;
        runningFrame += durationFrames;

        return (
          <Sequence key={slide.slideId || idx} from={fromFrame} durationInFrames={durationFrames}>
            {!masterAudioFile && slide.audioFile && (
              <Audio src={staticFile(slide.audioFile)} />
            )}
            <A4NotebookPage
              examName={examName}
              subjectName={subjectName}
              chapterTitle={chapterTitle}
              topicTag={slide.topicTag}
              examTier={slide.examTier}
              pageNumber={idx + 1}
              totalPages={slides.length}
            >
              <NotebookSlideView slide={slide} slideIndex={idx} />
            </A4NotebookPage>
          </Sequence>
        );
      })}

      {/* Dual-Layer Burned-In Mobile-Readable Bottom Captions */}
      {activeCue && (
        <div
          style={{
            position: "absolute",
            left: "50%",
            bottom: 46,
            transform: "translateX(-50%)",
            zIndex: 25,
            maxWidth: 1180,
            background: "rgba(15, 23, 42, 0.90)",
            color: "#FFFFFF",
            border: "2.5px solid #FACC15",
            borderRadius: 12,
            padding: "8px 24px",
            fontFamily: "'Patrick Hand', 'Segoe UI', sans-serif",
            fontSize: 30,
            fontWeight: 700,
            letterSpacing: "0.01em",
            textAlign: "center",
            boxShadow: "0 8px 20px rgba(0,0,0,0.22)",
            pointerEvents: "none",
          }}
        >
          {activeCue.text}
        </div>
      )}
    </div>
  );
};
