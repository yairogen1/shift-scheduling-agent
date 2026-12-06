import { linearTiming, TransitionSeries } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import React from "react";
import { Composition, Folder } from "remotion";
import agentVoice from "./data/voice/agent.json";
import archVoice from "./data/voice/arch.json";
import evalVoice from "./data/voice/eval.json";
import insightsVoice from "./data/voice/insights.json";
import introVoice from "./data/voice/intro.json";
import outroVoice from "./data/voice/outro.json";
import rulesVoice from "./data/voice/rules.json";
import { Agent } from "./scenes/Agent";
import { Architecture } from "./scenes/Architecture";
import { Demo, demoShots } from "./scenes/Demo";
import { EdgeCase, edgeShots } from "./scenes/EdgeCase";
import { Evaluation } from "./scenes/Evaluation";
import { Insights } from "./scenes/Insights";
import { Intro } from "./scenes/Intro";
import { Outro } from "./scenes/Outro";
import { Rules } from "./scenes/Rules";

const FPS = 30;
const T = 18; // transition length in frames
// Narrated scenes last as long as their narration plus a short tail.
const sceneFrames = (endMs: number, tailMs = 1400) => Math.ceil(((endMs + tailMs) / 1000) * FPS);

// Scene order and length. Every scene after the first gets T extra frames, eaten by the
// transition that overlaps it with the previous scene.
const SCENES: { id: string; component: React.FC; frames: number; slide?: boolean }[] = [
  { id: "Intro", component: Intro, frames: sceneFrames(introVoice.endMs) },
  { id: "Rules", component: Rules, frames: sceneFrames(rulesVoice.endMs) },
  { id: "Agent", component: Agent, frames: sceneFrames(agentVoice.endMs), slide: true },
  { id: "Demo", component: Demo, frames: demoShots(FPS).total },
  { id: "EdgeCase", component: EdgeCase, frames: edgeShots(FPS).total },
  { id: "Architecture", component: Architecture, frames: sceneFrames(archVoice.endMs) },
  { id: "Evaluation", component: Evaluation, frames: sceneFrames(evalVoice.endMs), slide: true },
  { id: "Insights", component: Insights, frames: sceneFrames(insightsVoice.endMs), slide: true },
  { id: "Outro", component: Outro, frames: sceneFrames(outroVoice.endMs, 2200) },
];
const TOTAL = SCENES.reduce((sum, s) => sum + s.frames, 0);

export const Main: React.FC = () => (
  <TransitionSeries>
    {SCENES.map((s, i) => (
      <React.Fragment key={s.id}>
        {i > 0 && (
          <TransitionSeries.Transition
            presentation={s.slide ? slide({ direction: "from-left" }) : fade()}
            timing={linearTiming({ durationInFrames: T })}
          />
        )}
        <TransitionSeries.Sequence name={s.id} durationInFrames={s.frames + (i > 0 ? T : 0)}>
          <s.component />
        </TransitionSeries.Sequence>
      </React.Fragment>
    ))}
  </TransitionSeries>
);

export const RemotionRoot: React.FC = () => (
  <>
    <Composition id="Main" component={Main} durationInFrames={TOTAL} fps={FPS} width={1920} height={1080} />
    <Folder name="Scenes">
      {SCENES.map((s) => (
        <Composition key={s.id} id={s.id} component={s.component} durationInFrames={s.frames} fps={FPS} width={1920} height={1080} />
      ))}
    </Folder>
  </>
);
