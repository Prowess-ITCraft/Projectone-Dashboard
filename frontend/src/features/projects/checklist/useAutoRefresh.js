import { useEffect } from 'react';
import { CHECKLIST_REFRESH_MS } from './constants';

/* Other people work in their own sessions, so ask the server again every few seconds and when the tab comes back to
   the front */
export function useAutoRefresh(reload) {
  useEffect(() => {
    const again = () => document.visibilityState === 'visible' && reload();
    const timer = setInterval(again, CHECKLIST_REFRESH_MS);
    document.addEventListener('visibilitychange', again);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', again);
    };
  }, [reload]);
}
