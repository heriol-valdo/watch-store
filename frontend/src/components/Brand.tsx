import { theme, toggleTheme } from "../lib/theme";

const SUN = "M12 3v2M12 19v2M5 5l1.4 1.4M17.6 17.6 19 19M3 12h2M19 12h2M5 19l1.4-1.4M17.6 6.4 19 5M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z";
const MOON = "M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10z";

/** Logo : cadran de montre dans un disque émeraude. */
export const Logo = () => (
  <svg width="26" height="26" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <circle cx="12" cy="12" r="11" fill="var(--accent)" />
    <circle cx="12" cy="12" r="7" stroke="#fff" stroke-width="1.6" />
    <path d="M12 8.5V12l2.5 1.6" stroke="#fff" stroke-width="1.6" stroke-linecap="round" />
  </svg>
);

/** Bascule clair / sombre (en-tête, page de connexion). */
export function ThemeButton(props: { class?: string }) {
  const label = () => (theme() === "dark" ? "Passer en mode clair" : "Passer en mode sombre");
  return (
    <button class={`${props.class ?? "icon"} tip-below`} onClick={toggleTheme} aria-label={label()} data-tip={label()}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d={theme() === "dark" ? SUN : MOON} />
      </svg>
    </button>
  );
}
