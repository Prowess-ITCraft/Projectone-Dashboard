import { describe, expect, it } from 'vitest';
import { cleanAnswers, describeAnswer, missingAnswers, sameAnswers } from './stepFields';

const FIELDS = [
  { key: 'unstable', type: 'yesno', label: 'Unstable?', required: true, requiredIf: null },
  { key: 'see', type: 'text', label: 'What you see', required: false, requiredIf: { field: 'unstable', equals: true } },
  { key: 'total', type: 'number', label: 'Total errors', required: true, requiredIf: null },
  { key: 'kernel', type: 'checkbox', label: 'Kernel error', required: false, requiredIf: null },
];

describe('the questions of a step', () => {
  it('lists the required questions that have no answer yet', () => {
    expect(missingAnswers(FIELDS, {})).toEqual(['Unstable?', 'Total errors']);
    expect(missingAnswers(FIELDS, { unstable: false, total: 0 })).toEqual([]); // false and 0 are answers
    expect(missingAnswers(FIELDS, { unstable: true, total: 0 })).toEqual(['What you see']);
  });

  it('turns what is typed into the answers to send', () => {
    const draft = { unstable: true, see: '  reboots  ', total: '12', kernel: true };
    expect(cleanAnswers(FIELDS, draft)).toEqual({ unstable: true, see: 'reboots', total: 12, kernel: true });
    expect(cleanAnswers(FIELDS, { see: '   ', total: '', kernel: undefined })).toEqual({});
    expect(cleanAnswers(FIELDS, { total: '1.5' })).toEqual({});
  });

  it('compares answers and describes them', () => {
    expect(sameAnswers({ a: 1 }, { a: 1 })).toBe(true);
    expect(sameAnswers({ a: 1 }, { a: 1, b: false })).toBe(false);
    expect(describeAnswer(FIELDS[0], true)).toBe('Yes');
    expect(describeAnswer(FIELDS[0], false)).toBe('No');
    expect(describeAnswer(FIELDS[2], 0)).toBe('0');
    expect(describeAnswer(FIELDS[1], undefined)).toBe('not answered');
  });
});
