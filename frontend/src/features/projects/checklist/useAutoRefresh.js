import { useEffect } from 'react';
import { CHECKLIST_REFRESH_MS } from './constants';

/* One clock for every part of the screen that refreshes, so parts that show the same data ask in the same moment and
   share one request */
const waiting = new Set();
let timer = null;

const again = () => document.visibilityState === 'visible' && waiting.forEach((reload) => reload({ background: true }));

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
   the front. These are background requests, like the bell's: a page nobody touches still signs out after the usual time */
export function useAutoRefresh(reload) {
  useEffect(() => {
    start(reload);
    return () => stop(reload);
  }, [reload]);
}
