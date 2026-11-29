/**
 * Glossa theme — one place for colours and spacing tokens.
 *
 * `theme()` returns accessors ("var(--accent)") that are valid only inside
 * UI style values, so the raw palette is exported next to them.
 */

export const palette = {
  bg: "#0B0E13",
  surface: "#151A22",
  surfaceAlt: "#1B222C",
  border: "#27303D",
  text: "#EDF1F7",
  textMuted: "#8A94A6",
  accent: "#3D7BFF",
  accentSoft: "#12203A",
  good: "#39C07A",
  bad: "#E0644F",
} as const;

export const colors = theme({
  bg: palette.bg,
  surface: palette.surface,
  border: palette.border,
  text: palette.text,
  textMuted: palette.textMuted,
  accent: palette.accent,
  colorScheme: "dark",
  "comfort-top": 10,
  "comfort-bottom": 8,
  "comfort-left": 16,
  "comfort-right": 16,
});

export const card = {
  bgColor: palette.surface,
  border: `1px solid ${palette.border}`,
  borderRadius: 16,
  p: 16,
  gap: 10,
} as const;

export const smallText = {
  color: palette.textMuted,
  fontSize: 13,
} as const;
