import { Audio } from "@remotion/media";
import React from "react";
import { AbsoluteFill, Img, interpolate, Sequence, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Camera, FULL, type Rect } from "../components/Camera";
import { Captions } from "../components/Captions";
import { Clip } from "../components/Clip";
import { LiveBadge, type Shots, ToolTrace } from "../components/Overlays";
import fridayShots from "../data/shots/friday.json";
import vType from "../data/voice/edge_type.json";
import vAgent from "../data/voice/edge_agent.json";
import vAnswer from "../data/voice/edge_answer.json";
import { makeCue } from "../lib/cues";
import { colors, fonts, msToFrame } from "../theme";

const shots = fridayShots as unknown as Shots;
const TAKE = "friday";
const RATE = 2; // the agent took 15 s on this request; shown at 2x and labelled as such

// Regions of the recorded page (CSS px), measured on the recorded frames.
const R = {
  typing: { x: 980, y: 170, w: 760, h: 428 },
  steps: { x: 780, y: 230, w: 800, h: 450 },
  answerTop: { x: 1000, y: 380, w: 760, h: 428 },
  options: { x: 1000, y: 652, w: 760, h: 428 },
} satisfies Record<string, Rect>;

const TAIL = 12;
const NOTE_TAIL = 45; // the voice now explains the wrong option while the note is on screen
export const edgeShots = (fps: number) => {
  const sec = (s: number) => Math.round(s * fps);
  const typeAt = Math.max(0, makeCue(vType.words, fps)("נבקש") - sec(shots.typeStart));
  const a = Math.max(typeAt + sec(shots.submit), msToFrame(vType.endMs, fps) + TAIL);
  const b = Math.max(Math.round(sec(shots.answer + 0.6 - shots.submit) / RATE), msToFrame(vAgent.endMs, fps) + TAIL);
  const c = msToFrame(vAnswer.endMs, fps) + NOTE_TAIL;
  return { typeAt, a, b, c, total: a + b + c };
};

const SpeedBadge: React.FC = () => (
  <div
    style={{
      position: "absolute",
      top: 40,
      right: 48,
      padding: "8px 18px",
      borderRadius: 999,
      background: colors.amber,
      color: colors.ink,
      fontFamily: fonts.body,
      fontWeight: 700,
      fontSize: 28,
      direction: "rtl",
    }}
  >
    ×{RATE} מהירות
  </div>
);

// Marker over a line of the agent's answer (page coordinates, inside the camera).
const Underline: React.FC<{ x: number; y: number; w: number; at: number }> = ({ x, y, w, at }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 200 } });
  return (
    <div
      style={{
        position: "absolute",
        left: x + w * (1 - s),
        top: y,
        width: w * s,
        height: 22,
        background: "rgba(242,181,68,0.42)",
        borderRadius: 4,
        mixBlendMode: "multiply",
      }}
    />
  );
};

const ShotAnswer: React.FC = () => {
  const { fps } = useVideoConfig();
  const frame = useCurrentFrame();
  const cue = makeCue(vAnswer.words, fps);
  const atMissing = cue("מלגזן");
  const atOptions = cue("אבל", 0, -8); // the camera is on the options when "ההצעה השנייה" is said
  const atBox = cue("להצעה");
  const atNote = cue("העברת");
  const box = interpolate(frame, [atBox, atBox + 8], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const note = interpolate(frame, [atNote, atNote + 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <>
      <Camera
        keys={[
          { at: 0, rect: R.answerTop },
          { at: atOptions - 4, rect: R.answerTop },
          { at: atOptions + 20, rect: R.options },
        ]}
      >
        <Img src={staticFile(`capture/${TAKE}-end.jpg`)} style={{ position: "absolute", width: 1920, height: 1080 }} />
        {/* the bold "מלגזן אחד / למשמרת בוקר ביום שישי" in the answer, measured on the frame */}
        <Underline x={1142} y={500} w={60} at={atMissing} />
        <Underline x={1096} y={527} w={266} at={atMissing + 6} />
        {/* option 2 of the answer: moving someone who already works that day only moves the gap */}
        <div
          style={{
            position: "absolute",
            left: 1112,
            top: 864,
            width: 438,
            height: 48,
            border: `2px solid ${colors.red}`,
            borderRadius: 6,
            opacity: box,
          }}
        />
      </Camera>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 150,
          left: 310,
          width: 1300,
          padding: "20px 32px",
          borderRadius: 16,
          background: colors.ink,
          borderInlineStart: `10px solid ${colors.red}`,
          color: colors.paper,
          fontFamily: fonts.body,
          fontSize: 38,
          lineHeight: 1.35,
          opacity: note,
        }}
      >
        <b style={{ color: "#ff8a80" }}>הצעה 2 שגויה.</b> הזזה באותו יום רק מעבירה את המחסור.
        <br />
        נדרשת זמינות נוספת, בהסכמת העובד.
      </div>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 44,
          left: 48,
          padding: "12px 22px",
          borderRadius: 14,
          background: colors.ink,
          color: colors.paper,
          fontFamily: fonts.body,
          fontSize: 30,
          fontWeight: 700,
          opacity: interpolate(frame, [4, 14], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
        }}
      >
        <span style={{ color: "#ff8a80" }}>✕</span> אין סידור חוקי · הסוכן לא ממציא
      </div>
      <Captions words={vAnswer.words} />
      <Audio src={staticFile("voice/edge_answer.mp3")} />
    </>
  );
};

export const EdgeCase: React.FC = () => {
  const { fps } = useVideoConfig();
  const t = edgeShots(fps);
  const len = Math.round(((shots.answer + 0.6 - shots.submit) * fps) / RATE);
  return (
    <AbsoluteFill style={{ background: colors.paper }}>
      <Sequence name="Type" durationInFrames={t.a}>
        <Camera keys={[{ at: 0, rect: FULL }, { at: t.typeAt - 8, rect: R.typing }]}>
          <Clip take={TAKE} srcFrom={0} srcTo={shots.submit} at={t.typeAt} stillBefore="start" stillAfter="typed" />
        </Camera>
        <LiveBadge />
        <Captions words={vType.words} />
        <Audio src={staticFile("voice/edge_type.mp3")} />
      </Sequence>
      <Sequence name="Agent" from={t.a} durationInFrames={t.b}>
        <Camera keys={[{ at: 0, rect: R.typing }, { at: 20, rect: R.steps }]}>
          <Clip
            take={TAKE}
            srcFrom={shots.submit}
            srcTo={shots.answer + 0.6}
            at={0}
            rate={RATE}
            stillBefore="typed"
            stillAfter="answer"
          />
        </Camera>
        <ToolTrace s={shots} rate={RATE} />
        <Sequence durationInFrames={len} layout="none">
          <SpeedBadge />
        </Sequence>
        <Captions words={vAgent.words} />
        <Audio src={staticFile("voice/edge_agent.mp3")} />
      </Sequence>
      <Sequence name="Answer" from={t.a + t.b} durationInFrames={t.c}>
        <ShotAnswer />
      </Sequence>
    </AbsoluteFill>
  );
};
