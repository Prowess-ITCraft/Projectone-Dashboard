/*
  "Load sample projects", "Reset project data" and "Reset all data" are for local testing, so they show only when
  VITE_SHOW_DEV_TOOLS is exactly "true". Missing or anything else hides them.
*/
export const showDevTools = () => import.meta.env.VITE_SHOW_DEV_TOOLS === 'true';
