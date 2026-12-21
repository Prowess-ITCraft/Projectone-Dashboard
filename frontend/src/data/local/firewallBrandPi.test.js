import { beforeAll, describe, expect, it } from 'vitest';
import { createFixtures } from '@/data/fixtures';
import { makePi } from '@/test/makePi';
import { createLocalApi } from './localApi';
import { createMemoryStorage } from './storage';

/*
  Generated PDFs with invented data (customer XXXXXX). The server chooses a firewall's checklist by brand from the
  module as this app saves it: the module type, its main product line and the lines paired to it. These tests read
  orders of each kind and check that the saved modules have the shape the server reads.
*/
const admin = { role: 'admin', name: 'Asha' };

beforeAll(() => {
  globalThis.DOMMatrix ??= class {};
});

const row = (...text) => ({ qty: 1, text });
const FORTI = row('FortiGate FG-XQ40 appliance with 1 year protection');
const FORTI_SETUP = row('Fortinet One Time Setup Installation Configuration Charges:', '• Network Firewall Configuration');
const FORTI_SUPPORT = row('Fortinet One Year Support Charges');
const SOPHOS = row('Sophos XGS-77 appliance with 3 years Xtreme Protection');
const SOPHOS_SETUP = row('Sophos One Time Setup Installation Configuration Charges:', '• Network Firewall Configuration');
const SOPHOS_SUPPORT = row('Sophos One Year Support Charges for VPN Firewall');
const UNKNOWN = row('Zentrix ZX-9 firewall router appliance');
const UNKNOWN_SETUP = row('Zentrix One Time Setup Installation Configuration Charges:', '• Network Firewall Configuration');
const NAS = row('QNAP TS-XQ44 4-bay NAS with 16TB storage');
const NAS_SETUP = row('QNAP One Time Setup Installation Configuration Charges:', '• Files and folders migration');

async function modulesOf(rows) {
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
  const { lines, modules } = await api.getProject(project.id);
  const title = (id) => lines.find((l) => l.id === id)?.title;
  // what the server reads of a module: its type, its main line, then the lines joined to it
  return modules.map((m) => ({
    type: m.moduleType,
    main: title(m.productLineId),
    joined: [...(m.serviceLineIds ?? []), ...(m.pairedLineIds ?? [])].map(title),
  }));
}

describe('the modules saved from a generated order, as the server reads them to choose a checklist', () => {
  it('a FortiGate with its Fortinet setup and support is one firewall module that names the brand', async () => {
    expect(await modulesOf([FORTI, FORTI_SETUP, FORTI_SUPPORT])).toEqual([
      {
        type: 'firewall',
        main: expect.stringMatching(/FortiGate/),
        joined: [expect.stringMatching(/Fortinet One Time Setup/), expect.stringMatching(/Fortinet One Year Support/)],
      },
    ]);
  });

  it('a Sophos with its setup and support is one firewall module that names the brand', async () => {
    expect(await modulesOf([SOPHOS, SOPHOS_SETUP, SOPHOS_SUPPORT])).toEqual([
      {
        type: 'firewall',
        main: expect.stringMatching(/Sophos XGS-77/),
        joined: [expect.stringMatching(/Sophos One Time Setup/), expect.stringMatching(/Sophos One Year Support/)],
      },
    ]);
  });

  it('a QNAP NAS with its setup is one nas module', async () => {
    expect(await modulesOf([NAS, NAS_SETUP])).toEqual([
      { type: 'nas', main: expect.stringMatching(/QNAP TS-XQ44/), joined: [expect.stringMatching(/QNAP One Time Setup/)] },
    ]);
  });

  it('a firewall of another brand is still a firewall module, with no brand word the server knows', async () => {
    const [found] = await modulesOf([UNKNOWN, UNKNOWN_SETUP]);
    expect(found.type).toBe('firewall');
    expect([found.main, ...found.joined].join(' ')).not.toMatch(/forti|sophos|\bxgs?\b/i);
  });

  it('two firewalls of different brands are two modules, each with its own lines', async () => {
    const found = await modulesOf([SOPHOS, SOPHOS_SETUP, FORTI, FORTI_SETUP, FORTI_SUPPORT]);
    expect(found.map((m) => [m.type, m.main.split(' ')[0], m.joined.length])).toEqual([
      ['firewall', 'Sophos', 1],
      ['firewall', 'FortiGate', 2],
    ]);
  });

  it('a hardware-only firewall order is a firewall module with no other line', async () => {
    expect(await modulesOf([FORTI])).toEqual([{ type: 'firewall', main: expect.stringMatching(/FortiGate/), joined: [] }]);
  });
});
