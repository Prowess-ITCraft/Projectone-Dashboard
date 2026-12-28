const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/* What is wrong with an engineer's name and email, by field; undefined where nothing is. The server checks them again. */
export const engineerErrors = ({ name, email }) => ({
  name: !name.trim() ? "Enter the engineer's full name." : undefined,
  email: !EMAIL.test(email.trim()) ? 'Enter a valid email address.' : undefined,
});
