/*
  The Admins who can sign in and work, counted as the server does: active, and not on a temporary password that may
  expire unused. The server never lets the last one be deactivated.
*/
export const usableAdmins = (users) => users.filter((u) => u.role === 'admin' && u.active && !u.temporaryPasswordExpiresAt);

/*
  What an account's status is, for the Users page: { label, tone, until }. `until` is when a temporary password stops
  working. An account that must change its password without holding a temporary one has an old password that does not
  meet the password rules.
*/
export function accountStatus(user, now = Date.now()) {
  if (!user.active) return { label: 'Deactivated', tone: 'muted' };
  if (!user.mustChangePassword) return { label: 'Active', tone: 'positive' };
  const until = user.temporaryPasswordExpiresAt;
  if (!until) return { label: 'Must change password', tone: 'warning' };
  return until <= now ? { label: 'Temporary password expired', tone: 'danger' } : { label: 'Temporary password', tone: 'warning', until };
}
