import { Audio, Video } from "@remotion/media";
import React from "react";
import { AbsoluteFill, Img, interpolate, Sequence, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { Camera, FULL, type Rect } from "../components/Camera";
import { Captions } from "../components/Captions";
import { LiveBadge } from "../components/Overlays";
import cap from "../data/capture/midweek.json";
import v1 from "../data/voice/midweek_1.json";
import v2 from "../data/voice/midweek_2.json";
import { clamp, makeCue } from "../lib/cues";
import { colors, fonts, msToFrame } from "../theme";

// Real recording (tools/capture_demo.py midweek), the lecturer's case: the app's "now" is
// Wednesday 6/1 just before the evening shift. The manager approves the week, a forklift
// operator calls off for the evening, the agent fixes it, the manager approves again.
// Times, boxes and board cells come from the take's event log.
const TAKE = "midweek";
const FPS = 30;
type Box = { x: number; y: number; width: number; height: number };
type Cell = Box & { day: number; shift: string };
type Ev = { t: number; kind: string; msg?: number; n?: number; box?: Box; cells?: Cell[] };
const events = cap.events as Ev[];
const ev = (kind: string, pick: (e: Ev) => boolean = () => true) => events.find((e) => e.kind === kind && pick(e))!;
const msg0 = (e: Ev) => e.msg === 0;
const nth = (n: number) => (e: Ev) => e.n === n;

// What already happened when the call comes: Sunday-Tuesday (days 0-2) and this morning.
const cells = ev("grid", msg0).cells!;
const bbox = (cs: Cell[]): Rect => {
  const x = Math.min(...cs.map((c) => c.x));
  const y = Math.min(...cs.map((c) => c.y));
  return {
    x,
    y,
    w: Math.max(...cs.map((c) => c.x + c.width)) - x,
    h: Math.max(...cs.map((c) => c.y + c.height)) - y,
  };
};
const pastDays = bbox(cells.filter((c) => c.day < 3));
const thisMorning = bbox(cells.filter((c) => c.day === 3 && c.shift === "morning"));

const btn = (n: number) => ev("confirm_box", nth(n)).box!;
const around = (b: Box, w = 900, h = 506): Rect => ({ x: b.x + b.width / 2 - w / 2, y: b.y + b.height / 2 - h / 2, w, h });

// Clips of the take placed on the scene's timeline. Between clips the last frame is held.
type Part = { from: number; to: number; rate: number; start: number; len: number; still: string };
const part = (from: number, to: number, rate: number, start: number, still: string): Part => ({
  from,
  to,
  rate,
  start,
  len: Math.round(((to - from) * FPS) / rate),
  still,
});

// Shot 1: approval (lands on the word "אושר"), the call-off typed at 2x, the agent at 5x.
const TYPE_RATE = 2;
const WAIT_RATE = 5;
const s1 = (cue: (w: string) => number) => {
  const confirm0 = ev("confirm", nth(0)).t;
  const aFrom = ev("confirm_box", nth(0)).t - 0.9;
  const aStart = Math.max(0, cue("אושר") - Math.round((confirm0 - aFrom) * FPS));
  const A = part(aFrom, confirm0 + 1.4, 1, aStart, "approved");
  const typeFrom = ev("type_start", msg0).t - 0.3;
  const submit = ev("submit", msg0).t;
  const B = part(typeFrom, submit, TYPE_RATE, Math.max(A.start + A.len + 6, cue("ופתאום")), "typed");
  const C = part(submit, ev("answer_text", msg0).t + 0.1, WAIT_RATE, B.start + B.len, "a0");
  const answerAt = C.start + Math.round(((ev("answer", msg0).t - submit) * FPS) / WAIT_RATE);
  return { parts: [A, B, C], answerAt, end: C.start + C.len };
};
// Shot 2: the board; the second approval lands on the word "מאשר".
const s2 = (cue: (w: string) => number) => {
  const confirm1 = ev("confirm", nth(1)).t;
  const dFrom = ev("confirm_box", nth(1)).t - 0.6;
  const D = part(dFrom, confirm1 + 1.6, 1, Math.max(0, cue("מאשר") - Math.round((confirm1 - dFrom) * FPS)), "a1");
  return { parts: [D], end: D.start + D.len, clickAt: D.start + Math.round((confirm1 - dFrom) * FPS) };
};

const TAIL = 14;
export const midweekVoice2At = 0;
export const midweekShots = () => {
  const a = Math.max(s1(makeCue(v1.words, FPS)).end + 20, msToFrame(v1.endMs, FPS) + TAIL);
  const b = Math.max(s2(makeCue(v2.words, FPS)).end + 24, msToFrame(v2.endMs, FPS) + TAIL);
  return { a, b, total: a + b };
};

const fill: React.CSSProperties = { position: "absolute", width: 1920, height: 1080 };

const Play: React.FC<{ parts: Part[]; first: string }> = ({ parts, first }) => {
  const frame = useCurrentFrame();
  const done = parts.filter((p) => frame >= p.start + p.len);
  const still = done.length ? done[done.length - 1].still : first;
  return (
    <>
      <Img src={staticFile(`capture/${TAKE}-${still}.jpg`)} style={fill} />
      {parts.map((p) => (
        <Sequence key={p.start} from={p.start} durationInFrames={p.len} layout="none">
          <Video src={staticFile(`capture/${TAKE}.mp4`)} trimBefore={Math.round(p.from * FPS)} playbackRate={p.rate} muted style={fill} />
        </Sequence>
      ))}
    </>
  );
};

const Speed: React.FC<{ from: number; to: number }> = ({ from, to }) => {
  const frame = useCurrentFrame();
  return (
    <div
      style={{
        position: "absolute",
        top: 104,
        left: 48,
        padding: "6px 16px",
        borderRadius: 999,
        background: colors.amber,
        color: colors.ink,
        fontFamily: fonts.body,
        fontWeight: 700,
        fontSize: 24,
        direction: "rtl",
        opacity: frame >= from && frame < to ? 1 : 0,
      }}
    >
      ×{WAIT_RATE} מהירות · הסוכן עובד
    </div>
  );
};

const Shade: React.FC<{ r: Rect; s: number; label: string; size: number }> = ({ r, s, label, size }) => (
  <>
    <div style={{ position: "absolute", left: r.x - 2, top: r.y - 2, width: r.w + 4, height: r.h + 4, background: `rgba(22,24,27,${0.45 * s})`, borderRadius: 8 }} />
    <div dir="rtl" style={{ position: "absolute", left: r.x, width: r.w, top: r.y + r.h / 2 - size, textAlign: "center", fontFamily: fonts.body, fontSize: size, fontWeight: 700, color: colors.paper, opacity: s }}>
      <div style={{ display: "inline-block", padding: "8px 16px", borderRadius: 12, background: colors.ink, lineHeight: 1.25 }}>{label}</div>
    </div>
  </>
);

// Dim exactly what already happened (page coordinates, inside the camera): the past days,
// then this morning's shift.
const Past: React.FC<{ from: number }> = ({ from }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const days = spring({ frame: frame - from, fps, config: { damping: 200 } });
  const morning = spring({ frame: frame - from - 14, fps, config: { damping: 200 } });
  return (
    <>
      <Shade r={pastDays} s={days} label="עבר · נשאר כמו שהיה" size={26} />
      <Shade r={thisMorning} s={morning} label="הבוקר כבר היה" size={20} />
    </>
  );
};

const Now: React.FC<{ show: number }> = ({ show }) => {
  const frame = useCurrentFrame();
  return (
    <div
      dir="rtl"
      style={{
        position: "absolute",
        top: 40,
        right: 48,
        padding: "10px 22px",
        borderRadius: 14,
        background: colors.ink,
        color: colors.paper,
        fontFamily: fonts.body,
        fontSize: 28,
        fontWeight: 700,
        opacity: interpolate(frame, [show, show + 10], [0, 1], clamp),
      }}
    >
      רביעי 6/1 · <span style={{ color: colors.amber }}>רגע לפני משמרת הערב</span>
    </div>
  );
};

const Approved: React.FC<{ at: number; until?: number; text: string }> = ({ at, until = Infinity, text }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 14, stiffness: 160 } });
  return (
    <div
      dir="rtl"
      style={{
        position: "absolute",
        top: 104,
        right: 48,
        padding: "10px 22px",
        borderRadius: 14,
        background: "#2F6B3A", // the app's picker green
        color: colors.paper,
        fontFamily: fonts.body,
        fontSize: 28,
        fontWeight: 700,
        opacity: frame < at || frame >= until ? 0 : 1,
        transform: `scale(${0.6 + 0.4 * s})`,
        transformOrigin: "right center",
      }}
    >
      ✓ {text}
    </div>
  );
};

// Opens the second demo as a harder test, not as a new start. Leaves on "יום רביעי".
const TitleCard: React.FC<{ until: number }> = ({ until }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - 4, fps, config: { damping: 200 } });
  const line = spring({ frame: frame - 16, fps, config: { damping: 200 } });
  return (
    <AbsoluteFill style={{ opacity: interpolate(frame, [until - 14, until], [1, 0], clamp), color: colors.paper }}>
      <Background />
      <AbsoluteFill dir="rtl" style={{ alignItems: "center", justifyContent: "center", paddingBottom: 110 }}>
        <div style={{ fontFamily: fonts.heading, fontSize: 128, lineHeight: 1.1, opacity: s, translate: `0px ${interpolate(s, [0, 1], [24, 0])}px` }}>
          מבחן המציאות
        </div>
        <div style={{ width: 420 * line, height: 6, borderRadius: 3, background: colors.amber, margin: "26px 0" }} />
        <div style={{ fontFamily: fonts.body, fontSize: 50, fontWeight: 500, color: colors.amber, opacity: line }}>אירוע באמצע השבוע</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// Regions of the recorded page (CSS px).
const R = {
  chat: { x: 880, y: 150, w: 760, h: 540 },
  board: { x: 60, y: 380, w: 980, h: 600 },
} satisfies Record<string, Rect>;

const Shot1: React.FC = () => {
  const { fps } = useVideoConfig();
  const cue = makeCue(v1.words, fps);
  const t = s1(cue);
  const [A, B] = t.parts;
  const reveal = cue("יום");
  return (
    <>
      <Camera
        keys={[
          { at: 0, rect: FULL },
          { at: A.start - 16, rect: FULL },
          { at: A.start + 4, rect: around(btn(0)) },
          { at: A.start + A.len, rect: around(btn(0)) },
          { at: B.start, rect: R.chat },
        ]}
      >
        <Play parts={t.parts} first="start" />
      </Camera>
      <LiveBadge />
      <Speed from={t.parts[2].start} to={t.answerAt} />
      <Now show={reveal} />
      <Approved at={cue("אושר")} until={B.start} text="הסידור אושר" />
      <TitleCard until={reveal} />
      <Captions words={v1.words} />
      <Audio src={staticFile("voice/midweek_1.mp3")} />
    </>
  );
};

const Shot2: React.FC = () => {
  const { fps } = useVideoConfig();
  const cue = makeCue(v2.words, fps);
  const t = s2(cue);
  return (
    <>
      {/* The button sits under the caption bar here, so the camera stays on the board and a
          badge marks the click (its time comes from the take's log). */}
      <Camera keys={[{ at: 0, rect: R.chat }, { at: 22, rect: R.board }]}>
        <Play parts={t.parts} first="a0" />
        <Past from={cue("ראשון")} />
      </Camera>
      <LiveBadge />
      <Now show={0} />
      <Approved at={t.clickAt} text="אושר שוב · נשמר" />
      <Captions words={v2.words} />
      <Audio src={staticFile("voice/midweek_2.mp3")} />
    </>
  );
};

export const Midweek: React.FC = () => {
  const t = midweekShots();
  return (
    <AbsoluteFill style={{ background: colors.paper }}>
      <Sequence name="CallOff" durationInFrames={t.a}>
        <Shot1 />
      </Sequence>
      <Sequence name="Fixed" from={t.a} durationInFrames={t.b}>
        <Shot2 />
      </Sequence>
    </AbsoluteFill>
  );
};
