// Design tokens shared by web (Tailwind theme) and mobile (React Native styles).
// Look and feel follows the Anka reference: warm brown primary, flat surfaces, square corners.

export const colors = {
  background: "#fcf9f8",
  surface: "#fcf9f8",
  surfaceDim: "#dcd9d9",
  surfaceContainerLowest: "#ffffff",
  surfaceContainerLow: "#f6f3f2",
  surfaceContainer: "#f0eded",
  surfaceContainerHigh: "#eae7e7",
  surfaceContainerHighest: "#e5e2e1",
  surfaceTint: "#8c4d3a",

  primary: "#522010",
  onPrimary: "#ffffff",
  primaryContainer: "#6e3524",
  onPrimaryContainer: "#ef9f88",
  primaryFixed: "#ffdbd1",
  primaryFixedDim: "#ffb59f",
  onPrimaryFixed: "#380c02",

  secondary: "#8c4b52",
  onSecondary: "#ffffff",
  secondaryContainer: "#fdabb2",
  onSecondaryContainer: "#7a3c43",

  tertiary: "#2b3034",
  onTertiary: "#ffffff",
  tertiaryContainer: "#41464b",
  onTertiaryContainer: "#b0b4ba",

  onSurface: "#1c1b1b",
  onSurfaceVariant: "#53433f",
  inverseSurface: "#313030",
  inverseOnSurface: "#f3f0ef",

  outline: "#86736e",
  outlineVariant: "#d8c2bc",

  error: "#ba1a1a",
  onError: "#ffffff",
  errorContainer: "#ffdad6",
  onErrorContainer: "#93000a",

  success: "#059669",
  onSuccess: "#ffffff",
  successContainer: "#d1fae5",
  onSuccessContainer: "#065f46",

  warning: "#b45309",
  onWarning: "#ffffff",
  warningContainer: "#fef3c7",
  onWarningContainer: "#78350f",
} as const;

export const fonts = {
  headline: "Manrope",
  body: "Work Sans",
  label: "Work Sans",
} as const;

/** Square by default; small radii only where needed. Values in px. */
export const radius = { none: 0, sm: 2, md: 4, lg: 8, xl: 16 } as const;

export const spacing = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;

export const layout = { headerHeight: 56, contentMaxWidth: 1280, pagePaddingX: 24 } as const;

export const shadows = {
  editorial: "0 20px 40px rgba(28, 27, 27, 0.06)",
  card: "0 4px 20px rgba(28, 27, 27, 0.08)",
  cardHover: "0 10px 40px rgba(28, 27, 27, 0.12)",
} as const;
