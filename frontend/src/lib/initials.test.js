import { describe, expect, it } from 'vitest';
import { initialsOf } from './initials';

describe('initialsOf', () => {
  it('shows E and the number for Engineer 01 to Engineer 10', () => {
    expect(initialsOf('Engineer 01')).toBe('E1');
    expect(initialsOf('Engineer 09')).toBe('E9');
    expect(initialsOf('Engineer 10')).toBe('E10');
  });

  it('keeps the first letters of every other name', () => {
    expect(initialsOf('Engineer 11')).toBe('E1');
    expect(initialsOf('Engineer 00')).toBe('E0');
    expect(initialsOf('Engineer')).toBe('E');
    expect(initialsOf('Ravi Kumar Singh')).toBe('RK');
    expect(initialsOf('asha')).toBe('A');
    expect(initialsOf('')).toBe('?');
  });
});
