import { useEffect } from "react";
import { useTranslation } from "react-i18next";

import type { AppSettings } from "@/lib/schemas";

/** Applies theme and language from persisted settings. */
export function useAppearance(settings: AppSettings | undefined): void {
  const { i18n } = useTranslation();
  const theme = settings?.theme ?? "system";
  const language = settings?.language ?? "tr";

  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const dark = theme === "dark" || (theme === "system" && mq.matches);
      document.documentElement.classList.toggle("dark", dark);
      document.documentElement.style.colorScheme = dark ? "dark" : "light";
    };
    apply();
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [theme]);

  useEffect(() => {
    if (i18n.language !== language) void i18n.changeLanguage(language);
    document.documentElement.lang = language;
  }, [language, i18n]);
}
