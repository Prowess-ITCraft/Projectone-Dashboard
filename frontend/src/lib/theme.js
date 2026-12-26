import { useCallback, useEffect, useState } from 'react';

/*
  The colour theme. The person's own choice is kept under one key (the top bar's button and the sign-in page's button
  both write it). Until they choose, the computer's setting decides; public/theme.js applies the same rule before the
  page paints, so there is no flash.
*/
export const THEME_KEY = 'projectone.theme';

const stored = () => {
  try {
    const value = localStorage.getItem(THEME_KEY);
    return value === 'light' || value === 'dark' ? value : null;
  } catch {
    return null; // storage can be blocked (private mode)
  }
};

const systemTheme = () =>
  typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';

export const currentTheme = () => stored() ?? systemTheme();

export function useTheme() {
  const [theme, setTheme] = useState(currentTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  // without a choice of their own, the page follows the computer when its setting changes
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined;
    const query = window.matchMedia('(prefers-color-scheme: light)');
    const onChange = () => stored() ?? setTheme(systemTheme());
    query.addEventListener?.('change', onChange);
    return () => query.removeEventListener?.('change', onChange);
  }, []);

  const toggle = useCallback(() => {
    const next = theme === 'dark' ? 'light' : 'dark';
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch {
      // the theme still applies for this visit
    }
    setTheme(next);
  }, [theme]);

  return { theme, dark: theme === 'dark', toggle };
}
