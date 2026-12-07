import { Audio } from "@remotion/media";
import React from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { Camera, FULL, type Rect } from "../components/Camera";
import { Captions } from "../components/Captions";
import { Clip } from "../components/Clip";
import { LiveBadge, ToolTrace } from "../components/Overlays";
import shots from "../data/shots/thursday.json";
import vType from "../data/voice/demo_type.json";
import vAgent from "../data/voice/demo_agent.json";
import vResult from "../data/voice/demo_result.json";
import vConfirm from "../data/voice/demo_confirm.json";
import { makeCue } from "../lib/cues";
import { colors, fonts, msToFrame } from "../theme";

const TAKE = "thursday";

// Regions of the recorded page (CSS px). Logged boxes come from capture_demo.py; the rest were
// measured on the recorded frames (metric cards: edge scan of thursday-result.jpg).
const R = {
  typing: { x: 980, y: 170, w: 760, h: 428 },
  // shifted so the chat sits to the right of the tool-trace panel
  steps: { x: 780, y: 230, w: 800, h: 450 },
  answer: { x: 760, y: 300, w: 860, h: 484 },
  thursday: { x: 120, y: 360, w: 760, h: 428 },
  metrics: { x: 60, y: 200, w: 1000, h: 563 },
  confirm: { x: 380, y: 640, w: 900, h: 506 },
} satisfies Record<string, Rect>;
const METRIC_VIOLATIONS = { x: 75, y: 247, width: 291, height: 92 };
const METRIC_CHANGED = { x: 381, y: 247, width: 333, height: 92 };

const TAIL = 12;
export const demoShots = (fps: number) => {
  const sec = (s: number) => Math.round(s * fps);
  const typeAt = Math.max(0, makeCue(vType.words, fps)("דנה") - sec(shots.typeStart));
  const a = Math.max(typeAt + sec(shots.submit), msToFrame(vType.endMs, fps) + TAIL);
  const b = Math.max(sec(shots.answer + 0.6 - shots.submit), msToFrame(vAgent.endMs, fps) + TAIL);
  const c = msToFrame(vResult.endMs, fps) + TAIL + 6;
  const d = Math.max(sec(shots.end - shots.result), msToFrame(vConfirm.endMs, fps) + TAIL);
  return { typeAt, a, b, c, d, total: a + b + c + d };
};

// Amber frame drawn in page coordinates, inside the camera.
const Highlight: React.FC<{ box: { x: number; y: number; width: number; height: number }; at: number }> = ({
  box,
  at,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 12 } });
  return (
    <div
      style={{
        position: "absolute",
        left: box.x - 4,
        top: box.y - 4,
        width: box.width + 8,
        height: box.height + 8,
        borderRadius: 6,
        border: `3px solid ${colors.accent}`,
        boxShadow: `0 0 0 ${interpolate(s, [0, 1], [30, 0])}px rgba(180,83,9,0)`,
        opacity: s,
        scale: `${interpolate(s, [0, 1], [1.25, 1])}`,
      }}
    />
  );
};

const Note: React.FC<{ text: string; x: number; y: number; at: number }> = ({ text, x, y, at }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 15 } });
  return (
    <div
      dir="rtl"
      style={{
        position: "absolute",
        right: 1920 - x,
        top: y,
        padding: "5px 11px",
        borderRadius: 6,
        background: colors.ink,
        color: colors.amber,
        fontFamily: fonts.body,
        fontWeight: 700,
        fontSize: 15,
        whiteSpace: "nowrap",
        opacity: s,
        translate: `${interpolate(s, [0, 1], [12, 0])}px 0px`,
      }}
    >
      {text}
    </div>
  );
};

const ShotType: React.FC<{ typeAt: number }> = ({ typeAt }) => {
  const { fps } = useVideoConfig();
  const sec = (s: number) => Math.round(s * fps);
  return (
    <>
      <Camera
        keys={[
          { at: 0, rect: FULL },
          { at: typeAt - 8, rect: R.typing },
        ]}
      >
        <Clip take={TAKE} srcFrom={0} srcTo={shots.submit} at={typeAt} stillBefore="start" stillAfter="typed" />
      </Camera>
      <Sequence durationInFrames={typeAt + sec(1)} layout="none">
        <LiveBadge />
      </Sequence>
      <Captions words={vType.words} />
      <Audio src={staticFile("voice/demo_type.mp3")} />
    </>
  );
};

const ShotAgent: React.FC = () => {
  const { fps } = useVideoConfig();
  const len = Math.round((shots.answer + 0.6 - shots.submit) * fps);
  return (
    <>
      <Camera keys={[{ at: 0, rect: R.typing }, { at: 24, rect: R.steps }, { at: len - 10, rect: R.answer }]}>
        <Clip take={TAKE} srcFrom={shots.submit} srcTo={shots.answer + 0.6} at={0} stillBefore="typed" stillAfter="answer" />
      </Camera>
      <ToolTrace s={shots} />
      <Captions words={vAgent.words} />
      <Audio src={staticFile("voice/demo_agent.mp3")} />
    </>
  );
};

const ShotResult: React.FC = () => {
  const { fps } = useVideoConfig();
  const cue = makeCue(vResult.words, fps);
  const toBoard = cue("דנה", 0, -10);
  const toMetrics = cue("אפס", 0, -14);
  const [cellMorning, cellEvening] = shots.changedBoxes;
  return (
    <>
      <Camera
        keys={[
          { at: 0, rect: R.answer },
          { at: toBoard - 4, rect: R.answer },
          { at: toBoard + 22, rect: R.thursday },
          { at: toMetrics, rect: R.thursday },
          { at: toMetrics + 20, rect: R.metrics },
        ]}
      >
        <Img src={staticFile(`capture/${TAKE}-result.jpg`)} style={{ position: "absolute", width: 1920, height: 1080 }} />
        <Highlight box={cellEvening} at={cue("רועי")} />
        <Note text="רועי עובר לערב, למלגזה" x={cellEvening.x - 10} y={cellEvening.y + 6} at={cue("רועי")} />
        <Highlight box={cellMorning} at={cue("ושירה")} />
        <Note text="שירה נכנסת לבוקר" x={cellMorning.x - 10} y={cellMorning.y + 64} at={cue("ושירה")} />
        <Highlight box={METRIC_CHANGED} at={toMetrics + 16} />
        <Highlight box={METRIC_VIOLATIONS} at={cue("הפרות")} />
      </Camera>
      <Captions words={vResult.words} />
      <Audio src={staticFile("voice/demo_result.mp3")} />
    </>
  );
};

const ShotConfirm: React.FC = () => {
  const { fps } = useVideoConfig();
  const click = Math.round(((shots.confirm ?? shots.result) - shots.result) * fps);
  return (
    <>
      <Camera keys={[{ at: 0, rect: R.metrics }, { at: 16, rect: R.confirm }, { at: click + 6, rect: R.confirm }, { at: click + 34, rect: FULL }]}>
        <Clip take={TAKE} srcFrom={shots.result} srcTo={shots.end} at={0} stillBefore="result" stillAfter="end" />
      </Camera>
      <Captions words={vConfirm.words} />
      <Audio src={staticFile("voice/demo_confirm.mp3")} />
    </>
  );
};

export const Demo: React.FC = () => {
  const { fps } = useVideoConfig();
  const t = demoShots(fps);
  return (
    <AbsoluteFill style={{ background: colors.paper }}>
      <Sequence name="Type" durationInFrames={t.a}>
        <ShotType typeAt={t.typeAt} />
      </Sequence>
      <Sequence name="Agent" from={t.a} durationInFrames={t.b}>
        <ShotAgent />
      </Sequence>
      <Sequence name="Result" from={t.a + t.b} durationInFrames={t.c}>
        <ShotResult />
      </Sequence>
      <Sequence name="Confirm" from={t.a + t.b + t.c} durationInFrames={t.d}>
        <ShotConfirm />
      </Sequence>
    </AbsoluteFill>
  );
};
