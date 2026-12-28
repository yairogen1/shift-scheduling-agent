import { Audio } from "@remotion/media";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";
import React from "react";
import { AbsoluteFill, Easing, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { Captions } from "../components/Captions";
import ev from "../data/eval.json";
import voice from "../data/voice/eval.json";
import { clamp, makeCue } from "../lib/cues";
import { colors, fonts } from "../theme";

const mono = loadMono("normal", { weights: ["400", "600"], subsets: ["latin"] }).fontFamily;

// Everything on this slide comes from src/data/eval.json (tools/export_eval.py).
const TYPE_NAMES: Record<string, string> = { regular: "רגילות", edge: "מקרי קצה", no_answer: "בלי תשובה" };
const chosen = ev.models.find((m) => m.short === ev.chosen)!;
const leader = ev.models.find((m) => m.short === ev.leader)!; // highest weighted score
const others = ev.models.filter((m) => m.short !== ev.chosen);
const rows = [chosen, ...others];

// Short name for the small cards: "Flash-Lite", "Super".
const brief = (short: string) => short.split(" ").slice(-1)[0];

const AX = { x0: 330, x1: 1430, y: 820 };
const lo = Math.floor(Math.min(...ev.models.map((m) => m.lo)) * 20) / 20; // round down to 0.05
const xOf = (p: number) => AX.x0 + ((p - lo) / (1 - lo)) * (AX.x1 - AX.x0);
const rowY = (i: number) => 620 + i * 110;

export const Evaluation: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cue = makeCue(voice.words, fps);
  const atQuestions = cue("שאלות");
  const atTypes = cue("רגילות");
  const atCode = cue("בקוד");
  const atFirst = cue("הצליח", 0, -10);
  const atSecond = cue("מתוך", 1, -24);
  const atBand = cue("חופפים");
  const atHoldout = cue("סמויות");
  const atScore = cue("מוביל");
  const atSpeed = cue("מהיר");
  const atChoose = cue("בחרנו");
  const atFault = cue("מוקדם");
  const atLong = cue("ארוכה");
  const atDecision = cue("תפעולית");

  const appear = (at: number) => spring({ frame: frame - at, fps, config: { damping: 15 } });
  const bandLo = Math.max(...ev.models.map((m) => m.lo));
  const bandHi = Math.min(...ev.models.map((m) => m.hi));

  return (
    <AbsoluteFill style={{ fontFamily: fonts.body, color: colors.paper }}>
      <Background />
      <div dir="rtl" style={{ position: "absolute", top: 60, right: 110 }}>
        <div style={{ fontSize: 30, color: colors.amber, fontWeight: 500 }}>
          {ev.n_questions} שאלות פיתוח · כל שאלה {ev.runs_per_question === 1 ? "פעם אחת" : `${ev.runs_per_question} פעמים`}
        </div>
        <div style={{ fontFamily: fonts.heading, fontSize: 72, lineHeight: 1.1 }}>השוואה בין מודלים</div>
      </div>

      {/* per question type, c/R per model */}
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 240,
          right: 110,
          display: "flex",
          gap: 24,
          opacity: appear(atTypes),
        }}
      >
        {Object.keys(TYPE_NAMES).map((t, i) => {
          const s = appear(cue(["רגילות", "מקרי", "ושאלות"][i]));
          return (
            <div
              key={t}
              style={{
                width: 330,
                padding: "18px 24px",
                borderRadius: 18,
                background: "#202327",
                border: `1px solid ${colors.panelEdge}`,
                opacity: s,
                translate: `0px ${interpolate(s, [0, 1], [24, 0])}px`,
              }}
            >
              <div style={{ fontSize: 32, fontWeight: 700, marginBottom: 10 }}>{TYPE_NAMES[t]}</div>
              {rows.map((m) => (
                <div key={m.short} style={{ display: "flex", justifyContent: "space-between", fontSize: 24, color: m === chosen ? colors.amber : colors.paperDim }}>
                  <span style={{ fontFamily: mono, direction: "ltr" }}>
                    {m.types[t as keyof typeof m.types].c}/{m.types[t as keyof typeof m.types].R}
                  </span>
                  <span style={{ direction: "ltr" }}>{brief(m.short)}</span>
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 268,
          left: 110,
          width: 420,
          padding: "16px 22px",
          borderRadius: 16,
          border: `2px dashed ${colors.amber}`,
          fontSize: 28,
          opacity: appear(atCode),
        }}
      >
        <div style={{ fontWeight: 700, color: colors.amber }}>כלל הצלחה בקוד</div>
        <div style={{ color: colors.paperDim, fontSize: 24 }}>כל תשובה נבדקת אוטומטית, לא בעין</div>
      </div>

      {/* p-hat with Wilson 95% interval, as on the landing page */}
      <svg width={1920} height={1080} style={{ position: "absolute", opacity: appear(atQuestions) }}>
        <line x1={AX.x0} x2={AX.x1} y1={AX.y} y2={AX.y} stroke={colors.panelEdge} strokeWidth={2} />
        {Array.from({ length: Math.round((1 - lo) / 0.05) + 1 }, (_, i) => lo + i * 0.05).map((p) => (
          <g key={p}>
            <line x1={xOf(p)} x2={xOf(p)} y1={540} y2={AX.y} stroke="rgba(255,255,255,0.06)" />
            <text x={xOf(p)} y={AX.y + 34} fill={colors.paperDim} fontSize={22} textAnchor="middle" fontFamily={mono}>
              {p.toFixed(2)}
            </text>
          </g>
        ))}
        <rect
          x={xOf(bandLo)}
          y={560}
          width={Math.max(0, xOf(bandHi) - xOf(bandLo))}
          height={250}
          fill="rgba(242,181,68,0.12)"
          stroke={colors.amber}
          strokeDasharray="6 6"
          opacity={ev.overlap ? interpolate(frame, [atBand, atBand + 10], [0, 1], clamp) : 0}
        />
      </svg>
      <div
        style={{
          position: "absolute",
          left: AX.x0,
          top: AX.y + 50,
          fontFamily: mono,
          fontSize: 22,
          color: colors.paperDim,
          opacity: appear(atQuestions),
        }}
      >
        p̂ = c / R · run 1 · Wilson 95%
      </div>
      {ev.overlap && (
        <div
          dir="rtl"
          style={{
            position: "absolute",
            left: xOf(bandLo),
            width: xOf(bandHi) - xOf(bandLo),
            top: 520,
            textAlign: "center",
            fontSize: 26,
            fontWeight: 700,
            color: colors.amber,
            opacity: interpolate(frame, [atBand, atBand + 10], [0, 1], clamp),
          }}
        >
          הרווחים חופפים
        </div>
      )}

      {rows.map((m, i) => {
        const at = i === 0 ? atFirst : atSecond;
        const grow = interpolate(frame, [at + 6, at + 26], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
        const dot = spring({ frame: frame - at, fps, config: { damping: 11 } });
        const isChosen = m === chosen;
        const tone = isChosen ? colors.amber : "#8fb7e0";
        const p = m.c / m.n;
        const y = rowY(i);
        return (
          <React.Fragment key={m.short}>
            <div
              style={{
                position: "absolute",
                left: xOf(p) - (xOf(p) - xOf(m.lo)) * grow,
                width: (xOf(m.hi) - xOf(m.lo)) * grow,
                top: y - 3,
                height: 6,
                background: tone,
                opacity: 0.7,
                borderRadius: 3,
              }}
            />
            {[m.lo, m.hi].map((b) => (
              <div
                key={b}
                style={{ position: "absolute", left: xOf(b) - 2, top: y - 18, width: 4, height: 36, background: tone, opacity: grow }}
              />
            ))}
            <div
              style={{
                position: "absolute",
                left: xOf(p) - 16,
                top: y - 16,
                width: 32,
                height: 32,
                borderRadius: 16,
                background: tone,
                border: `4px solid ${colors.ink}`,
                scale: `${dot}`,
              }}
            />
            <div
              style={{
                position: "absolute",
                left: AX.x1 + 50,
                top: y - 34,
                width: 420,
                direction: "ltr",
                opacity: dot,
              }}
            >
              <div style={{ fontSize: 30, fontWeight: 700, color: tone }}>
                {m.short}{" "}
                {isChosen && (
                  <span
                    style={{
                      fontSize: 22,
                      padding: "2px 10px",
                      borderRadius: 999,
                      background: colors.amber,
                      color: colors.ink,
                      opacity: interpolate(frame, [atChoose, atChoose + 8], [0, 1], clamp),
                    }}
                  >
                    נבחר
                  </span>
                )}
              </div>
              <div style={{ fontFamily: mono, fontSize: 22, color: colors.paperDim }}>
                {m.c}/{m.n} · [{m.lo.toFixed(2)}, {m.hi.toFixed(2)}]
              </div>
            </div>
          </React.Fragment>
        );
      })}

      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: 110,
          top: 430,
          padding: "14px 22px",
          borderRadius: 16,
          background: "#202327",
          border: `1px solid ${colors.panelEdge}`,
          fontSize: 26,
          display: "flex",
          gap: 24,
          opacity: appear(atSpeed),
        }}
      >
        <span>חציון זמן לשאלה</span>
        {rows.map((m) => (
          <span
            key={m.short}
            style={{ display: "inline-block", direction: "ltr", fontFamily: mono, color: m === chosen ? colors.amber : colors.paperDim }}
          >
            {brief(m.short)}: {m.median_s.toFixed(1)}s
          </span>
        ))}
      </div>

      <div
        dir="rtl"
        style={{
          position: "absolute",
          right: 110,
          top: 430,
          padding: "14px 22px",
          borderRadius: 16,
          background: "#202327",
          border: `1px solid ${colors.panelEdge}`,
          fontSize: 26,
          display: "flex",
          gap: 24,
          opacity: appear(atHoldout),
        }}
      >
        <span>{ev.holdout.n} שאלות סמויות</span>
        {rows.map((m) => (
          <span
            key={m.short}
            style={{ display: "inline-block", direction: "ltr", fontFamily: mono, color: m === chosen ? colors.amber : colors.paperDim }}
          >
            {brief(m.short)}: {m.holdout}/{ev.holdout.n}
          </span>
        ))}
      </div>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          right: 110,
          top: 510,
          padding: "10px 22px",
          borderRadius: 16,
          background: "#3a2020",
          border: "1px solid #ff8a80",
          fontSize: 26,
          opacity: appear(atFault),
        }}
      >
        <span style={{ display: "inline-block", direction: "ltr" }}>{brief(leader.short)}</span>: "לא יגיע היום" נרשם יום מוקדם מדי
      </div>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          right: 110,
          top: 772,
          padding: "8px 20px",
          borderRadius: 16,
          background: "#202327",
          border: `1px solid ${colors.amber}`,
          fontSize: 24,
          lineHeight: 1.3,
          opacity: appear(atLong),
        }}
      >
        <span style={{ display: "inline-block", direction: "ltr", color: colors.amber }}>{brief(chosen.short)}</span>: שיחה ארוכה ומורכבת
        <br />
        <span style={{ color: colors.paperDim }}>תצפית מהתנסות, לא מדידה</span>
      </div>
      {/* the ranking and the choice are two different things, and they differ here */}
      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: 110,
          top: 510,
          padding: "10px 22px",
          borderRadius: 16,
          background: "#202327",
          border: `1px solid ${colors.panelEdge}`,
          fontSize: 26,
          display: "flex",
          gap: 24,
          opacity: appear(atScore),
        }}
      >
        <span>ציון משוקלל</span>
        {[leader, ...ev.models.filter((m) => m !== leader)].map((m) => (
          <span
            key={m.short}
            style={{ display: "inline-block", direction: "ltr", fontFamily: mono, color: m === chosen ? colors.amber : colors.paper, fontWeight: m === leader ? 600 : 400 }}
          >
            {brief(m.short)}: {m.S.toFixed(2)}
          </span>
        ))}
      </div>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          left: 110,
          top: 110,
          padding: "12px 26px",
          borderRadius: 999,
          background: colors.amber,
          color: colors.ink,
          fontSize: 30,
          fontWeight: 700,
          opacity: appear(atDecision),
        }}
      >
        החלטה תפעולית, לא הוכחה סטטיסטית
      </div>

      <Captions words={voice.words} />
      <Audio src={staticFile("voice/eval.mp3")} />
    </AbsoluteFill>
  );
};
