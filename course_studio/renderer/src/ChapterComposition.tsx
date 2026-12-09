import React from "react";
import { Audio, Sequence, staticFile } from "remotion";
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
}) => {
  const safeFps = fps || 30;
  let runningFrame = 0;

  return (
    <div style={{ width: 1920, height: 1080, backgroundColor: "#FDFBF7" }}>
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
    </div>
  );
};
