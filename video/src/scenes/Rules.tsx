import { Audio } from "@remotion/media";
import React from "react";
import { AbsoluteFill, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Background } from "../components/Background";
import { Captions } from "../components/Captions";
import voice from "../data/voice/rules.json";
import { clamp, makeCue } from "../lib/cues";
import { colors, fonts, skillColors } from "../theme";

const Chip: React.FC<{ skill: string; children: React.ReactNode; style?: React.CSSProperties }> = ({
  skill,
  children,
  style,
}) => (
  <div
    style={{
      fontSize: 28,
      fontWeight: 500,
      padding: "6px 14px",
      borderRadius: 8,
      color: colors.ink,
      background: skillColors[skill].bg,
      borderInlineStart: `6px solid ${skillColors[skill].edge}`,
      whiteSpace: "nowrap",
      ...style,
    }}
  >
    {children}
  </div>
);

const Mark: React.FC<{ ok: boolean; at: number }> = ({ ok, at }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - at, fps, config: { damping: 11 } });
  return (
    <div
      style={{
        width: 46,
        height: 46,
        borderRadius: 23,
        flexShrink: 0,
        background: ok ? "#2F6B3A" : colors.red,
        color: "white",
        fontSize: 30,
        fontWeight: 700,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        scale: `${s}`,
      }}
    >
      {ok ? "✓" : "✕"}
    </div>
  );
};

const Slot: React.FC<{ label: string; filled?: boolean; tone?: string }> = ({ label, filled, tone }) => (
  <div
    style={{
      width: 110,
      padding: "8px 0",
      textAlign: "center",
      fontSize: 26,
      borderRadius: 8,
      border: `2px solid ${filled ? tone ?? colors.amber : colors.panelEdge}`,
      background: filled ? "rgba(242,181,68,0.14)" : "transparent",
      color: filled ? colors.paper : colors.paperDim,
    }}
  >
    {label}
  </div>
);

type CardProps = { n: number; title: string; at: number; activeUntil: number; children: React.ReactNode };

const RuleCard: React.FC<CardProps> = ({ n, title, at, activeUntil, children }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const enter = spring({ frame: frame - at, fps, config: { damping: 16 } });
  const active = frame >= at && frame < activeUntil;
  return (
    <div
      style={{
        width: 800,
        height: 250,
        padding: "30px 40px",
        justifyContent: "center",
        borderRadius: 22,
        background: active ? "#2a2d32" : "#202327",
        border: `2px solid ${active ? colors.amber : colors.panelEdge}`,
        boxShadow: active ? "0 0 60px rgba(242,181,68,0.18)" : "none",
        opacity: enter * (active || frame < at ? 1 : 0.72),
        translate: `0px ${interpolate(enter, [0, 1], [50, 0])}px`,
        display: "flex",
        flexDirection: "column",
        gap: 28,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 22 }}>
        <div
          style={{
            width: 64,
            height: 64,
            borderRadius: 14,
            background: active ? colors.amber : colors.panel,
            color: active ? colors.ink : colors.paperDim,
            fontFamily: fonts.heading,
            fontSize: 40,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          {n}
        </div>
        <div style={{ fontFamily: fonts.heading, fontSize: 52, color: colors.paper }}>{title}</div>
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 18 }}>{children}</div>
    </div>
  );
};

export const Rules: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cue = makeCue(voice.words, fps);

  const c1 = cue("משבצים");
  const c2 = cue("משמרת", 0);
  const c3 = cue("עובד");
  const c4 = cue("ואף");
  const end = 10_000;
  const titleIn = spring({ frame, fps, config: { damping: 200 } });

  return (
    <AbsoluteFill style={{ fontFamily: fonts.body }}>
      <Background />
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 70,
          right: 110,
          opacity: titleIn,
          translate: `0px ${interpolate(titleIn, [0, 1], [20, 0])}px`,
        }}
      >
        <div style={{ fontSize: 30, color: colors.amber, fontWeight: 500 }}>מה הופך סידור לתקין</div>
        <div style={{ fontFamily: fonts.heading, fontSize: 84, lineHeight: 1.1, color: colors.paper }}>
          ארבעה כללים
        </div>
      </div>
      <div
        dir="rtl"
        style={{
          position: "absolute",
          top: 290,
          left: 0,
          right: 0,
          display: "grid",
          gridTemplateColumns: "800px 800px",
          justifyContent: "center",
          gap: 36,
        }}
      >
        <RuleCard n={1} title="רק מי שזמין" at={c1} activeUntil={c2}>
          <Chip skill="picker">איתי דהן</Chip>
          <Mark ok at={c1 + 18} />
          <Chip skill="picker" style={{ opacity: 0.45, textDecoration: "line-through" }}>
            שירה גולן · לא זמינה
          </Chip>
          <Mark ok={false} at={c1 + 26} />
        </RuleCard>
        <RuleCard n={2} title="הכישורים לכל משמרת" at={c2} activeUntil={c3}>
          {(["forklift", "picker", "supervisor"] as const).map((s, i) => (
            <React.Fragment key={s}>
              <Chip skill={s}>{skillColors[s].label}</Chip>
              <Mark ok at={c2 + 14 + i * 6} />
            </React.Fragment>
          ))}
        </RuleCard>
        <RuleCard n={3} title="משמרת אחת ביום" at={c3} activeUntil={c4}>
          <Slot label="בוקר" filled />
          <Slot label="ערב" />
          <Slot label="לילה" />
          <div style={{ fontSize: 28, fontWeight: 700, lineHeight: 1.25, color: colors.amber, marginInlineStart: 6 }}>
            + מכסה שבועית לכל עובד
            <div style={{ fontSize: 24, fontWeight: 400, color: colors.paper }}>4 עד 6 משמרות, לפי העובד</div>
          </div>
        </RuleCard>
        <RuleCard n={4} title="בלי בוקר אחרי לילה" at={c4} activeUntil={end}>
          <Slot label="לילה" filled tone={colors.red} />
          <div
            style={{
              fontSize: 40,
              color: colors.red,
              opacity: interpolate(frame, [c4 + 10, c4 + 18], [0, 1], clamp),
            }}
          >
            ←
          </div>
          <Slot label="בוקר" filled tone={colors.red} />
          <Mark ok={false} at={c4 + 20} />
        </RuleCard>
      </div>
      <Captions words={voice.words} />
      <Audio src={staticFile("voice/rules.mp3")} />
    </AbsoluteFill>
  );
};
