import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { useColorScheme } from "react-native";

import tokens from "../theme/tokens.json";

/** Tokens oficiales v1.0 (propuestas-diseno/paleta/tokens.json). Menta solo sobre fondos oscuros. */
export type ThemeMode = "light" | "dark" | "auto";
type Palette = typeof tokens.light;

export interface Theme {
  mode: ThemeMode;
  scheme: "light" | "dark";
  c: Palette;
  space: (n: number) => number;
  radius: number;
  minTouch: number;
  setMode: (m: ThemeMode) => void;
}

const ThemeContext = createContext<Theme | null>(null);

export function ThemeProvider({ children, initialMode = "auto" }: { children: ReactNode; initialMode?: ThemeMode }) {
  const system = useColorScheme();
  const [mode, setMode] = useState<ThemeMode>(initialMode);
  const scheme = mode === "auto" ? (system === "dark" ? "dark" : "light") : mode;
  const value = useMemo<Theme>(
    () => ({ mode, scheme, c: (scheme === "dark" ? tokens.dark : tokens.light) as Palette, space: (n) => n * 4, radius: 14, minTouch: 48, setMode }),
    [mode, scheme],
  );
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): Theme {
  const t = useContext(ThemeContext);
  if (!t) throw new Error("useTheme fuera de ThemeProvider");
  return t;
}
