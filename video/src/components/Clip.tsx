import { Video } from "@remotion/media";
import React from "react";
import { Img, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

type Props = {
  take: string;
  srcFrom: number; // seconds in the recording
  srcTo: number;
  at: number; // frame in the shot where srcFrom plays
  stillBefore: string; // still frame names from plan_shots.py
  stillAfter: string;
  rate?: number; // playback speed; >1 shortens a long wait (marked on screen by the scene)
};

const fill: React.CSSProperties = { position: "absolute", width: 1920, height: 1080 };

// A piece of the real recording, with freeze frames before and after it so narration can run
// longer than the clip without the screen going blank.
export const Clip: React.FC<Props> = ({ take, srcFrom, srcTo, at, stillBefore, stillAfter, rate = 1 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const len = Math.round(((srcTo - srcFrom) * fps) / rate);
  return (
    <>
      {frame < at && <Img src={staticFile(`capture/${take}-${stillBefore}.jpg`)} style={fill} />}
      {frame >= at + len && <Img src={staticFile(`capture/${take}-${stillAfter}.jpg`)} style={fill} />}
      <Sequence from={at} durationInFrames={len} layout="none">
        <Video
          src={staticFile(`capture/${take}.mp4`)}
          trimBefore={Math.round(srcFrom * fps)}
          playbackRate={rate}
          muted
          style={fill}
        />
      </Sequence>
    </>
  );
};
