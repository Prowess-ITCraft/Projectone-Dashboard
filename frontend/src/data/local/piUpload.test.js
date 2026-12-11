import { beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { createFixtures } from '@/data/fixtures';
import { CLIENT_ROW, makePi } from '@/test/makePi';
import { makePdf } from '@/test/makePdf';
import { createLocalApi } from './localApi';
import { createMemoryStorage } from './storage';

/* Every PDF is generated here with invented data */
const admin = { role: 'admin', name: 'Asha' };

beforeAll(() => {
  globalThis.DOMMatrix ??= class {};
});

let api;
beforeEach(() => {
  let clock = Date.UTC(2026, 11, 10, 6);
  api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }), now: () => (clock += 1000) });
});

async function upload(bytes, type = 'pi') {
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: admin });
  const file = new File([bytes], 'order.pdf', { type: 'application/pdf' });
  const { document, duplicateOf } = await api.addDocument({ projectId: project.id, type, file, actor: admin });
  const snapshot = await api.getProject(project.id);
  return { project, document, duplicateOf, snapshot, lines: [...snapshot.lines].sort((a, b) => a.no - b.no) };
}

describe('uploading a proforma invoice PDF', () => {
  it('has its lines read and classified, with nothing confirmed', async () => {
    const { document, lines, snapshot } = await upload(makePi());
    expect(document).toMatchObject({
      status: 'parsed',
      number: 'TEST/PI/0001',
      date: '2026-03-05',
      poNumber: 'TEST-PO-1',
      quoteRef: 'TEST/Q/0001',
      readProblems: [],
      parser: { name: 'pi reader' },
    });
    expect(lines.map((l) => [l.no, l.qty, l.kind, l.moduleType])).toEqual([
      [1, 1, 'product', 'server'],
      [2, 1, 'service', 'server'],
      [3, 9, 'subscription', 'eps'],
      [4, 1, 'service', 'none'],
    ]);
    expect(lines[1].pairedToLineId).toBe(lines[0].id);
    expect(lines[0].scopeItems).toHaveLength(3);
    expect(snapshot.project.intake).toBeNull();
    expect(snapshot.project.classify).toBeNull();
  });

  it('stores no price, total or bank detail', async () => {
    const { document, lines } = await upload(makePi());
    expect(JSON.stringify([document, lines])).not.toMatch(/11,111|22,222|33,333|000011112222/);
  });

  it('asks for what is missing and keeps what was read', async () => {
    const { document, lines } = await upload(makePi({ number: '' }));
    expect(document).toMatchObject({ status: 'needs_manual', readProblems: ['The PI number was not found.'] });
    expect(lines).toHaveLength(4);
  });

  it.each([
    ['a scan', makePdf([[]])],
    ['a damaged file', new TextEncoder().encode('%PDF-1.4 broken')],
    ['not a PDF inside', new TextEncoder().encode('just text')],
  ])('keeps %s and asks for the lines by hand', async (_, bytes) => {
    const { document, lines } = await upload(bytes);
    expect(document).toMatchObject({
      status: 'needs_manual',
      readProblems: ['Could not read this PDF, please enter the lines by hand'],
      parser: null,
    });
    expect(document.fileId).toBeTruthy();
    expect(lines).toEqual([]);
  });

  it('notices the same PI number again, straight at upload, even in a different file', async () => {
    const first = await upload(makePi());
    const again = await upload(makePi({ pages: [[CLIENT_ROW]] }));
    expect(again.document.fileHash).not.toBe(first.document.fileHash);
    expect(again.duplicateOf?.id).toBe(first.document.id);
    expect(again.document).toMatchObject({ pendingDuplicate: true, active: false, duplicateOfId: first.document.id });
  });

  it('notices a repeated number also when something else is missing', async () => {
    const first = await upload(makePi());
    const again = await upload(makePi({ date: '' }));
    expect(again.document).toMatchObject({ status: 'needs_manual', pendingDuplicate: true, duplicateOfId: first.document.id });
  });

  it.each([
    ['the date', { date: '' }, 'The PI date was not found.'],
    ['a row number', { pages: [[CLIENT_ROW, { ...CLIENT_ROW, no: 3 }]] }, 'Row 2 missing.'],
    ['a quantity', { pages: [[{ ...CLIENT_ROW, qty: null }]] }, 'No quantity was read for line 1.'],
  ])('needs details when %s is missing', async (_, options, problem) => {
    const { document, lines } = await upload(makePi(options));
    expect(document).toMatchObject({ status: 'needs_manual', readProblems: [problem] });
    expect(lines.length).toBeGreaterThan(0);
  });

  it('does not read a purchase order', async () => {
    const { document, lines } = await upload(makePi(), 'po');
    expect(document).toMatchObject({ type: 'po', status: 'needs_manual', readProblems: [] });
    expect(lines).toEqual([]);
  });

  it('is cleared of the notes once a person saves the details', async () => {
    const { document, lines } = await upload(makePi({ number: '' }));
    const saved = await api.saveDocumentDetails(document.id, {
      header: { number: 'TEST/PI/0002', date: document.date, billTo: document.billTo },
      lines,
      actor: admin,
    });
    expect(saved.document).toMatchObject({ status: 'entered', readProblems: [] });
  });
});
