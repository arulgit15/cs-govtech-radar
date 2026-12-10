export type InkColor = "blue" | "black" | "red" | "green";
export type AnnotationType = "highlight" | "circle" | "underline" | "box" | "none";

export interface HandwrittenPoint {
  text: string;
  clarifier?: string; // Short student-friendly tag e.g. "basically ->", "trick!"
  ink?: InkColor;
  annotation?: AnnotationType;
  highlightPhrase?: string;
  revealAtSec?: number;
}

export interface SideNote {
  text: string;
  ink?: InkColor;
  position?: "margin" | "corner";
}

export interface StudentDoubt {
  question: string;
  teacherReply: string;
}

export interface DiagramSpec {
  kind: "flowchart" | "layers" | "table" | "timeline" | "code_trace";
  title?: string;
  items?: string[];         // Used for flowchart nodes, layers, timeline bars, code lines
  headers?: string[];       // Used for handwritten table
  rows?: string[][];        // Used for handwritten table rows
  highlightRow?: number;
  ink?: InkColor;
}

export interface QuizBlock {
  question: string;
  options: string[];
  correctIndex: number;
  trapNote: string;         // Explains why distractors trap students (-1 negative mark!)
  countdownSec?: number;    // Default 5s
}

export type ExamTier = "foundation" | "tier1_icar_ibps" | "tier2_net_nic" | "tier3_gate";

export interface NotebookSlide {
  slideId: number;
  topicTag: string;
  title: string;
  titleClarifier?: string;
  examTier?: ExamTier;
  slideType: "concept" | "diagram" | "numerical" | "quiz" | "summary";
  points: HandwrittenPoint[];
  diagram?: DiagramSpec;
  sideNotes: SideNote[];
  doubt?: StudentDoubt;
  quiz?: QuizBlock;
  durationSec: number;
  audioFile?: string;       // Static path relative to public/
}

export interface CaptionCue {
  startSec: number;
  endSec: number;
  text: string;
}

export interface LessonManifest {
  [key: string]: unknown;
  examName: string;
  subjectName: string;
  chapterTitle: string;
  fps: number;
  slides: NotebookSlide[];
  masterAudioFile?: string; // Single combined audio track aligned to slides
  captions?: CaptionCue[];
}
