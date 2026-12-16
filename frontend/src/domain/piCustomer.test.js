import { beforeAll, describe, expect, it } from 'vitest';
import { extractPdfText } from '@/lib/pdfText';
import { CUSTOMER, ISSUER, makePi } from '@/test/makePi';
import { makePdf } from '@/test/makePdf';
import { readCustomer, readPi } from './piReader';

/* Every PDF here is generated in the test with invented data (customer XXXXXX) */
beforeAll(() => {
  globalThis.DOMMatrix ??= class {};
});

const pagesOf = async (pdf) => extractPdfText(pdf.buffer);
const customerOf = async (options) => readCustomer(await pagesOf(makePi(options)));

const NAME = 'M/S XXXXXX Limited';
const ADDRESS = 'Plot 1, Example Estate, Sample City 400001';
const GSTIN = '27AAAAA0000A1Z5';

describe('the customer details in the Bill To block', () => {
  // the two templates (a short block, a block with every labelled line) on pages with each of the two margins
  it.each([
    ['the short block, wide margin', { block: 'basic', margin: 63 }, { name: NAME, address: ADDRESS }],
    ['the short block, narrow margin', { block: 'basic', margin: 18 }, { name: NAME, address: ADDRESS }],
    [
      'the labelled block, wide margin',
      { block: 'labelled', margin: 63 },
      { name: NAME, address: ADDRESS, contact: 'A. Contact', email: CUSTOMER.email, phone: CUSTOMER.phone, gstin: GSTIN },
    ],
    [
      'the labelled block, narrow margin',
      { block: 'labelled', margin: 18 },
      { name: NAME, address: ADDRESS, contact: 'A. Contact', email: CUSTOMER.email, phone: CUSTOMER.phone, gstin: GSTIN },
    ],
    ['contact person and GSTIN only', { block: 'default' }, { name: NAME, address: ADDRESS, contact: 'A. Contact', gstin: GSTIN }],
  ])('reads %s', async (_label, options, expected) => {
    expect(await customerOf(options)).toEqual({ name: '', address: '', gstin: '', contact: '', email: '', phone: '', ...expected });
  });

  it('never reads the issuer block at the top right of the page', async () => {
    for (const margin of [63, 18]) {
      for (const block of ['basic', 'labelled']) {
        const customer = await customerOf({ margin, block, issuer: true });
        const text = JSON.stringify(customer);
        expect(text).not.toContain(ISSUER.phone);
        expect(text).not.toContain(ISSUER.email);
        expect(text).not.toContain(ISSUER.gstin);
        expect(text).not.toContain('Example Road');
      }
    }
    // the issuer's GSTIN is not taken for the customer's when the block has none
    expect((await customerOf({ block: 'basic' })).gstin).toBe('');
  });

  it('reads the same block with the line reader, so a project gets one set of details', async () => {
    const { extraction } = readPi(await pagesOf(makePi({ block: 'labelled', margin: 18 })));
    expect(extraction.customer).toMatchObject({ name: NAME, email: CUSTOMER.email, phone: CUSTOMER.phone });
  });

  it('keeps a phone number only when it has enough digits to be one', async () => {
    const short = makePdf([
      [
        { x: 63, y: 678, text: 'Bill To,' },
        { x: 63, y: 665, text: 'M/S XXXXXX Limited' },
        { x: 63, y: 652, text: 'Contact Number: 123' },
        { x: 391, y: 645, text: 'Date : 5th March, 2026' },
        { x: 63, y: 500, text: 'A page with some more words so that it is not taken for a scan.' },
      ],
    ]);
    expect(readCustomer(await pagesOf(short))).toMatchObject({ name: NAME, phone: '' });
  });

  it('finds nothing in a PI with no Bill To block, or in a scan', async () => {
    expect(await customerOf({ block: 'none' })).toBeNull();
    expect(readCustomer(await pagesOf(makePdf([[]])))).toBeNull();
    expect(readCustomer([])).toBeNull();
  });
});
