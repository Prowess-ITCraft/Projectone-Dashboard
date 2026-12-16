import { useEffect } from 'react';
import { CHECKLIST_REFRESH_MS } from './constants';

/* One clock for every part of the screen that refreshes, so parts that show the same data ask in the same moment and
   share one request */
const waiting = new Set();
let timer = null;

const again = () => document.visibilityState === 'visible' && waiting.forEach((reload) => reload());

function start(reload) {
  waiting.add(reload);
  if (waiting.size > 1) return;
  timer = setInterval(again, CHECKLIST_REFRESH_MS);
  document.addEventListener('visibilitychange', again);
}

function stop(reload) {
  waiting.delete(reload);
  if (waiting.size) return;
  clearInterval(timer);
  document.removeEventListener('visibilitychange', again);
}

/* Other people work in their own sessions, so ask the server again every few seconds and when the tab comes back to
   the front */
export function useAutoRefresh(reload) {
  useEffect(() => {
    start(reload);
    return () => stop(reload);
  }, [reload]);
}
