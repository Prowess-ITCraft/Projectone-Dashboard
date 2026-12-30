import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';

// jsdom cannot draw Edge's own buttons, so this checks that the rule which hides them is there
it('hides the reveal and clear buttons Edge adds to password fields, which would cover the eye button', () => {
  const css = readFileSync('src/styles/base.css', 'utf8');
  expect(css).toMatch(/input::-ms-reveal,\s*input::-ms-clear\s*\{\s*display: none;/);
});
