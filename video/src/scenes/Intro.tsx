import { Audio } from "@remotion/media";
import React from "react";
import { AbsoluteFill, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ABSENT_ID, Board, FRIDAY } from "../components/Board";
import { Captions } from "../components/Captions";
import voice from "../data/voice/intro.json";
import board from "../data/board.json";
import { colors, fonts, msToFrame } from "../theme";

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const caller = board.cells[FRIDAY][0].find((p) => p.id === ABSENT_ID)!;

// Frame at which the narrator starts the first word containing `needle`.
const cue = (needle: string, fps: number) => {
  const w = voice.words.find((x) => x.text.includes(needle));
  if (!w) throw new Error(`cue word not in narration: ${needle}`);
  return msToFrame(w.startMs, fps);
};

// Incoming call card: "I can't make it on Friday".
const CallCard: React.FC<{ at: number }> = ({ at }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({ frame: frame - at, fps, config: { damping: 15 } });
  const ring = Math.sin(Math.max(0, frame - at) * 0.9) * 6 * Math.max(0, 1 - (frame - at) / 30);
  return (
    <div
      dir="rtl"
      style={{
        position: "absolute",
        top: 64,
        left: 110,
        width: 520,
        padding: "20px 26px",
        borderRadius: 20,
        background: colors.paper,
        color: colors.ink,
        fontFamily: fonts.body,
        boxShadow: "0 24px 60px rgba(0,0,0,0.45)",
        display: "flex",
        alignItems: "center",
        gap: 20,
        opacity: enter,
        translate: `${interpolate(enter, [0, 1], [-80, 0])}px 0px`,
      }}
    >
      <div
        style={{
          width: 64,
          height: 64,
          borderRadius: 32,
          background: colors.red,
          color: "white",
          fontSize: 34,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          rotate: `${ring}deg`,
        }}
      >
        ☎
      </div>
      <div>
        <div style={{ fontSize: 22, color: "#6B6F76" }}>שיחה נכנסת · {caller.name}, מלגזן</div>
        <div style={{ fontSize: 36, fontWeight: 700 }}>"אני לא יכול בשישי"</div>
      </div>
    </div>
  );
};

export const Intro: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const fillFrom = cue("בונה", fps);
  const fillTo = cue("ימים", fps) + 6;
  const callAt = cue("מתקשר", fps) - 6;
  const alertAt = cue("בשישי", fps);
  const collapseAt = cue("מחדש", fps) - 4;

  const zoom = interpolate(frame, [0, collapseAt], [1.04, 1], clamp);
  const titleIn = spring({ frame: frame - 4, fps, config: { damping: 200 } });

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse at 50% 35%, #23262b 0%, ${colors.ink} 70%)`,
      }}
    >
      {/* faint floor grid, like warehouse floor markings */}
      <AbsoluteFill
        style={{
          backgroundImage:
            "linear-gradient(rgba(255,255,255,0.025) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.025) 1px, transparent 1px)",
          backgroundSize: "60px 60px",
        }}
      />
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 70,
          right: 110,
          fontFamily: fonts.heading,
          color: colors.paper,
          opacity: titleIn,
          translate: `0px ${interpolate(titleIn, [0, 1], [20, 0])}px`,
        }}
      >
        <div style={{ fontSize: 30, color: colors.amber, fontFamily: fonts.body, fontWeight: 500 }}>
          שבוע של {board.employees} עובדים · 3 משמרות · 7 ימים
        </div>
        <div style={{ fontSize: 84, lineHeight: 1.1 }}>סידור המשמרות</div>
      </div>
      <CallCard at={callAt} />
      <AbsoluteFill style={{ alignItems: "center", paddingTop: 222 }}>
        <div style={{ scale: `${0.9 * zoom}`, transformOrigin: "top center" }}>
          <Board fillFrom={fillFrom} fillTo={fillTo} alertAt={alertAt} collapseAt={collapseAt} />
        </div>
      </AbsoluteFill>
      <Captions words={voice.words} />
      <Audio src={staticFile("voice/intro.mp3")} />
    </AbsoluteFill>
  );
};
