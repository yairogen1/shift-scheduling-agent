import { Audio } from "@remotion/media";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import React from "react";
import { AbsoluteFill, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { Captions } from "../components/Captions";
import ev from "../data/eval.json";
import voice from "../data/voice/outro.json";
import { clamp, makeCue } from "../lib/cues";
import { colors, fonts } from "../theme";

const mono = loadMono("normal", { weights: ["400", "600"], subsets: ["latin"] }).fontFamily;

// Team names for the closing card (same as the landing page and the report).
const TEAM: string[] = ["מעוז גולדברג", "הראל צפריר", "יאיר עוגן"];

const strip = (url: string) => url.replace(/^https:\/\//, "").replace(/\/$/, "");

// The last sentence of the video, one line per word group, each on its verb.
const CLOSING = [
  { who: "הסוכן", does: "מציע.", cue: "הסוכן" },
  { who: "הכלים", does: "בודקים.", cue: "הכלים" },
  { who: "המנהל", does: "מחליט.", cue: "והמנהל" },
];

export const Outro: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const cue = makeCue(voice.words, fps);
  const title = spring({ frame: frame - 2, fps, config: { damping: 200 } });
  const links = [
    { label: "עמוד הפרויקט", url: ev.links.pages },
    { label: "דמו חי", url: ev.links.demo },
    { label: "קוד", url: ev.links.repo },
  ];
  const linksIn = spring({ frame: frame - 24, fps, config: { damping: 200 } });
  const fadeOut = interpolate(frame, [durationInFrames - 14, durationInFrames], [1, 0], clamp);

  return (
    <AbsoluteFill style={{ fontFamily: fonts.body, color: colors.paper, opacity: fadeOut }}>
      <Background />
      <div dir="rtl" style={{ position: "absolute", top: 70, left: 0, right: 0, textAlign: "center", opacity: title }}>
        <div style={{ fontSize: 28, color: colors.amber, fontWeight: 500 }}>מודלי שפה וסוכנים ממוחשבים · פרויקט מסכם</div>
        <div style={{ fontFamily: fonts.heading, fontSize: 76, lineHeight: 1.15 }}>סוכן שיבוץ משמרות</div>
        <div style={{ fontSize: 32, color: colors.paperDim }}>{TEAM.join(" · ")}</div>
      </div>
      <div dir="rtl" style={{ position: "absolute", top: 330, left: 0, right: 0, display: "flex", flexDirection: "column", alignItems: "center" }}>
        {CLOSING.map((c, i) => {
          const s = spring({ frame: frame - cue(c.cue), fps, config: { damping: 18 } });
          const last = i === CLOSING.length - 1;
          return (
            <div
              key={c.who}
              style={{
                fontFamily: fonts.heading,
                fontSize: 100,
                lineHeight: 1.2,
                color: last ? colors.amber : colors.paper,
                opacity: s,
                translate: `0px ${interpolate(s, [0, 1], [28, 0])}px`,
              }}
            >
              {c.who} {c.does}
            </div>
          );
        })}
      </div>
      <div dir="rtl" style={{ position: "absolute", top: 736, left: 0, right: 0, display: "flex", justifyContent: "center", gap: 28, opacity: linksIn }}>
        {links.map((l) => (
          <div
            key={l.label}
            style={{ width: 560, padding: "16px 26px", borderRadius: 18, background: "#202327", border: `1px solid ${colors.panelEdge}` }}
          >
            <div style={{ fontSize: 28, fontWeight: 700 }}>{l.label}</div>
            <div style={{ fontFamily: mono, fontSize: 20, color: colors.amber, direction: "ltr", textAlign: "right", whiteSpace: "nowrap" }}>
              {strip(l.url)}
            </div>
          </div>
        ))}
      </div>
      <div
        style={{
          position: "absolute",
          bottom: 150,
          left: 0,
          right: 0,
          textAlign: "center",
          fontSize: 20,
          color: "#7b7f86",
          direction: "ltr",
          opacity: interpolate(frame, [30, 50], [0, 1], clamp),
        }}
      >
        Narration: Gemini TTS (Google AI Studio) · Music: "Corporate Ambient" by AtlasAudio (Pixabay) · Video: Remotion · Built with Claude Code
      </div>
      <Captions words={voice.words} />
      <Audio src={staticFile("voice/outro.mp3")} />
    </AbsoluteFill>
  );
};
