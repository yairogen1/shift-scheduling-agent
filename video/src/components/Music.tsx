import { Audio } from "@remotion/media";
import React from "react";
import { interpolate, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { clamp } from "../lib/cues";

// Background music: "Business Technology No Copyright" by MiroMaxMusic (Pixabay Content
// License). Not committed: the license forbids redistributing the file on its own. Download:
// https://pixabay.com/music/corporate-business-technology-no-copyright-636611/
// into public/music/business-technology.mp3 (see README).
const SRC = staticFile("music/business-technology.mp3");

const SPEECH = 0.07; // under the narration
const GAP = 0.2; // between sentences and on visual-only moments
const RAMP = 10; // frames to duck in / out

export type Interval = [number, number]; // [from, to) in frames of the full video

// Distance in frames from `frame` to the nearest narration interval (0 while speaking).
const gapTo = (frame: number, speech: Interval[]) =>
  Math.min(...speech.map(([a, b]) => (frame < a ? a - frame : frame >= b ? frame - b + 1 : 0)));

const Level: React.FC<{ speech: Interval[]; offset: number; fadeIn: number; fadeOutAt: number }> = ({
  speech,
  offset,
  fadeIn,
  fadeOutAt,
}) => {
  const frame = useCurrentFrame();
  const g = frame + offset; // frame in the full video
  const duck = interpolate(gapTo(g, speech), [0, RAMP], [SPEECH, GAP], clamp);
  const fade = Math.min(
    interpolate(frame, [0, fadeIn], [0, 1], clamp),
    interpolate(g, [fadeOutAt, fadeOutAt + 45], [1, 0], clamp),
  );
  return <Audio src={SRC} volume={duck * fade} loop />;
};

// The track restarts at `restartAt` (a chapter break), so its opening plays twice instead of a
// mid-phrase loop seam; the first part fades out under the scene transition.
export const Music: React.FC<{ speech: Interval[]; restartAt: number }> = ({ speech, restartAt }) => {
  const { durationInFrames } = useVideoConfig();
  const end = durationInFrames - 50;
  return (
    <>
      <Sequence name="Music 1" durationInFrames={restartAt + 20} layout="none">
        <Level speech={speech} offset={0} fadeIn={15} fadeOutAt={restartAt - 25} />
      </Sequence>
      <Sequence name="Music 2" from={restartAt - 10} layout="none">
        <Level speech={speech} offset={restartAt - 10} fadeIn={40} fadeOutAt={end} />
      </Sequence>
    </>
  );
};
