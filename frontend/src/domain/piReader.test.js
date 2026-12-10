import { beforeAll, describe, expect, it } from 'vitest';
import { extractPdfText } from '@/lib/pdfText';
import { CLIENT_ROW, FULL_LINE, makePi, ROWS, SERVER_ROW } from '@/test/makePi';
import { makePdf } from '@/test/makePdf';
import { readPi, splitNameAndScope, toIsoDate } from './piReader';

/* Every PDF here is generated in the test with invented data */
beforeAll(() => {
  // pdf.js wants this browser class to exist when it loads; reading text never uses it, so no canvas package is needed
  globalThis.DOMMatrix ??= class {};
});

const read = async (pdf) => readPi(await extractPdfText(pdf.buffer));

describe('reading a proforma invoice', () => {
  it('reads the number, the date, the references and the customer', async () => {
    const { extraction, problems } = await read(makePi());
    expect(problems).toEqual([]);
    expect(extraction).toMatchObject({
      document_type: 'pi',
      number: 'TEST/PI/0001',
      date: '2026-03-05',
      quote_ref: 'TEST/Q/0001',
      po_number: 'TEST-PO-1',
      po_date: '2026-03-04',
      customer: {
        name: 'M/S XXXXXX Limited',
        address: 'Plot 1, Example Estate, Sample City 400001',
        contact: 'A. Contact',
        gstin: '27AAAAA0000A1Z5',
      },
    });
  });

  it('reads each row with its quantity, and splits the item name from the specification', async () => {
    const { extraction } = await read(makePi());
    expect(extraction.lines).toEqual([
      { no: 1, qty: 1, title: 'XXXXXX Tower Server', scope_items: SERVER_ROW.text.slice(1), support_scope: false },
      { no: 2, qty: 1, title: `${FULL_LINE} Setup, User creation and Group Policy`, scope_items: [], support_scope: false },
      { no: 3, qty: 9, title: CLIENT_ROW.text[0], scope_items: [], support_scope: false },
      {
        no: 4,
        qty: 1,
        title: 'XXXXXX one time setup charges',
        scope_items: ['Weekly portal check', 'Monthly report'],
        support_scope: false,
      },
    ]);
  });

  it('never reads a price, a total, a tax, the terms or the bank details', async () => {
    const { extraction } = await read(makePi());
    expect(JSON.stringify(extraction)).not.toMatch(/11,111|22,222|33,333|GST @|Total|Payment|Bank|000011112222/);
  });

  it('follows the table over pages, with the header repeated and a row carried over', async () => {
    const pdf = makePi({
      pages: [[ROWS[0], ROWS[1]], [{ continued: true, text: ['Redundant power supply'] }, ROWS[2]], [ROWS[3]]],
      trailingHeaderPage: true,
    });
    const { extraction, problems } = await read(pdf);
    expect(problems).toEqual([]);
    expect(extraction.lines.map((l) => l.no)).toEqual([1, 2, 3, 4]);
    expect(extraction.lines[1].scope_items).toEqual(['Redundant power supply']); // part of row 2, from page 2
  });

  it.each([
    [{ number: '' }, 'The PI number was not found.'],
    [{ date: '' }, 'The PI date was not found.'],
    [{ pages: [[{ ...CLIENT_ROW, qty: null }]] }, 'No quantity was read for line 1.'],
    [{ pages: [[CLIENT_ROW, { ...CLIENT_ROW, no: 3 }]] }, 'The row numbers do not run in order, so a line may be missing.'],
  ])('keeps what it read and says what is missing: %o', async (options, problem) => {
    const { extraction, problems } = await read(makePi(options));
    expect(extraction.lines.length).toBeGreaterThan(0);
    expect(problems).toContain(problem);
  });

  it('cannot read a scan (a page with no text)', async () => {
    expect((await read(makePdf([[]]))).extraction).toBeNull();
  });

  it('cannot read a document with no order table it knows', async () => {
    const letter = makePdf([[{ x: 60, y: 700, text: 'A letter about XXXXXX with plenty of words but no order table at all.' }]]);
    expect((await read(letter)).extraction).toBeNull();
  });
});

describe('item name and specification', () => {
  const split = (...rows) => splitNameAndScope(rows.map(([value, fill = 0.4]) => ({ value, fill })));

  it('joins lines that run to the edge, end in a comma, "with" or "and", or start mid sentence', () => {
    expect(split(['Long name', 0.95], ['the rest']).title).toBe('Long name the rest');
    expect(split(['Setup,'], ['Configuration']).title).toBe('Setup, Configuration');
    expect(split(['Server with'], ['Two disks']).title).toBe('Server with Two disks');
    expect(split(['Setup and'], ['Support']).title).toBe('Setup and Support');
    expect(split(['System cleaning of all', 0.8], ['unwanted programs']).title).toBe('System cleaning of all unwanted programs');
  });

  it('starts the specification at a shorter line or a bullet', () => {
    expect(split(['XXXXXX Server'], ['8 Core CPU'])).toEqual({ title: 'XXXXXX Server', scope: ['8 Core CPU'] });
    expect(split(['XXXXXX Server'], ['iDRAC Basic']).scope).toEqual(['iDRAC Basic']);
    expect(split(['Support that includes:', 0.95], ['• Monthly report'])).toEqual({
      title: 'Support that includes:',
      scope: ['Monthly report'],
    });
  });
});

describe('dates', () => {
  it.each([
    ['5th March, 2026', '2026-03-05'],
    ['21 Sept 2026', '2026-09-21'],
    ['04-03-2026', '2026-03-04'],
    ['31-02-2026', ''],
    ['soon', ''],
  ])('reads "%s"', (text, iso) => {
    expect(toIsoDate(text)).toBe(iso);
  });
});
