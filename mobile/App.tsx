import { AppRoot } from "./src/AppRoot";
import { ThemeProvider } from "./src/ui/theme";

export default function App() {
  return (
    <ThemeProvider>
      <AppRoot />
    </ThemeProvider>
  );
}
