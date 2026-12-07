import React from "react";
import { Easing, interpolate, useCurrentFrame } from "remotion";

// Rectangles are in the app's CSS pixels (the page was 1920x1080, recorded at 2x).
export type Rect = { x: number; y: number; w: number; h: number };
export type Key = { at: number; rect: Rect };

export const FULL: Rect = { x: 0, y: 0, w: 1920, h: 1080 };
const MAX_SCALE = 2; // the recording is 2x, so up to 2x zoom stays pixel-sharp

const ease = Easing.bezier(0.65, 0, 0.35, 1);

const lerpRect = (frame: number, keys: Key[]): Rect => {
  if (frame <= keys[0].at) return keys[0].rect;
  for (let i = 1; i < keys.length; i++) {
    const a = keys[i - 1];
    const b = keys[i];
    if (frame <= b.at) {
      const p = interpolate(frame, [a.at, b.at], [0, 1], { easing: ease });
      return {
        x: a.rect.x + (b.rect.x - a.rect.x) * p,
        y: a.rect.y + (b.rect.y - a.rect.y) * p,
        w: a.rect.w + (b.rect.w - a.rect.w) * p,
        h: a.rect.h + (b.rect.h - a.rect.h) * p,
      };
    }
  }
  return keys[keys.length - 1].rect;
};

// A virtual camera over the recorded page: each key frames a region, moves between keys ease
// in and out. Children are laid out in page coordinates (1920x1080).
export const Camera: React.FC<{ keys: Key[]; children: React.ReactNode }> = ({ keys, children }) => {
  const frame = useCurrentFrame();
  const r = lerpRect(frame, keys);
  const s = Math.max(1, Math.min(1920 / r.w, 1080 / r.h, MAX_SCALE));
  const W = 1920 / s;
  const H = 1080 / s;
  const cx = Math.min(Math.max(r.x + r.w / 2, W / 2), 1920 - W / 2);
  const cy = Math.min(Math.max(r.y + r.h / 2, H / 2), 1080 - H / 2);
  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          width: 1920,
          height: 1080,
          transformOrigin: "0 0",
          transform: `translate(${-(cx - W / 2) * s}px, ${-(cy - H / 2) * s}px) scale(${s})`,
        }}
      >
        {children}
      </div>
    </div>
  );
};
