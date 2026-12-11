import { beforeAll, describe, expect, it } from 'vitest';
import { extractPdfText } from '@/lib/pdfText';
import { CLIENT_ROW, FULL_LINE, makePi, ROWS, SERVER_ROW } from '@/test/makePi';
import { makePdf } from '@/test/makePdf';
import { CHECK_REASONS, readPi, rowNumberProblems, splitNameAndScope, toIsoDate } from './piReader';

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
    const withExtra = await read(
      makePi({ number: '', pages: [[{ ...CLIENT_ROW, text: ['XXXXXX Licence', 'XXXXXX Add-on'], extra: 'XXXXXX Add-on' }]] }),
    );
    expect(JSON.stringify(withExtra)).not.toMatch(/11,111|22,222|33,333|44,444|55,555|GST @|Total|Payment|Bank|000011112222/);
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
    expect(extraction.lines.map((l) => l.check)).toEqual([undefined, CHECK_REASONS.pageBreak, undefined, undefined]);
  });

  it('keeps an unnumbered extra item out of the name, as its own specification line, and asks to check', async () => {
    // the first line runs to the edge of the column, so without its own price the next line would join the name
    const row = { qty: 1, text: [FULL_LINE, 'XXXXXX Replication Enterprise'], extra: 'XXXXXX Replication Enterprise' };
    const { extraction, problems } = await read(makePi({ pages: [[row, CLIENT_ROW]] }));
    expect(problems).toEqual([]);
    expect(extraction.lines).toHaveLength(2);
    expect(extraction.lines[0]).toMatchObject({ title: FULL_LINE, scope_items: ['XXXXXX Replication Enterprise'] });
    expect(extraction.lines[0].check).toContain(CHECK_REASONS.extraItem);
    expect(extraction.lines[1].check).toBeUndefined();
  });

  it('leaves a missing quantity blank', async () => {
    const { extraction } = await read(makePi({ pages: [[{ ...CLIENT_ROW, qty: null }]] }));
    expect(extraction.lines[0].qty).toBe('');
  });

  it('cannot read a table with a different layout', async () => {
    const other = makePdf([
      [
        { x: 60, y: 700, text: 'Item code' },
        { x: 200, y: 700, text: 'Particulars of goods' },
        { x: 420, y: 700, text: 'Units' },
        { x: 60, y: 685, text: '1' },
        { x: 200, y: 685, text: 'XXXXXX Tower Server' },
        { x: 420, y: 685, text: '1' },
      ],
    ]);
    expect((await read(other)).extraction).toBeNull();
  });

  it.each([
    [{ number: '' }, 'The PI number was not found.'],
    [{ date: '' }, 'The PI date was not found.'],
    [{ pages: [[{ ...CLIENT_ROW, qty: null }]] }, 'No quantity was read for line 1.'],
    [{ pages: [[CLIENT_ROW, { ...CLIENT_ROW, no: 2 }, { ...CLIENT_ROW, no: 4 }]] }, 'Row 3 missing.'],
    [{ pages: [[CLIENT_ROW, { ...CLIENT_ROW, no: 1 }]] }, 'Row 1 repeated.'],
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
    expect(split(['XXXXXX Server'], ['8 Core CPU'])).toEqual({ title: 'XXXXXX Server', scope: ['8 Core CPU'], unsure: false });
    expect(split(['XXXXXX Server'], ['iDRAC Basic']).scope).toEqual(['iDRAC Basic']);
    expect(split(['Support that includes:', 0.95], ['• Monthly report'])).toEqual({
      title: 'Support that includes:',
      scope: ['Monthly report'],
      unsure: false,
    });
  });

  it('says it is unsure only when a width close to the limit decided', () => {
    expect(split(['Nearly full', 0.88], ['Next line']).unsure).toBe(true);
    expect(split(['Just full', 0.91], ['Next line']).unsure).toBe(true);
    expect(split(['Clearly short', 0.6], ['Next line']).unsure).toBe(false);
    expect(split(['Clearly full', 0.97], ['Next line']).unsure).toBe(false);
    expect(split(['Nearly full,', 0.88], ['Next line']).unsure).toBe(false); // the comma settles it
  });

  it('does not join a second item under a name that only nearly fills the column', () => {
    expect(split(['XXXXXX Backup Licence per year', 0.895], ['XXXXXX Replication Enterprise'])).toEqual({
      title: 'XXXXXX Backup Licence per year',
      scope: ['XXXXXX Replication Enterprise'],
      unsure: true,
    });
  });
});

describe('row numbers', () => {
  it.each([
    [[1, 2, 3], []],
    [[1, 2, 4], ['Row 3 missing.']],
    [[2, 3], ['Row 1 missing.']],
    [[1, 4], ['Rows 2, 3 missing.']],
    [[1, 2, 2], ['Row 2 repeated.']],
    [[1, 3, 2], ['Rows out of order.']],
    [[1, 90], ['Rows out of order.']],
  ])('%j', (numbers, problems) => {
    expect(rowNumberProblems(numbers)).toEqual(problems);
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
