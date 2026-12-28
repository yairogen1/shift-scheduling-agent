import { Audio } from "@remotion/media";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { Captions } from "../components/Captions";
import config from "../data/config.json";
import voice from "../data/voice/arch.json";
import { clamp, makeCue } from "../lib/cues";
import { colors, fonts } from "../theme";

const mono = loadMono("normal", { weights: ["400", "600"], subsets: ["latin"] }).fontFamily;

const PROVIDERS: Record<string, string> = { openrouter: "OpenRouter", google: "Google" };

type P = { x: number; y: number };
const N = {
  user: { x: 1700, y: 290 },
  ui: { x: 1330, y: 290 },
  loop: { x: 930, y: 290 },
  tools: { x: 530, y: 290 },
  data: { x: 200, y: 290 },
  model: { x: 930, y: 600 },
} satisfies Record<string, P>;

const Node: React.FC<{ p: P; title: string; sub: string; at: number; accent?: boolean; w?: number }> = ({
  p,
  title,
  sub,
  at,
  accent,
  w = 280,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 14 } });
  return (
    <div
      dir="rtl"
      style={{
        position: "absolute",
        left: p.x - w / 2,
        top: p.y - 62,
        width: w,
        height: 124,
        borderRadius: 20,
        background: accent ? `linear-gradient(160deg, #c2650f, ${colors.accent})` : "#24272B",
        border: `2px solid ${accent ? colors.amber : colors.panelEdge}`,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        gap: 6,
        opacity: s,
        scale: `${0.8 + 0.2 * s}`,
        boxShadow: accent ? "0 0 50px rgba(242,181,68,0.25)" : "none",
      }}
    >
      <div style={{ fontFamily: fonts.heading, fontSize: 38, color: colors.paper }}>{title}</div>
      <div style={{ fontFamily: mono, fontSize: 21, color: accent ? "#FBE3C4" : colors.paperDim, direction: "ltr" }}>
        {sub}
      </div>
    </div>
  );
};

const Edge: React.FC<{ a: P; b: P; at: number }> = ({ a, b, at }) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame, [at, at + 12], [1, 0], clamp);
  return (
    <line
      x1={a.x}
      y1={a.y}
      x2={b.x}
      y2={b.y}
      stroke="#5c6067"
      strokeWidth={4}
      pathLength={1}
      strokeDasharray="1"
      strokeDashoffset={p}
    />
  );
};

// A message travelling along an edge.
const Packet: React.FC<{ a: P; b: P; at: number; label: string; dur?: number; tone?: string }> = ({
  a,
  b,
  at,
  label,
  dur = 22,
  tone = colors.amber,
}) => {
  const frame = useCurrentFrame();
  if (frame < at || frame > at + dur + 14) return null;
  const t = interpolate(frame, [at, at + dur], [0, 1], { ...clamp, easing: Easing.inOut(Easing.cubic) });
  const fade = interpolate(frame, [at, at + 4, at + dur + 4, at + dur + 14], [0, 1, 1, 0], clamp);
  return (
    <div
      style={{
        position: "absolute",
        left: a.x + (b.x - a.x) * t,
        top: a.y + (b.y - a.y) * t,
        translate: "-50% -50%",
        padding: "6px 14px",
        borderRadius: 999,
        background: tone,
        color: colors.ink,
        fontFamily: mono,
        fontWeight: 600,
        fontSize: 22,
        whiteSpace: "nowrap",
        opacity: fade,
        boxShadow: "0 8px 24px rgba(0,0,0,0.35)",
      }}
    >
      {label}
    </div>
  );
};

// config.toml model entry; the model line is retyped to the other model.
const ConfigCard: React.FC<{ at: number; swapAt: number }> = ({ at, swapAt }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 16 } });
  const [a, b] = config.models;
  const retype = (from: string, to: string, start: number) => {
    const del = Math.round(interpolate(frame, [start, start + 10], [0, from.length], clamp));
    const add = Math.round(interpolate(frame, [start + 12, start + 30], [0, to.length], clamp));
    return frame < start + 11 ? from.slice(0, from.length - del) : to.slice(0, add);
  };
  const swapped = frame >= swapAt;
  const line = (k: string, v: string, hot = false) => (
    <div style={{ whiteSpace: "pre" }}>
      <span style={{ color: "#8fb7e0" }}>{k}</span>
      <span style={{ color: colors.paperDim }}> = </span>
      <span style={{ color: hot ? colors.amber : "#b7d4a0", background: hot ? "rgba(242,181,68,0.12)" : "none" }}>
        "{v}"
      </span>
    </div>
  );
  return (
    <div
      style={{
        position: "absolute",
        left: 1250,
        top: 450,
        width: 640,
        borderRadius: 18,
        background: "#111316",
        border: `1px solid ${colors.panelEdge}`,
        padding: "22px 28px",
        fontFamily: mono,
        fontSize: 20,
        lineHeight: 1.6,
        color: colors.paper,
        direction: "ltr",
        opacity: s,
        translate: `0px ${interpolate(s, [0, 1], [40, 0])}px`,
        boxShadow: "0 30px 70px rgba(0,0,0,0.5)",
      }}
    >
      <div style={{ color: "#6b6f76", fontSize: 20, marginBottom: 8 }}>
        config.toml · {frame >= swapAt + 12 ? "alternative" : "default"}
      </div>
      <div style={{ color: "#c792ea" }}>[[models]]</div>
      {line("label", swapped ? retype(a.label, b.label, swapAt) : a.label)}
      {line("provider", swapped ? retype(a.provider, b.provider, swapAt) : a.provider)}
      {line("model", swapped ? retype(a.model, b.model, swapAt) : a.model, true)}
    </div>
  );
};

export const Architecture: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cue = makeCue(voice.words, fps);
  const atUi = cue("ממשק");
  const atLoop = cue("ולולאת");
  const atModel = cue("למודל");
  const atTools = cue("הכלים", 0, -4);
  const atAsk = cue("מבקש");
  const atRun = cue("מריצה");
  const atBack = cue("ומחזירה");
  const atStop = cue("נעצרת");
  const atMax = cue("שנים");
  const atConfig = cue("רשומה");
  const atSwap = cue("החלפת");
  const atNoCode = cue("בקוד", 0, 6);
  const noCode = spring({ frame: frame - atNoCode, fps, config: { damping: 12 } });
  const stop = spring({ frame: frame - atStop, fps, config: { damping: 14 } });

  const below = (p: P, dy: number) => ({ x: p.x, y: p.y + dy });
  const shown = config.models[frame >= atSwap + 30 ? 1 : 0]; // the default first
  const shortModel = (id: string) => id.split("/").slice(-1)[0].replace(":free", "");

  return (
    <AbsoluteFill style={{ fontFamily: fonts.body }}>
      <Background />
      <div dir="rtl" style={{ position: "absolute", top: 60, right: 110, color: colors.paper }}>
        <div style={{ fontSize: 30, color: colors.amber, fontWeight: 500 }}>מאחורי הקלעים</div>
        <div style={{ fontFamily: fonts.heading, fontSize: 72, lineHeight: 1.1 }}>איך זה בנוי</div>
      </div>

      <svg width={1920} height={1080} style={{ position: "absolute" }}>
        <Edge a={N.user} b={N.ui} at={atUi} />
        <Edge a={N.ui} b={N.loop} at={atLoop} />
        <Edge a={N.loop} b={N.model} at={atModel} />
        <Edge a={N.loop} b={N.tools} at={atTools} />
        <Edge a={N.tools} b={N.data} at={atTools + 6} />
      </svg>

      <Node p={N.user} title="מנהל משמרת" sub="Hebrew, free text" at={atUi - 8} w={260} />
      <Node p={N.ui} title="ממשק" sub="Streamlit · app.py" at={atUi} />
      <Node p={N.loop} title="לולאת הסוכן" sub="agent/loop.py" at={atLoop} accent w={300} />
      <Node
        p={N.model}
        title="מודל שפה"
        sub={`${PROVIDERS[shown.provider]} · ${shortModel(shown.model)}`}
        at={atModel}
        w={540}
      />
      <Node p={N.tools} title="4 כלים" sub="tools/ · JSON" at={atTools} />
      <Node p={N.data} title="נתונים" sub="data/*.csv" at={atTools + 6} w={230} />

      <Packet a={below(N.loop, 70)} b={below(N.model, -70)} at={cue("ההנחיות")} label="system prompt" />
      <Packet a={below(N.loop, 70)} b={below(N.model, -70)} at={cue("השיחה")} label="history" />
      <Packet a={below(N.loop, 70)} b={below(N.model, -70)} at={cue("הגדרות")} label="tools" />
      <Packet a={below(N.model, -70)} b={below(N.loop, 70)} at={atAsk} label="tool_call" tone="#8fb7e0" dur={26} />
      <Packet a={N.loop} b={N.tools} at={atRun} label="solve_schedule()" tone="#8fb7e0" />
      <Packet a={N.tools} b={N.loop} at={atBack} label="{ JSON }" dur={18} tone="#b7d4a0" />
      <Packet a={below(N.loop, 70)} b={below(N.model, -70)} at={atBack + 22} label="{ JSON }" dur={18} tone="#b7d4a0" />

      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: N.loop.x - 300,
          top: 120,
          width: 600,
          textAlign: "center",
          fontSize: 28,
          color: colors.paper,
          opacity: stop,
        }}
      >
        עוצרת כשיש תשובה, או אחרי{" "}
        <span
          style={{
            fontFamily: mono,
            direction: "ltr",
            display: "inline-block",
            padding: "2px 10px",
            borderRadius: 8,
            background: frame >= atMax ? colors.amber : "transparent",
            color: frame >= atMax ? colors.ink : colors.amber,
          }}
        >
          max_steps = {config.max_steps}
        </span>
      </div>

      <ConfigCard at={atConfig} swapAt={atSwap} />
      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: 1250,
          top: 730,
          padding: "10px 22px",
          borderRadius: 999,
          background: "#2F6B3A",
          color: "white",
          fontSize: 30,
          fontWeight: 700,
          opacity: noCode,
          scale: `${0.7 + 0.3 * noCode}`,
        }}
      >
        ✓ אפס שורות קוד שונו
      </div>

      <Captions words={voice.words} />
      <Audio src={staticFile("voice/arch.mp3")} />
    </AbsoluteFill>
  );
};
