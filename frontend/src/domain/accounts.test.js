import { describe, expect, it } from 'vitest';
import { accountStatus, usableAdmins } from './accounts.js';

describe('usableAdmins', () => {
  it('counts only active Admins with a password of their own', () => {
    const admin = (id, more) => ({ id, role: 'admin', active: true, temporaryPasswordExpiresAt: null, ...more });
    const users = [admin(1), admin(2, { active: false }), admin(3, { temporaryPasswordExpiresAt: 5 }), admin(4, { role: 'engineer' })];
    expect(usableAdmins(users).map((u) => u.id)).toEqual([1]);
  });
});

describe('accountStatus', () => {
  const user = (more) => ({ active: true, mustChangePassword: false, temporaryPasswordExpiresAt: null, ...more });
  const label = (more) => accountStatus(user(more), 1000).label;

  it('names every state an account can be in', () => {
    expect(label({})).toBe('Active');
    expect(label({ mustChangePassword: true })).toBe('Must change password');
    expect(accountStatus(user({ mustChangePassword: true, temporaryPasswordExpiresAt: 1001 }), 1000)).toEqual({
      label: 'Temporary password',
      tone: 'warning',
      until: 1001,
    });
    expect(label({ mustChangePassword: true, temporaryPasswordExpiresAt: 1000 })).toBe('Temporary password expired');
  });

  it('shows a deactivated account as deactivated, whatever its password', () => {
    expect(label({ active: false, mustChangePassword: true, temporaryPasswordExpiresAt: 5000 })).toBe('Deactivated');
  });
});
