import React from "react";
import { Easing, interpolate, random, spring, useCurrentFrame, useVideoConfig } from "remotion";
import board from "../data/board.json";
import { colors, fonts, skillColors } from "../theme";

const DAY_NAMES = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת"];
const SHIFT_NAMES: Record<string, string> = { morning: "בוקר", evening: "ערב", night: "לילה" };
export const FRIDAY = 5;
// The caller in the intro: a forklift driver on Friday morning (male, matching the narration).
export const ABSENT_ID = "E08";

type Props = {
  fillFrom: number; // frame the first chip appears
  fillTo: number; // frame the last chip appears
  alertAt: number; // Friday column turns red
  collapseAt: number; // every chip falls off the board
};

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

// The weekly board from data/schedule_baseline.csv. Chips pop in day by day, then fall when
// one absence forces a rebuild.
export const Board: React.FC<Props> = ({ fillFrom, fillTo, alertAt, collapseAt }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const total = board.cells.flat(2).length;
  let order = 0;

  const alert = spring({ frame: frame - alertAt, fps, config: { damping: 14 } });

  return (
    <div
      dir="rtl"
      style={{
        display: "grid",
        gridTemplateColumns: `110px repeat(7, 1fr)`,
        gap: 8,
        width: 1700,
        fontFamily: fonts.body,
      }}
    >
      <div />
      {DAY_NAMES.map((d, i) => (
        <div
          key={d}
          style={{
            textAlign: "center",
            fontSize: 28,
            fontWeight: 700,
            padding: "8px 0",
            borderRadius: 8,
            color: i === FRIDAY ? colors.paper : colors.paperDim,
            background: i === FRIDAY ? `rgba(180,35,24,${alert * 0.9})` : "transparent",
          }}
        >
          {d}
        </div>
      ))}
      {board.shifts.map((shift, s) => (
        <React.Fragment key={shift}>
          <div
            style={{
              fontSize: 26,
              fontWeight: 500,
              color: colors.paperDim,
              display: "flex",
              alignItems: "center",
            }}
          >
            {SHIFT_NAMES[shift]}
          </div>
          {board.dates.map((date, d) => (
            <div
              key={date}
              style={{
                minHeight: 186,
                padding: 6,
                borderRadius: 10,
                background: "rgba(255,255,255,0.04)",
                border: `2px solid ${d === FRIDAY ? `rgba(180,35,24,${alert})` : colors.panelEdge}`,
                display: "flex",
                flexDirection: "column",
                gap: 5,
              }}
            >
              {board.cells[d][s].map((p, k) => {
                const i = order++;
                const appear = fillFrom + ((fillTo - fillFrom) * i) / total;
                const pop = spring({ frame: frame - appear, fps, config: { damping: 13, mass: 0.6 } });
                const fallStart = collapseAt + random(`fall-${i}`) * 10;
                const fall = Math.max(0, frame - fallStart);
                const sc = skillColors[p.skill];
                const absent = d === FRIDAY && s === 0 && p.id === ABSENT_ID;
                const shake = absent && frame > alertAt ? Math.sin((frame - alertAt) * 1.6) * 5 * Math.max(0, 1 - (frame - alertAt) / 20) : 0;
                return (
                  <div
                    key={p.id + k}
                    style={{
                      fontSize: 21,
                      fontWeight: 500,
                      lineHeight: 1.2,
                      padding: "3px 8px",
                      borderRadius: 6,
                      color: colors.ink,
                      whiteSpace: "nowrap",
                      overflow: "hidden",
                      background: absent && frame >= alertAt ? "#F6C9C4" : sc.bg,
                      borderInlineStart: `5px solid ${absent && frame >= alertAt ? colors.red : sc.edge}`,
                      textDecoration: absent && frame >= alertAt ? "line-through" : "none",
                      opacity: interpolate(fall, [0, 18], [1, 0], clamp) * Math.min(1, pop * 1.4),
                      scale: `${0.6 + 0.4 * pop}`,
                      translate: `${shake + (random(`dx-${i}`) - 0.5) * fall * 6}px ${
                        interpolate(fall, [0, 22], [0, 260], { ...clamp, easing: Easing.in(Easing.quad) })
                      }px`,
                      rotate: `${(random(`r-${i}`) - 0.5) * fall * 2.2}deg`,
                    }}
                  >
                    {p.name}
                  </div>
                );
              })}
            </div>
          ))}
        </React.Fragment>
      ))}
    </div>
  );
};
