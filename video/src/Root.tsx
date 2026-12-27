import { linearTiming, TransitionSeries } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import React from "react";
import { AbsoluteFill, Composition, Folder } from "remotion";
import type { Word } from "./components/Captions";
import { type Interval, Music } from "./components/Music";
import vDemoType from "./data/voice/demo_type.json";
import vDemoAgent from "./data/voice/demo_agent.json";
import vDemoResult from "./data/voice/demo_result.json";
import vDemoConfirm from "./data/voice/demo_confirm.json";
import vEdgeType from "./data/voice/edge_type.json";
import vEdgeAgent from "./data/voice/edge_agent.json";
import vEdgeAnswer from "./data/voice/edge_answer.json";
import agentVoice from "./data/voice/agent.json";
import archVoice from "./data/voice/arch.json";
import evalVoice from "./data/voice/eval.json";
import eventsVoice from "./data/voice/events.json";
import vMid1 from "./data/voice/midweek_1.json";
import vMid2 from "./data/voice/midweek_2.json";
import insightsVoice from "./data/voice/insights.json";
import introVoice from "./data/voice/intro.json";
import outroVoice from "./data/voice/outro.json";
import rulesVoice from "./data/voice/rules.json";
import { Agent } from "./scenes/Agent";
import { Architecture } from "./scenes/Architecture";
import { Demo, demoShots } from "./scenes/Demo";
import { EdgeCase, edgeShots } from "./scenes/EdgeCase";
import { Evaluation } from "./scenes/Evaluation";
import { Events } from "./scenes/Events";
import { Midweek, midweekShots, midweekVoice2At } from "./scenes/Midweek";
import { Insights } from "./scenes/Insights";
import { Intro } from "./scenes/Intro";
import { Outro } from "./scenes/Outro";
import { Rules } from "./scenes/Rules";
import { fonts } from "./theme";

const FPS = 30;
const T = 18; // transition length in frames
// Narrated scenes last as long as their narration plus a short tail.
const sceneFrames = (endMs: number, tailMs = 1000) =>
  Math.ceil(((endMs + tailMs) / 1000) * FPS);

// Scene order and length. Every scene after the first gets T extra frames, eaten by the
// transition that overlaps it with the previous scene.
// `voice` lists each narration clip with its start inside the scene (for music ducking).
type Clip = { at: number; words: Word[] };
const demo = demoShots(FPS);
const edge = edgeShots(FPS);
const mid = midweekShots();
const SCENES: {
  id: string;
  component: React.FC;
  frames: number;
  voice: Clip[];
  slide?: boolean;
}[] = [
  {
    id: "Intro",
    component: Intro,
    frames: sceneFrames(introVoice.endMs),
    voice: [{ at: 0, words: introVoice.words }],
  },
  {
    id: "Rules",
    component: Rules,
    frames: sceneFrames(rulesVoice.endMs),
    voice: [{ at: 0, words: rulesVoice.words }],
  },
  {
    id: "Agent",
    component: Agent,
    frames: sceneFrames(agentVoice.endMs),
    voice: [{ at: 0, words: agentVoice.words }],
    slide: true,
  },
  {
    id: "Demo",
    component: Demo,
    frames: demo.total,
    voice: [
      { at: 0, words: vDemoType.words },
      { at: demo.a, words: vDemoAgent.words },
      { at: demo.a + demo.b, words: vDemoResult.words },
      { at: demo.a + demo.b + demo.c, words: vDemoConfirm.words },
    ],
  },
  {
    id: "EdgeCase",
    component: EdgeCase,
    frames: edge.total,
    voice: [
      { at: 0, words: vEdgeType.words },
      { at: edge.a, words: vEdgeAgent.words },
      { at: edge.a + edge.b, words: vEdgeAnswer.words },
    ],
  },
  {
    id: "Architecture",
    component: Architecture,
    frames: sceneFrames(archVoice.endMs),
    voice: [{ at: 0, words: archVoice.words }],
  },
  {
    id: "Evaluation",
    component: Evaluation,
    frames: sceneFrames(evalVoice.endMs),
    voice: [{ at: 0, words: evalVoice.words }],
    slide: true,
  },
  {
    id: "Midweek",
    component: Midweek,
    frames: mid.total,
    voice: [
      { at: 0, words: vMid1.words },
      { at: mid.a + midweekVoice2At, words: vMid2.words },
    ],
  },
  {
    id: "Events",
    component: Events,
    frames: sceneFrames(eventsVoice.endMs, 1300),
    voice: [{ at: 0, words: eventsVoice.words }],
  },
  {
    id: "Insights",
    component: Insights,
    frames: sceneFrames(insightsVoice.endMs),
    voice: [{ at: 0, words: insightsVoice.words }],
    slide: true,
  },
  {
    id: "Outro",
    component: Outro,
    frames: sceneFrames(outroVoice.endMs, 2200),
    voice: [{ at: 0, words: outroVoice.words }],
  },
];
const TOTAL = SCENES.reduce((sum, s) => sum + s.frames, 0);
// Scene i starts T frames before the previous scenes end (the transitions overlap).
const START = SCENES.map((_, i) =>
  i === 0 ? 0 : SCENES.slice(0, i).reduce((sum, s) => sum + s.frames, 0) - T,
);

// Narration as [from, to) frame intervals of the full video; pauses under 0.35 s are merged.
const SPEECH: Interval[] = SCENES.flatMap((s, i) =>
  s.voice.flatMap(({ at, words }) =>
    words.map(
      (w): Interval => [
        START[i] + at + Math.floor((w.startMs / 1000) * FPS),
        START[i] + at + Math.ceil((w.endMs / 1000) * FPS),
      ],
    ),
  ),
).reduce<Interval[]>((acc, cur) => {
  const last = acc[acc.length - 1];
  if (last && cur[0] - last[1] < 0.35 * FPS)
    last[1] = Math.max(last[1], cur[1]);
  else acc.push([...cur]);
  return acc;
}, []);
const MUSIC_RESTART = START[SCENES.findIndex((s) => s.id === "Architecture")];

// The app takes and the CSP comparison predate the frozen version; say so on screen.
const EARLIER: Record<string, string> = {
  Demo: "צולם בדצמבר 2026, גרסה מוקדמת, עם Nemotron 3.5 Super",
  EdgeCase: "צולם בדצמבר 2026, גרסה מוקדמת, עם Nemotron 3.5 Super",
  Midweek: "צולם בדצמבר 2026, גרסה מוקדמת, עם Nemotron 3.5 Super",
  Events: "ניסוי משלים מדצמבר 2026, גרסה מוקדמת, עם Nemotron 3.5 Super",
};
const EarlierVersion: React.FC<{ text: string }> = ({ text }) => (
  <div
    dir="rtl"
    style={{
      position: "absolute",
      bottom: 4,
      left: 24,
      padding: "2px 16px",
      borderRadius: 10,
      background: "rgba(22,24,27,0.88)",
      color: "#F2B544",
      fontFamily: fonts.body,
      fontSize: 22,
    }}
  >
    {text}
  </div>
);

export const Main: React.FC = () => (
  <AbsoluteFill>
    <TransitionSeries>
      {SCENES.map((s, i) => (
        <React.Fragment key={s.id}>
          {i > 0 && (
            <TransitionSeries.Transition
              presentation={
                s.slide ? slide({ direction: "from-left" }) : fade()
              }
              timing={linearTiming({ durationInFrames: T })}
            />
          )}
          <TransitionSeries.Sequence
            name={s.id}
            durationInFrames={s.frames + (i > 0 ? T : 0)}
          >
            <s.component />
            {EARLIER[s.id] && <EarlierVersion text={EARLIER[s.id]} />}
          </TransitionSeries.Sequence>
        </React.Fragment>
      ))}
    </TransitionSeries>
    <Music speech={SPEECH} restartAt={MUSIC_RESTART} />
  </AbsoluteFill>
);

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="Main"
      component={Main}
      durationInFrames={TOTAL}
      fps={FPS}
      width={1920}
      height={1080}
    />
    <Folder name="Scenes">
      {SCENES.map((s) => (
        <Composition
          key={s.id}
          id={s.id}
          component={s.component}
          durationInFrames={s.frames}
          fps={FPS}
          width={1920}
          height={1080}
        />
      ))}
    </Folder>
  </>
);
