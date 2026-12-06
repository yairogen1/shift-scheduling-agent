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

export const skillColors: Record<string, { bg: string; edge: string; label: string }> = {
  forklift: { bg: "#F8E3C8", edge: "#B45309", label: "מלגזן" },
  picker: { bg: "#DDE8D5", edge: "#2F6B3A", label: "מלקט" },
  supervisor: { bg: "#D9E3EE", edge: "#2B5A8A", label: "אחראי משמרת" },
};

export const fonts = {
  body: loadRubik("normal", { weights: ["400", "500", "700"], subsets: ["hebrew", "latin"] })
    .fontFamily,
  heading: loadSecular("normal", { weights: ["400"], subsets: ["hebrew", "latin"] }).fontFamily,
};

export const msToFrame = (ms: number, fps: number) => Math.round((ms / 1000) * fps);
