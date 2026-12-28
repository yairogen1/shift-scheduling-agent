import { Audio } from "@remotion/media";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import React from "react";
import { AbsoluteFill, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { Captions } from "../components/Captions";
import ev from "../data/eval.json";
import voice from "../data/voice/events.json";
import { clamp, makeCue } from "../lib/cues";
import { colors, fonts } from "../theme";

const mono = loadMono("normal", { weights: ["400", "600"], subsets: ["latin"] }).fontFamily;

// Phase 2: every number comes from src/data/eval.json -> events (tools/export_eval.py, which
// reads eval/results/csp_comparison.md and monte_carlo.md like the landing page does).
const E = ev.events;
type Key = keyof typeof E.methods;
const ROWS: { key: Key; name: string }[] = [
  { key: "csp", name: "CSP קלאסי (backtracking)" },
  { key: "cpsat", name: "CP-SAT לבד" },
  { key: "llm_only", name: "מודל שפה בלבד" },
  { key: "agent", name: "הסוכן (מודל + כלים)" },
];
const GREEN = "#7FD1A0";
const fmtTime = (s: number) =>
  s >= 60 ? `כ-${Math.round(s / 60)} דק'` : s < 1 ? `${Number(s.toPrecision(1))} ש'` : `${Math.round(s)} ש'`;
const COLS = [520, 170, 260, 200, 170]; // method, correct, changes, time, explains (RTL order)
const TABLE = { right: 110, top: 300, rowH: 84 };
const failure = E.mc_agent.failures[0];

export const Events: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cue = makeCue(voice.words, fps);
  const appear = (at: number) => spring({ frame: frame - at, fps, config: { damping: 15 } });

  const atEvent = cue("השווינו");
  const atCompare = cue("השווינו");
  const focus: Record<Key, number> = {
    csp: cue("CSP"),
    cpsat: cue("CP-SAT"),
    llm_only: cue("שפה"),
    agent: cue("הסוכן"),
  };
  const atChanges = cue("החליף");
  const atMin = cue("כשמספיקים");
  const atWhy = cue("למה"); // "why an agent at all?": the solver alone and the agent, side by side
  const VALUES = [
    { text: "הבנת שפה חופשית", at: cue("להבין") },
    { text: "בחירת פעולות וכלים", at: cue("לבחור") },
    { text: "הסבר התוצאה למנהל", at: cue("ולהסביר") },
  ];
  const atSim = cue("ובסימולציה");
  const atFail = cue("באירוע");
  // which rows the narration is on: the latest focus cue that has passed
  const latest = ROWS.filter((r) => frame >= focus[r.key]).sort((a, b) => focus[a.key] - focus[b.key]).pop()?.key;
  const why = frame >= atWhy && frame < focus.agent;
  const active: Key[] = why ? ["cpsat", "agent"] : latest ? [latest] : [];

  const cell = (w: number, extra: React.CSSProperties = {}): React.CSSProperties => ({
    width: w,
    textAlign: "center",
    fontFamily: mono,
    fontSize: 30,
    direction: "ltr",
    ...extra,
  });

  return (
    <AbsoluteFill style={{ fontFamily: fonts.body, color: colors.paper }}>
      <Background />
      <div dir="rtl" style={{ position: "absolute", top: 60, right: 110 }}>
        <div style={{ fontSize: 30, color: colors.amber, fontWeight: 500 }}>
          {E.methods.agent.n} תרחישים · אותו בודק לכל השיטות
        </div>
        <div style={{ fontFamily: fonts.heading, fontSize: 72, lineHeight: 1.1 }}>אירוע באמצע השבוע</div>
      </div>

      {/* the event */}
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 78,
          left: 110,
          padding: "18px 26px",
          borderRadius: 18,
          background: "#2a1f1d",
          border: `2px solid ${colors.red}`,
          fontSize: 32,
          fontWeight: 700,
          opacity: appear(atEvent),
          translate: `0px ${interpolate(appear(atEvent), [0, 1], [-20, 0])}px`,
        }}
      >
        <span style={{ color: "#ff8a7a" }}>● </span>משמרת בוקר בלי מלגזן
        <div style={{ fontSize: 22, fontWeight: 400, color: colors.paperDim }}>הימים שעברו קפואים</div>
      </div>

      {/* comparison table */}
      <div dir="rtl" style={{ position: "absolute", top: TABLE.top, right: TABLE.right, opacity: appear(atCompare) }}>
        <div style={{ display: "flex", fontSize: 24, color: colors.paperDim, paddingBottom: 10, borderBottom: `1px solid ${colors.panelEdge}` }}>
          <div style={{ width: COLS[0], paddingRight: 24 }}>שיטה</div>
          <div style={{ width: COLS[1], textAlign: "center" }}>נכון</div>
          <div style={{ width: COLS[2], textAlign: "center" }}>שינויים לתיקון</div>
          <div style={{ width: COLS[3], textAlign: "center" }}>זמן (חציון)</div>
          <div style={{ width: COLS[4], textAlign: "center" }}>מזהה מה חסר</div>
        </div>
        {ROWS.map((r, i) => {
          const m = E.methods[r.key];
          const s = appear(atCompare + 4 + i * 4);
          const on = active.includes(r.key);
          const isAgent = r.key === "agent";
          const allRight = m.c === m.n;
          const ch = E.absent_changes[r.key];
          const minCh = E.absent_changes.cpsat;
          const pulse = r.key === "csp" ? interpolate(frame, [atChanges, atChanges + 8, atChanges + 22], [1, 1.35, 1.12], clamp) : 1;
          return (
            <div
              key={r.key}
              style={{
                display: "flex",
                alignItems: "center",
                height: TABLE.rowH,
                marginTop: 8,
                borderRadius: 14,
                background: on ? (isAgent ? "rgba(242,181,68,0.16)" : "rgba(255,255,255,0.07)") : "transparent",
                border: `2px solid ${on ? (isAgent ? colors.amber : colors.panelEdge) : "transparent"}`,
                opacity: s * (active.length && !on ? 0.55 : 1),
                translate: `${interpolate(s, [0, 1], [-30, 0])}px 0px`,
              }}
            >
              <div style={{ width: COLS[0], paddingRight: 22, fontSize: 32, fontWeight: isAgent ? 700 : 500, color: isAgent ? colors.amber : colors.paper }}>
                {r.name}
              </div>
              <div style={cell(COLS[1], { color: allRight ? GREEN : "#ff8a7a", fontWeight: 600 })}>
                {m.c}/{m.n}
              </div>
              <div style={cell(COLS[2])}>
                <span
                  style={{
                    display: "inline-block",
                    scale: `${pulse}`,
                    color: ch > minCh * 3 ? "#ff8a7a" : ch === minCh ? GREEN : colors.paper,
                    fontWeight: ch > minCh * 3 || ch === minCh ? 700 : 400,
                  }}
                >
                  {ch}
                </span>
              </div>
              <div style={cell(COLS[3], { color: m.median_s >= 60 ? "#ff8a7a" : colors.paper, direction: "rtl", fontFamily: fonts.body })}>
                {fmtTime(m.median_s)}
              </div>
              <div
                style={cell(COLS[4], {
                  fontFamily: fonts.body,
                  color: m.explains === "1/1" ? GREEN : colors.paperDim,
                })}
              >
                {m.explains === "1/1" ? "✓" : "✗"}
              </div>
            </div>
          );
        })}
        <div
          style={{
            marginTop: 14,
            paddingRight: 24,
            fontSize: 22,
            color: colors.paperDim,
            opacity: interpolate(frame, [atMin, atMin + 10], [0, 1], clamp),
          }}
        >
          שינויים לתיקון: היעדרות אחת, הבוקר. המינימום האפשרי: {E.absent_changes.cpsat}
        </div>
      </div>

      {/* what the agent adds to the solver; makes room for the simulation */}
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 800,
          right: 110,
          left: 110,
          display: "flex",
          alignItems: "center",
          gap: 28,
          opacity: interpolate(frame, [atSim - 12, atSim - 2], [1, 0], clamp),
        }}
      >
        <span style={{ fontSize: 32, fontWeight: 700, color: colors.amber, opacity: appear(atWhy) }}>מה הסוכן מוסיף:</span>
        {VALUES.map((v) => (
          <span
            key={v.text}
            style={{
              padding: "16px 30px",
              borderRadius: 16,
              background: "#202327",
              border: `2px solid ${colors.amber}`,
              fontSize: 32,
              fontWeight: 500,
              opacity: appear(v.at),
              scale: `${0.85 + 0.15 * appear(v.at)}`,
            }}
          >
            {v.text}
          </span>
        ))}
      </div>

      {/* Monte Carlo: one square per event the agent met */}
      <div dir="rtl" style={{ position: "absolute", top: 790, right: 110, left: 110, opacity: appear(atSim) }}>
        <div style={{ display: "flex", alignItems: "baseline", gap: 20, marginBottom: 14 }}>
          <span style={{ fontSize: 30, fontWeight: 700 }}>סימולציית מונטה קרלו</span>
          <span style={{ fontSize: 24, color: colors.paperDim }}>
            הסוכן · {E.mc_agent.weeks.split("/")[1]} שבועות עם אירועים אקראיים
          </span>
          <span style={{ fontFamily: mono, fontSize: 30, color: colors.amber, direction: "ltr", marginRight: "auto" }}>
            {E.mc_agent.handled}/{E.mc_agent.events}
          </span>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          {Array.from({ length: E.mc_agent.events }, (_, i) => {
            const bad = i === E.mc_agent.events - 1 && E.mc_agent.failed > 0;
            const s = appear(atSim + 6 + i * 1.5);
            return (
              <div
                key={i}
                style={{
                  width: 52,
                  height: 52,
                  borderRadius: 10,
                  background: bad ? colors.red : "rgba(127,209,160,0.85)",
                  scale: `${s}`,
                  outline: bad ? `3px solid #ff8a7a` : "none",
                  outlineOffset: 3,
                }}
              />
            );
          })}
          {failure && (
            <div
              style={{
                marginRight: 18,
                fontSize: 24,
                lineHeight: 1.25,
                color: "#ffb4a8",
                opacity: interpolate(frame, [atFail, atFail + 10], [0, 1], clamp),
              }}
            >
              מחלה עד סוף השבוע
              <br />
              <span style={{ fontFamily: mono, direction: "ltr", display: "inline-block" }}>
                {failure.changes}/{failure.needed}
              </span>{" "}
              שיבוצים תוקנו
            </div>
          )}
        </div>
      </div>

      <Captions words={voice.words} />
      <Audio src={staticFile("voice/events.mp3")} />
    </AbsoluteFill>
  );
};
