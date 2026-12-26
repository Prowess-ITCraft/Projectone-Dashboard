/* Sets the colour theme before the page paints, so there is no flash (the same rule as src/lib/theme.js). A file of its own,
   because the production Content-Security-Policy refuses scripts written inside the page. */
try {
  const saved = localStorage.getItem('projectone.theme');
  const system = matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
  document.documentElement.dataset.theme = saved === 'light' || saved === 'dark' ? saved : system;
} catch {
  // storage can be blocked; the app sets the theme itself when it starts
}
