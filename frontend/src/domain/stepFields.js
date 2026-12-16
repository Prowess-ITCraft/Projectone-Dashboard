/*
  The questions on a step (the server sends them with the step's settings) and what is saved so far. The server checks
  every answer again; these rules only keep the form honest while it is being filled in.
*/

/* Whether a required question still has no answer. A checkbox always has one (unticked is false). */
export function missingAnswers(fields, answers) {
  return fields
    .filter((f) => {
      if (f.type === 'checkbox' || f.key in answers) return false;
      return f.required || (f.requiredIf != null && answers[f.requiredIf.field] === f.requiredIf.equals);
    })
    .map((f) => f.label);
}

/* What the form holds as the answers to send: typed text trimmed, empty text and numbers left out */
export function cleanAnswers(fields, draft) {
  const out = {};
  for (const f of fields) {
    const value = draft[f.key];
    if (value === undefined || value === null) continue;
    if (f.type === 'text') {
      const text = String(value).trim();
      if (text) out[f.key] = text;
    } else if (f.type === 'number') {
      if (value !== '' && Number.isInteger(Number(value))) out[f.key] = Number(value);
    } else out[f.key] = value === true;
  }
  return out;
}

export const sameAnswers = (a, b) => {
  const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
  return [...keys].every((k) => a[k] === b[k]);
};

/* An answer as a sentence part for the read-only view */
export function describeAnswer(field, value) {
  if (value === undefined) return 'not answered';
  if (field.type === 'yesno') return value ? 'Yes' : 'No';
  if (field.type === 'checkbox') return value ? 'Yes' : 'No';
  return String(value);
}
