import React from "react";
import { AbsoluteFill } from "remotion";
import { colors } from "../theme";

// Charcoal "control panel" backdrop with faint floor-marking grid, shared by all scenes.
export const Background: React.FC = () => (
  <>
    <AbsoluteFill
      style={{ background: `radial-gradient(ellipse at 50% 35%, #23262b 0%, ${colors.ink} 70%)` }}
    />
    <AbsoluteFill
      style={{
        backgroundImage:
          "linear-gradient(rgba(255,255,255,0.025) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.025) 1px, transparent 1px)",
        backgroundSize: "60px 60px",
      }}
    />
  </>
);
