import "@fontsource/caveat/700.css";
import "@fontsource/patrick-hand/400.css";
import "@fontsource/architects-daughter/400.css";
import React from "react";
import { Composition, type CalculateMetadataFunction } from "remotion";
import { ChapterComposition } from "./ChapterComposition";
import type { LessonManifest } from "./types";

const DEFAULT_MANIFEST: LessonManifest = {
  examName: "ICAR ASRB Technical (T-3 / T-4)",
  subjectName: "IT & Computer Science",
  chapterTitle: "00. Exam Blueprint & 60-Day Strategy",
  fps: 30,
  slides: [
    {
      slideId: 1,
      topicTag: "Strategy & Marks Weightage",
      title: "How ICAR T-3 / T-4 Selection Actually Works",
      titleClarifier: "100 + 100 = 200 Marks Pattern",
      slideType: "diagram",
      durationSec: 12,
      points: [
        {
          text: "No Interview for T-3 / T-4 Technical — 100% CBT Merit!",
          clarifier: "Every single MCQ mark directly decides your rank",
          ink: "blue",
          annotation: "highlight",
          highlightPhrase: "100% CBT Merit",
        },
        {
          text: "Negative Marking: -1/3 or -0.25 per wrong guess",
          clarifier: "Never guess blindly — eliminate 2 options first",
          ink: "red",
          annotation: "underline",
        },
        {
          text: "CS/IT Domain Part-II decides final top-10 cutoff",
          clarifier: "OS, DBMS, Networks & DS carry highest weightage",
          ink: "green",
          annotation: "box",
        },
      ],
      diagram: {
        kind: "table",
        title: "Exam Pattern Snapshot",
        headers: ["Paper", "Questions", "Weightage"],
        rows: [
          ["Part I: GK/Quant/Agri", "25 each (100 Q)", "Qualifying + Base"],
          ["Part II: Core IT / CS", "100 Core Qs", "Final Rank Maker"],
        ],
        highlightRow: 1,
      },
      sideNotes: [
        { text: "Zero interview = high ROI on technical PYQs!", ink: "red", position: "corner" },
      ],
      doubt: {
        question: "Should I spend equal time on Agri & C++?",
        teacherReply: "No! Lock 75+ in CS/IT core first, then boost GK/Agri PYQs.",
      },
    },
  ],
};

const calculateMetadata: CalculateMetadataFunction<LessonManifest> = ({ props }) => {
  const fps = props.fps || 30;
  const totalFrames = (props.slides || []).reduce(
    (acc, s) => acc + Math.max(fps * 2, Math.ceil((s.durationSec || 6) * fps)),
    0
  );
  return {
    durationInFrames: Math.max(fps * 3, totalFrames),
    fps,
    width: 1920,
    height: 1080,
  };
};

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="ChapterClass"
      component={ChapterComposition}
      durationInFrames={360}
      fps={30}
      width={1920}
      height={1080}
      defaultProps={DEFAULT_MANIFEST}
      calculateMetadata={calculateMetadata}
    />
  );
};
