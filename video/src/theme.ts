import { loadFont as loadRubik } from "@remotion/google-fonts/Rubik";
import { loadFont as loadSecular } from "@remotion/google-fonts/SecularOne";

// Same "dispatch board" palette as the app (.streamlit/config.toml) and the landing page.
export const colors = {
  ink: "#16181B",
  panel: "#24272B",
  panelEdge: "#363A40",
  paper: "#F3F1EC",
  paperDim: "#cfc9bd",
  accent: "#B45309",
  amber: "#F2B544",
  red: "#B42318",
  changed: "#FFE29A",
};

// Karaoke caption palettes. `activeBg` draws a marker behind the spoken word.
type CaptionPalette = {
  panel: string;
  border: string;
  upcoming: string;
  spoken: string;
  active: string;
  activeBg?: string;
  shadow?: string;
};
export const captionPalettes = {
  amber: {
    panel: "rgba(22,24,27,0.82)",
    border: colors.panelEdge,
    upcoming: "rgba(243,241,236,0.38)",
    spoken: colors.paper,
    active: colors.amber,
  },
  mint: {
    panel: "rgba(16,32,30,0.84)",
    border: "#2C4A45",
    upcoming: "rgba(226,240,236,0.40)",
    spoken: "#E6F2EE",
    active: "#7FE0C4",
  },
  marker: {
    panel: "rgba(22,24,27,0.82)",
    border: colors.panelEdge,
    upcoming: "rgba(243,241,236,0.45)",
    spoken: colors.paper,
    active: colors.ink,
    activeBg: colors.amber,
  },
  paper: {
    panel: "#FBFAF6",
    border: colors.accent,
    // lifts the light panel off the light app recordings
    shadow: "0 10px 30px rgba(22,24,27,0.45), 0 0 0 1px rgba(22,24,27,0.25)",
    upcoming: "rgba(22,24,27,0.35)",
    spoken: colors.ink,
    active: colors.accent,
  },
} satisfies Record<string, CaptionPalette>;
export const captions: CaptionPalette = captionPalettes.paper;

export const skillColors: Record<
  string,
  { bg: string; edge: string; label: string }
> = {
  forklift: { bg: "#F8E3C8", edge: "#B45309", label: "מלגזן" },
  picker: { bg: "#DDE8D5", edge: "#2F6B3A", label: "מלקט" },
  supervisor: { bg: "#D9E3EE", edge: "#2B5A8A", label: "אחראי משמרת" },
};

export const fonts = {
  body: loadRubik("normal", {
    weights: ["400", "500", "700"],
    subsets: ["hebrew", "latin"],
  }).fontFamily,
  heading: loadSecular("normal", {
    weights: ["400"],
    subsets: ["hebrew", "latin"],
  }).fontFamily,
};

export const msToFrame = (ms: number, fps: number) =>
  Math.round((ms / 1000) * fps);
