import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';

// jsdom does no layout, so this checks that the rule which places them is there
it('puts the saved answers of a step under its title, not in the narrow column of the number', () => {
  const css = readFileSync('src/styles/work.css', 'utf8');
  expect(css).toMatch(/\.ck-step > \.ck-answers\s*\{\s*grid-column: 2 \/ -1;/);
});
