import { useCallback, useState } from 'react';
import { useApi } from '@/data/api';

/*
  One write on a checklist or an assignment. `write` resolves to 'ok', 'refused' (403 or 409: the screen was out of
  date or not allowed, so everything is read again) or 'failed' (anything else, so a form can stay open to retry).
*/
export function useWrite() {
  const api = useApi();
  const [state, setState] = useState({ busy: false, error: '' });
  const write = useCallback(
    async (fn) => {
      setState({ busy: true, error: '' });
      try {
        await fn();
        setState({ busy: false, error: '' });
        return 'ok';
      } catch (e) {
        const refused = e?.status === 403 || e?.status === 409;
        const message = e?.message || 'Something went wrong. Try again.';
        setState({ busy: false, error: refused ? `${message} The information on this page has been refreshed.` : message });
        if (refused) api.refresh?.();
        return refused ? 'refused' : 'failed';
      }
    },
    [api],
  );
  const clear = useCallback(() => setState((s) => ({ ...s, error: '' })), []);
  return [write, { ...state, clear }];
}
