import { beforeAll, describe, expect, it } from 'vitest';
import { createFixtures } from '@/data/fixtures';
import { makePi } from '@/test/makePi';
import { createLocalApi } from './localApi';
import { createMemoryStorage } from './storage';

/* Generated PDFs with invented data (customer XXXXXX): the firewall lines of an order, read, classified and made into modules */
const admin = { role: 'admin', name: 'Asha' };

beforeAll(() => {
  globalThis.DOMMatrix ??= class {};
});

const row = (...text) => ({ qty: 1, text });
const FORTI = row('FortiGate FG-100X appliance with 3 year subscription');
const FORTI_LICENCE = row('FortiGuard unified protection 3 year licence');
const FORTI_SETUP = row(
  'Fortinet One Time Setup Installation Configuration Charges:',
  '• Network Firewall Configuration',
  '• SSL VPN Configuration for remote users',
);
const FORTI_SUPPORT = row('Fortinet One Year Support Charges');
// no bullet signs, and a name that ends at the colon: the bullets read as the specification, as the reader has always done
const SOPHOS = row('Sophos XGS 100 appliance with 3 years Xtreme Protection');
const SOPHOS_SETUP = row(
  'Sophos One Time Setup Installation Configuration Charges:',
  'Network Firewall Configuration',
  'Content Filtering Policies',
);

async function classified(rows) {
  let clock = Date.UTC(2026, 11, 16, 6);
  const api = createLocalApi({
    storage: createMemoryStorage(),
    fixtures: createFixtures({ allowPrivate: false }),
    now: () => (clock += 1000),
  });
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, actor: admin });
  const file = new File([makePi({ pages: [rows] })], 'order.pdf', { type: 'application/pdf' });
  await api.addDocument({ projectId: project.id, type: 'pi', file, actor: admin });
  await api.confirmIntake(project.id, { actor: admin });
  await api.confirmClassification(project.id, { actor: admin });
  const snapshot = await api.getProject(project.id);
  return { ...snapshot, lines: [...snapshot.lines].sort((a, b) => a.no - b.no) };
}
const firewalls = (modules) => modules.filter((m) => m.moduleType === 'firewall');

describe('a firewall order read from a PDF', () => {
  it('makes one module of the hardware, its licence, its setup and its support', async () => {
    const { lines, modules, entitlements } = await classified([FORTI, FORTI_LICENCE, FORTI_SETUP, FORTI_SUPPORT]);
    const found = firewalls(modules);
    expect(found).toHaveLength(1);
    expect(found[0]).toMatchObject({
      productLineId: lines[0].id,
      pairedLineIds: [lines[1].id],
      serviceLineIds: [lines[2].id, lines[3].id],
    });
    expect(found[0].scopeItems).toEqual(lines[2].scopeItems); // the setup bullets only: support gives no checklist scope
    expect(found[0].scopeItems.join(' ')).toMatch(/SSL VPN/);
    expect(entitlements.filter((e) => e.moduleId === found[0].id)).toMatchObject([{ lineId: lines[3].id, scopeItems: [] }]);
  });

  it('takes a setup line whose name has no module word as a firewall line from its bullets', async () => {
    const { lines, modules } = await classified([SOPHOS, SOPHOS_SETUP]);
    expect(lines[1].title).not.toMatch(/firewall/i);
    expect(lines[1].scopeItems.join(' ')).toMatch(/Firewall/);
    expect(lines.map((l) => l.moduleType)).toEqual(['firewall', 'firewall']);
    expect(firewalls(modules)).toMatchObject([{ productLineId: lines[0].id, serviceLineIds: [lines[1].id] }]);
  });

  it('makes a module for each firewall, each with its own lines', async () => {
    const { lines, modules } = await classified([SOPHOS, SOPHOS_SETUP, FORTI, FORTI_SETUP, FORTI_SUPPORT]);
    expect(firewalls(modules).map((m) => [m.productLineId, m.serviceLineIds])).toEqual([
      [lines[0].id, [lines[1].id]],
      [lines[2].id, [lines[3].id, lines[4].id]],
    ]);
    expect(lines.some((l) => l.pairCheck)).toBe(false);
  });

  it('pairs the lines of two firewalls listed first to the nearer one and asks to check them', async () => {
    const { lines, modules } = await classified([SOPHOS, SOPHOS, SOPHOS_SETUP, SOPHOS_SETUP]);
    expect(lines.filter((l) => l.pairCheck).map((l) => l.no)).toEqual([3, 4]);
    expect(firewalls(modules).map((m) => m.serviceLineIds.length)).toEqual([0, 2]);
  });
});
