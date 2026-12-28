/*
  What a password must be, for showing on screen while it is typed. It mirrors backend/app/domain/password_rules.py,
  which enforces the rules. The check for common passwords is made only by the server, so it has no row here.
*/
export const MIN_PASSWORD = 10;
const MIN_NAME_PART = 3; // a shorter part of a name is inside too many ordinary words to be refused

const holdsIdentity = (password, { name = '', email = '' }) => {
  const typed = password.toLowerCase();
  const names = name.toLowerCase().split(/\s+/);
  const address = email.trim().toLowerCase();
  return [...names, names.join(''), address, address.split('@')[0]].some((part) => part.length >= MIN_NAME_PART && typed.includes(part));
};

/* Each rule with whether `password` meets it. `person` is who the password is for: { name, email }. */
export const passwordRules = (password, person = {}) => [
  { key: 'length', label: `At least ${MIN_PASSWORD} characters`, met: [...password].length >= MIN_PASSWORD },
  { key: 'upper', label: 'An uppercase letter', met: /\p{Lu}/u.test(password) },
  { key: 'lower', label: 'A lowercase letter', met: /\p{Ll}/u.test(password) },
  { key: 'number', label: 'A number', met: /\p{Nd}/u.test(password) },
  { key: 'special', label: 'A special character, such as ! or #', met: /[\p{P}\p{S}]/u.test(password) },
  { key: 'identity', label: 'Does not contain your name or email', met: password !== '' && !holdsIdentity(password, person) },
];

/* What is wrong with the two new password fields, by field; undefined where nothing is */
export const newPasswordErrors = ({ current, next, again }, person) => ({
  next: passwordRules(next, person).some((rule) => !rule.met)
    ? 'The password does not meet every rule below.'
    : next === current
      ? 'Choose a password different from the current one.'
      : undefined,
  again: again !== next ? 'The two new passwords do not match.' : undefined,
});
