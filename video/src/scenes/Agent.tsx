import { Audio } from "@remotion/media";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import React from "react";
import { AbsoluteFill, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { Captions } from "../components/Captions";
import voice from "../data/voice/agent.json";
import { clamp, makeCue } from "../lib/cues";
import { colors, fonts } from "../theme";

const mono = loadMono("normal", { weights: ["600"], subsets: ["latin"] }).fontFamily;

// The real request used in the demo scene.
const REQUEST = "דנה כהן לא יכולה לעבוד ביום שני הבא. תעדכן את הסידור.";

const AGENT = { x: 980, y: 470, r: 135 };
const TOOLS = [
  { name: "get_week", he: "קורא את השבוע", cue: "קורא" },
  { name: "update_availability", he: "מעדכן זמינות", cue: "מעדכן" },
  { name: "solve_schedule", he: "בונה סידור (OR-Tools)", cue: "בונה" },
  { name: "validate_schedule", he: "בודק הפרות", cue: "ובודק" },
];
const TOOL_BOX = { x: 110, w: 560, h: 124, top: 222, gap: 34 };
const toolY = (i: number) => TOOL_BOX.top + i * (TOOL_BOX.h + TOOL_BOX.gap) + TOOL_BOX.h / 2;

// A connector that draws itself from `from` to `to`.
const Wire: React.FC<{ d: string; at: number; color: string }> = ({ d, at, color }) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame, [at, at + 14], [1, 0], clamp);
  return (
    <path
      d={d}
      fill="none"
      stroke={color}
      strokeWidth={4}
      strokeLinecap="round"
      pathLength={1}
      strokeDasharray="1"
      strokeDashoffset={p}
    />
  );
};

export const Agent: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cue = makeCue(voice.words, fps);

  const agentAt = cue("סוכן", 0);
  const typeFrom = cue("המנהל");
  const typeTo = cue("חופשית", 0, 20);
  const toolsAt = cue("כלים", 0, -6);
  const decideAt = cue("המודל");
  const computeAt = cue("החישוב", 0, -4);

  const agentIn = spring({ frame: frame - agentAt, fps, config: { damping: 13 } });
  const bubbleIn = spring({ frame: frame - typeFrom + 4, fps, config: { damping: 16 } });
  const typed = Math.round(interpolate(frame, [typeFrom, typeTo], [0, REQUEST.length], clamp));
  const pulse = 1 + 0.04 * Math.sin(frame / 6) * interpolate(frame, [decideAt, decideAt + 6], [0, 1], clamp);
  const deciding = frame >= decideAt && frame < computeAt;
  const computing = frame >= computeAt;

  return (
    <AbsoluteFill style={{ fontFamily: fonts.body }}>
      <Background />

      <svg width={1920} height={1080} style={{ position: "absolute" }}>
        <Wire
          d={`M 1330 ${AGENT.y} L ${AGENT.x + AGENT.r + 10} ${AGENT.y}`}
          at={typeTo - 6}
          color={colors.paperDim}
        />
        {TOOLS.map((t, i) => (
          <Wire
            key={t.name}
            d={`M ${AGENT.x - AGENT.r - 10} ${AGENT.y} C 800 ${AGENT.y}, 780 ${toolY(i)}, ${TOOL_BOX.x + TOOL_BOX.w + 10} ${toolY(i)}`}
            at={cue(t.cue, 0, -8)}
            color={computing ? colors.amber : "#7b7f86"}
          />
        ))}
      </svg>

      {/* manager request */}
      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: 1340,
          top: 330,
          width: 470,
          padding: "24px 28px",
          borderRadius: "22px 22px 4px 22px",
          background: colors.paper,
          color: colors.ink,
          opacity: bubbleIn,
          scale: `${0.85 + 0.15 * bubbleIn}`,
          boxShadow: "0 20px 50px rgba(0,0,0,0.4)",
        }}
      >
        <div style={{ fontSize: 24, color: "#6B6F76", marginBottom: 8 }}>מנהל המשמרת</div>
        <div style={{ fontSize: 36, fontWeight: 500, lineHeight: 1.3, minHeight: 140 }}>
          {REQUEST.slice(0, typed)}
          <span style={{ opacity: frame % 20 < 10 && typed < REQUEST.length ? 1 : 0 }}>|</span>
        </div>
      </div>

      {/* the agent */}
      <div
        style={{
          position: "absolute",
          left: AGENT.x - AGENT.r,
          top: AGENT.y - AGENT.r,
          width: AGENT.r * 2,
          height: AGENT.r * 2,
          borderRadius: AGENT.r,
          background: `radial-gradient(circle at 40% 35%, #c2650f, ${colors.accent} 60%, #7a3807)`,
          boxShadow: `0 0 ${deciding ? 90 : 40}px rgba(242,181,68,${deciding ? 0.55 : 0.25})`,
          scale: `${agentIn * pulse}`,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          color: colors.paper,
        }}
      >
        <div style={{ fontFamily: fonts.heading, fontSize: 56 }}>סוכן</div>
        <div style={{ fontSize: 24, opacity: 0.85 }}>מודל שפה</div>
      </div>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: AGENT.x - 220,
          width: 440,
          top: AGENT.y + AGENT.r + 30,
          textAlign: "center",
          fontSize: 34,
          fontWeight: 700,
          color: colors.amber,
          opacity: interpolate(frame, [decideAt, decideAt + 8], [0, 1], clamp),
        }}
      >
        מחליט מה לעשות
      </div>

      {/* the four tools */}
      {TOOLS.map((t, i) => {
        const at = cue(t.cue, 0, -6);
        const s = spring({ frame: frame - at, fps, config: { damping: 15 } });
        const lit = (frame >= at && frame < at + 26) || computing;
        return (
          <div
            key={t.name}
            dir="rtl"
            style={{
              position: "absolute",
              left: TOOL_BOX.x,
              top: toolY(i) - TOOL_BOX.h / 2,
              width: TOOL_BOX.w,
              height: TOOL_BOX.h,
              padding: "0 30px",
              borderRadius: 18,
              background: lit ? "#2d2a22" : "#202327",
              border: `2px solid ${lit ? colors.amber : colors.panelEdge}`,
              display: "flex",
              flexDirection: "column",
              justifyContent: "center",
              gap: 6,
              opacity: frame < toolsAt ? 0 : s,
              translate: `${interpolate(s, [0, 1], [-40, 0])}px 0px`,
            }}
          >
            <div style={{ fontFamily: mono, fontSize: 30, color: lit ? colors.amber : colors.paper, direction: "ltr", textAlign: "right" }}>
              {t.name}
            </div>
            <div style={{ fontSize: 28, color: colors.paperDim }}>{t.he}</div>
          </div>
        );
      })}
      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: TOOL_BOX.x,
          width: TOOL_BOX.w,
          top: 135,
          textAlign: "center",
          fontSize: 34,
          fontWeight: 700,
          color: colors.amber,
          opacity: interpolate(frame, [computeAt, computeAt + 8], [0, 1], clamp),
        }}
      >
        כל החישוב כאן, בקוד
      </div>

      <Captions words={voice.words} />
      <Audio src={staticFile("voice/agent.mp3")} />
    </AbsoluteFill>
  );
};
