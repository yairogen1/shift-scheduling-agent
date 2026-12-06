import { linearTiming, TransitionSeries } from "@remotion/transitions";
import { slide } from "@remotion/transitions/slide";
import { fade } from "@remotion/transitions/fade";
import { Composition, Folder } from "remotion";
import { Agent } from "./scenes/Agent";
import { Demo, demoShots } from "./scenes/Demo";
import { Intro } from "./scenes/Intro";
import { Rules } from "./scenes/Rules";
import introVoice from "./data/voice/intro.json";
import rulesVoice from "./data/voice/rules.json";
import agentVoice from "./data/voice/agent.json";

const FPS = 30;
const T = 18; // transition length in frames
// Each scene lasts as long as its narration plus a short tail (and room for the transition).
const sceneFrames = (endMs: number, tailMs = 1400) => Math.ceil(((endMs + tailMs) / 1000) * FPS);

const SCENES = {
  intro: sceneFrames(introVoice.endMs),
  rules: sceneFrames(rulesVoice.endMs) + T,
  agent: sceneFrames(agentVoice.endMs) + T,
  demo: demoShots(FPS).total + T,
};
const TOTAL = SCENES.intro + SCENES.rules + SCENES.agent + SCENES.demo - 3 * T;

export const Main: React.FC = () => (
  <TransitionSeries>
    <TransitionSeries.Sequence name="Intro" durationInFrames={SCENES.intro}>
      <Intro />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Rules" durationInFrames={SCENES.rules}>
      <Rules />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition
      presentation={slide({ direction: "from-left" })}
      timing={linearTiming({ durationInFrames: T })}
    />
    <TransitionSeries.Sequence name="Agent" durationInFrames={SCENES.agent}>
      <Agent />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Demo" durationInFrames={SCENES.demo}>
      <Demo />
    </TransitionSeries.Sequence>
  </TransitionSeries>
);

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition id="Main" component={Main} durationInFrames={TOTAL} fps={FPS} width={1920} height={1080} />
      <Folder name="Scenes">
        <Composition id="Intro" component={Intro} durationInFrames={SCENES.intro} fps={FPS} width={1920} height={1080} />
        <Composition id="Rules" component={Rules} durationInFrames={SCENES.rules} fps={FPS} width={1920} height={1080} />
        <Composition id="Agent" component={Agent} durationInFrames={SCENES.agent} fps={FPS} width={1920} height={1080} />
        <Composition id="Demo" component={Demo} durationInFrames={SCENES.demo - T} fps={FPS} width={1920} height={1080} />
      </Folder>
    </>
  );
};
