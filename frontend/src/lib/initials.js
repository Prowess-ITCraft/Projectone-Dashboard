/*
  Up to two initials of a name, for the round avatars. The demo engineers "Engineer 01" to "Engineer 10" would all read
  "E0" or "E1", so they show E and their number instead: E1 to E10.
*/
const NUMBERED_ENGINEER = /^Engineer\s+(0[1-9]|10)$/i;

export const initialsOf = (name = '') => {
  const numbered = name.trim().match(NUMBERED_ENGINEER);
  if (numbered) return `E${Number(numbered[1])}`;
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join('') || '?'
  );
};
