/*
  One request for screens that ask for the same thing at the same moment. `read(key, load)` answers with the request
  already on its way for that key; with `keepMs` the answer is also given again for that long. `clear` is called after
  every change and whenever the signed-in account changes, so nobody is answered with what was true before.

  `handOver(key, answer)` puts aside an answer that already arrived as part of a larger one, and `take(key)` gives it
  once, within `HAND_OVER_MS` of arriving.
*/
const HAND_OVER_MS = 5000;

export function createSharedReads({ now = () => Date.now() } = {}) {
  const reads = new Map();
  const aside = new Map();

  return {
    read(key, load, { keepMs = 0 } = {}) {
      const hit = reads.get(key);
      if (hit && now() < hit.until) return hit.answer;
      const entry = { answer: load(), until: Infinity };
      reads.set(key, entry);
      const mine = () => reads.get(key) === entry;
      entry.answer.then(
        () => {
          if (!mine()) return;
          if (keepMs) entry.until = now() + keepMs;
          else reads.delete(key);
        },
        () => mine() && reads.delete(key),
      );
      return entry.answer;
    },
    handOver(key, answer) {
      const entry = { answer, until: Infinity };
      aside.set(key, entry);
      answer.then(
        () => (entry.until = now() + HAND_OVER_MS),
        () => aside.get(key) === entry && aside.delete(key),
      );
    },
    take(key) {
      const entry = aside.get(key);
      aside.delete(key);
      return entry && now() < entry.until ? entry.answer : null;
    },
    clear() {
      reads.clear();
      aside.clear();
    },
  };
}
