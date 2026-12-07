import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type thursday from "../data/shots/thursday.json";
import { clamp } from "../lib/cues";
import { colors, fonts } from "../theme";

export type Shots = typeof thursday;
const mono = loadMono("normal", { weights: ["600"], subsets: ["latin"] }).fontFamily;

const TOOL_OF: [string, string][] = [
  ["קריאת", "get_week"],
  ["עדכון", "update_availability"],
  ["בניית", "solve_schedule"],
  ["בדיקת", "validate_schedule"],
];
const toolOf = (label: string) => TOOL_OF.find(([p]) => label.startsWith(p))?.[1] ?? "?";

export const LiveBadge: React.FC<{ text?: string }> = ({ text = "הקלטה אמיתית של האפליקציה" }) => (
  <div
    dir="rtl"
    style={{
      position: "absolute",
      top: 40,
      left: 48,
      padding: "10px 20px",
      borderRadius: 999,
      background: "rgba(22,24,27,0.88)",
      color: colors.paper,
      fontFamily: fonts.body,
      fontSize: 26,
      display: "flex",
      alignItems: "center",
      gap: 12,
    }}
  >
    <div style={{ width: 14, height: 14, borderRadius: 7, background: "#e5484d" }} />
    {text}
  </div>
);

// The agent's tool calls as they happened, timed from the recording.
export const ToolTrace: React.FC<{ s: Shots; rate?: number }> = ({ s, rate = 1 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const elapsed = Math.min((frame / fps) * rate, s.answer - s.submit);
  const panelIn = spring({ frame, fps, config: { damping: 200 } });
  return (
    <div
      dir="rtl"
      style={{
        position: "absolute",
        left: 60,
        top: 150,
        width: 700,
        padding: "28px 32px",
        borderRadius: 22,
        background: "rgba(22,24,27,0.93)",
        border: `1px solid ${colors.panelEdge}`,
        boxShadow: "0 30px 80px rgba(0,0,0,0.45)",
        fontFamily: fonts.body,
        color: colors.paper,
        opacity: panelIn,
        translate: `${interpolate(panelIn, [0, 1], [-40, 0])}px 0px`,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
        <div style={{ fontFamily: fonts.heading, fontSize: 40 }}>הסוכן עובד</div>
        <div style={{ fontFamily: mono, fontSize: 30, color: colors.amber, direction: "ltr" }}>
          {elapsed.toFixed(1)}s
        </div>
      </div>
      <div style={{ display: "flex", flexDirection: "column", gap: 16, marginTop: 22 }}>
        {s.steps.map((st, i) => {
          const at = Math.round(((st.t - s.submit) * fps) / rate);
          const sp = spring({ frame: frame - at, fps, config: { damping: 14 } });
          const fresh = frame >= at && frame < at + 25;
          if (frame < at) return null; // rows take space only once the step happened
          return (
            <div
              key={i}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 18,
                padding: "14px 18px",
                borderRadius: 14,
                background: fresh ? "rgba(242,181,68,0.14)" : "rgba(255,255,255,0.04)",
                border: `1px solid ${fresh ? colors.amber : colors.panelEdge}`,
                opacity: sp,
                translate: `0px ${interpolate(sp, [0, 1], [18, 0])}px`,
              }}
            >
              <div
                style={{
                  width: 40,
                  height: 40,
                  borderRadius: 20,
                  flexShrink: 0,
                  background: st.ok ? "#2F6B3A" : colors.red,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontSize: 24,
                  fontWeight: 700,
                }}
              >
                {st.ok ? "✓" : "✕"}
              </div>
              <div style={{ flex: 1 }}>
                <div style={{ fontFamily: mono, fontSize: 26, color: colors.amber, direction: "ltr", textAlign: "right" }}>
                  {toolOf(st.label)}
                </div>
                <div style={{ fontSize: 25, color: colors.paperDim }}>{st.label}</div>
              </div>
              <div style={{ fontFamily: mono, fontSize: 22, color: colors.paperDim, direction: "ltr" }}>
                +{(st.t - s.submit).toFixed(1)}s
              </div>
            </div>
          );
        })}
      </div>
      {s.summary && (
        <div
          style={{
            marginTop: 20,
            fontSize: 26,
            color: colors.paperDim,
            opacity: interpolate(frame, [Math.round(((s.answer - s.submit) * fps) / rate), Math.round(((s.answer - s.submit) * fps) / rate) + 10], [0, 1], clamp),
          }}
        >
          {s.summary.steps} צעדים · {s.summary.requests} בקשות למודל · {s.summary.seconds} שניות
        </div>
      )}
    </div>
  );
};

