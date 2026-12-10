/**
 * Non-sensitive UI preferences only (column layout, sidebar state).
 * Never store tokens, keys or customer data here.
 */
const PREFIX = "webyuz.ui.";

export const uiStorage = {
  getItem(key: string): string | null {
    try {
      return window.localStorage.getItem(PREFIX + key);
    } catch {
      return null;
    }
  },
  setItem(key: string, value: string): void {
    try {
      window.localStorage.setItem(PREFIX + key, value);
    } catch {
      /* storage unavailable: preferences are not persisted */
    }
  },
  removeItem(key: string): void {
    try {
      window.localStorage.removeItem(PREFIX + key);
    } catch {
      /* ignore */
    }
  },
};
