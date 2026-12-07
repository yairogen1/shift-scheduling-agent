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

export const Outro: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const cue = makeCue(voice.words, fps);
  const title = spring({ frame: frame - 2, fps, config: { damping: 200 } });
  const links = [
    { label: "עמוד הפרויקט", url: ev.links.pages, at: cue("בעמוד", 0, -6) },
    { label: "דמו חי", url: ev.links.demo, at: cue("הדמו") },
    { label: "קוד", url: ev.links.repo, at: cue("הקוד") },
  ];
  const fadeOut = interpolate(frame, [durationInFrames - 20, durationInFrames], [1, 0], clamp);

  return (
    <AbsoluteFill style={{ fontFamily: fonts.body, color: colors.paper, opacity: fadeOut }}>
      <Background />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", gap: 46, paddingBottom: 120 }}>
        <div
          dir="rtl"
          style={{
            textAlign: "center",
            opacity: title,
            translate: `0px ${interpolate(title, [0, 1], [24, 0])}px`,
          }}
        >
          <div style={{ fontSize: 32, color: colors.amber, fontWeight: 500 }}>מודלי שפה וסוכנים ממוחשבים · פרויקט מסכם</div>
          <div style={{ fontFamily: fonts.heading, fontSize: 120, lineHeight: 1.1 }}>סוכן שיבוץ משמרות</div>
          {TEAM.length > 0 && <div style={{ fontSize: 34, color: colors.paperDim }}>{TEAM.join(" · ")}</div>}
        </div>
        <div dir="rtl" style={{ display: "flex", gap: 28 }}>
          {links.map((l) => {
            const s = spring({ frame: frame - l.at, fps, config: { damping: 14 } });
            return (
              <div
                key={l.label}
                style={{
                  width: 560,
                  padding: "22px 28px",
                  borderRadius: 18,
                  background: "#202327",
                  border: `1px solid ${colors.panelEdge}`,
                  opacity: s,
                  scale: `${0.85 + 0.15 * s}`,
                }}
              >
                <div style={{ fontSize: 30, fontWeight: 700 }}>{l.label}</div>
                <div style={{ fontFamily: mono, fontSize: 20, color: colors.amber, direction: "ltr", textAlign: "right", whiteSpace: "nowrap" }}>
                  {strip(l.url)}
                </div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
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
        Narration: Microsoft Edge neural TTS (he-IL-AvriNeural) · Music: "Business Technology" by MiroMaxMusic (Pixabay) · Video: Remotion · Built with Claude Code
      </div>
      <Captions words={voice.words} />
      <Audio src={staticFile("voice/outro.mp3")} />
    </AbsoluteFill>
  );
};
