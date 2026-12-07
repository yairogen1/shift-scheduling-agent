import React from "react";
import { interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { colors, fonts, msToFrame } from "../theme";

export type Word = { text: string; startMs: number; endMs: number };

// Split narration into caption lines: a new line after a pause, or after 7 words.
const toLines = (words: Word[]): Word[][] => {
  const lines: Word[][] = [];
  let line: Word[] = [];
  words.forEach((w, i) => {
    line.push(w);
    const next = words[i + 1];
    if (!next || next.startMs - w.endMs > 180 || line.length >= 7) {
      lines.push(line);
      line = [];
    }
  });
  return lines;
};

// Burned-in Hebrew karaoke captions: the spoken word lights up, past words stay white.
export const Captions: React.FC<{ words: Word[] }> = ({ words }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lines = toLines(words);
  const current = lines.find(
    (l, i) =>
      frame >= msToFrame(l[0].startMs, fps) - 4 &&
      frame < msToFrame((lines[i + 1]?.[0].startMs ?? l[l.length - 1].endMs + 900), fps) - 4,
  );
  if (!current) return null;
  const lineStart = msToFrame(current[0].startMs, fps) - 4;

  return (
    <div
      style={{
        position: "absolute",
        bottom: 44,
        left: 0,
        right: 0,
        display: "flex",
        justifyContent: "center",
      }}
    >
      <div
        dir="rtl"
        lang="he"
        style={{
          fontFamily: fonts.body,
          fontWeight: 500,
          fontSize: 46,
          lineHeight: 1.25,
          padding: "14px 34px",
          borderRadius: 14,
          background: "rgba(22,24,27,0.82)",
          border: `1px solid ${colors.panelEdge}`,
          opacity: interpolate(frame, [lineStart, lineStart + 5], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
          translate: `0px ${interpolate(frame, [lineStart, lineStart + 6], [14, 0], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          })}px`,
        }}
      >
        {current.map((w, i) => {
          const s = msToFrame(w.startMs, fps);
          const spoken = frame >= s;
          const active = spoken && frame < msToFrame(w.endMs, fps) + 3;
          return (
            <span
              key={i}
              style={{
                display: "inline-block",
                marginInlineEnd: 14,
                color: active ? colors.amber : spoken ? colors.paper : "rgba(243,241,236,0.38)",
                scale: active ? "1.06" : "1",
              }}
            >
              {w.text}
            </span>
          );
        })}
      </div>
    </div>
  );
};
