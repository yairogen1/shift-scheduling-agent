import { Composition, Folder } from "remotion";
import { Intro } from "./scenes/Intro";
import introVoice from "./data/voice/intro.json";

const FPS = 30;
// Each scene lasts as long as its narration plus a short tail.
const sceneFrames = (endMs: number, tailMs = 1400) => Math.ceil(((endMs + tailMs) / 1000) * FPS);

export const RemotionRoot: React.FC = () => {
  return (
    <Folder name="Scenes">
      <Composition
        id="Intro"
        component={Intro}
        durationInFrames={sceneFrames(introVoice.endMs)}
        fps={FPS}
        width={1920}
        height={1080}
      />
    </Folder>
  );
};
