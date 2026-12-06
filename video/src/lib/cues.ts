import { msToFrame } from "../theme";
import type { Word } from "../components/Captions";

// Animation cues come from the narration's word timings, so re-generating the voice keeps
// every animation in sync. `nth` picks a later occurrence of a repeated word.
export const makeCue =
  (words: Word[], fps: number) =>
  (needle: string, nth = 0, offsetFrames = 0): number => {
    const hits = words.filter((w) => w.text.includes(needle));
    const w = hits[nth];
    if (!w) throw new Error(`cue word not in narration: ${needle} #${nth}`);
    return msToFrame(w.startMs, fps) + offsetFrames;
  };

export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
