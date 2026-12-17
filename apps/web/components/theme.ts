"use client";

import { createTheme } from "@mui/material/styles";

declare module "@mui/material/styles" {
  interface BreakpointOverrides {
    wide: true;
  }
}

const COARSE = "@media (pointer: coarse)";
// Touch devices (phones, iPads incl. iPad Pro wider than laptops) get >= 44px targets.
const touchTarget = { [COARSE]: { minHeight: 44 } };

export const theme = createTheme({
  cssVariables: { colorSchemeSelector: "class" },
  colorSchemes: {
    light: {
      palette: {
        primary: { main: "#0E8A6A" },
        background: { default: "#F6F7F9", paper: "#FFFFFF" },
      },
    },
    dark: {
      palette: {
        primary: { main: "#3DD6A6" },
        // Near-black for OLED screens.
        background: { default: "#000000", paper: "#0E1114" },
      },
    },
  },
  // Device classes, documented in specs/FRONTEND-DESIGN.md.
  breakpoints: {
    values: { xs: 0, sm: 600, md: 744, lg: 1024, xl: 1280, wide: 1600 },
  },
  shape: { borderRadius: 12 },
  typography: {
    fontFamily: "var(--font-geist-sans), system-ui, -apple-system, sans-serif",
    button: { textTransform: "none", fontWeight: 600 },
  },
  components: {
    MuiButton: { styleOverrides: { root: touchTarget } },
    MuiIconButton: { styleOverrides: { root: { [COARSE]: { minWidth: 44, minHeight: 44 } } } },
    MuiListItemButton: { styleOverrides: { root: touchTarget } },
    MuiPaper: { defaultProps: { elevation: 0 } },
    MuiCard: { defaultProps: { variant: "outlined" } },
  },
});
