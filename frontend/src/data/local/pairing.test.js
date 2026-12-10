import { beforeEach, describe, expect, it } from 'vitest';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from './localApi';
import { createMemoryStorage } from './storage';

/* Invented customer and lines shaped like a real order; no client data */
const admin = { role: 'admin', name: 'Asha' };
const because = 'Checked against the order';
const SWITCH = 'Cisco Catalyst 24 port switch';
const SERVER = 'Dell PowerEdge server with 2x Xeon CPU, 64 GB RAM, 4x 1.2 TB SAS disks';
const LICENCE = 'Windows Server 2022 Standard 16 Core License OEM Pack';
const SETUP =
  'Windows Server setup, Installation, Configuration along with Active Directory Domain Setup, User creation, ' +
  'User Profile configuration, Group Policy defining and one-year tech support';

let api;
beforeEach(() => {
  let clock = Date.UTC(2026, 11, 7, 6);
  api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }), now: () => (clock += 1000) });
});

async function orderWith(titles, quantities = []) {
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: admin });
  const file = new File(['invented order'], 'order.pdf', { type: 'application/pdf' });
  const { document } = await api.addDocument({ projectId: project.id, type: 'pi', file, actor: admin });
  await api.saveDocumentDetails(document.id, {
    header: { number: 'PI/TEST/1', date: '2026-12-01', billTo: {} },
    lines: titles.map((title, i) => ({ no: i + 1, title, qty: quantities[i] ?? 1, scopeItems: [] })),
    actor: admin,
  });
  return project;
}
const linesOf = async (project) => [...(await api.getProject(project.id)).lines].sort((a, b) => a.no - b.no);
const line = async (project, no) => (await linesOf(project)).find((l) => l.no === no);
const confirm = async (project) => {
  await api.confirmIntake(project.id, { actor: admin });
  await api.confirmClassification(project.id, { actor: admin });
  return (await api.getProject(project.id)).modules;
};

describe('pairing Windows Server lines to their server', () => {
  it('turns the example order into one Switch module and one Server module', async () => {
    const project = await orderWith([SWITCH, SERVER, LICENCE, SETUP]);
    const [, server, licence, setup] = await linesOf(project);
    expect([licence.pairedToLineId, setup.pairedToLineId]).toEqual([server.id, server.id]);

    const modules = await confirm(project);
    expect(modules.map((m) => m.moduleType).sort()).toEqual(['network_switch', 'server']);
    const serverModule = modules.find((m) => m.moduleType === 'server');
    expect(serverModule).toMatchObject({ productLineId: server.id, serviceLineIds: [setup.id], pairedLineIds: [licence.id] });
  });

  it('gives each server its own module, with its own licence', async () => {
    const project = await orderWith([SERVER, LICENCE, SERVER, LICENCE]);
    const [first, firstLicence, second, secondLicence] = await linesOf(project);
    const modules = (await confirm(project)).filter((m) => m.moduleType === 'server');
    expect(modules.map((m) => [m.productLineId, m.pairedLineIds])).toEqual(
      expect.arrayContaining([
        [first.id, [firstLicence.id]],
        [second.id, [secondLicence.id]],
      ]),
    );
    expect(modules).toHaveLength(2);
  });

  it('leaves a licence with no server as today: a module of its own', async () => {
    const project = await orderWith([SWITCH, LICENCE]);
    expect((await line(project, 2)).pairedToLineId).toBeNull();
    expect((await confirm(project)).map((m) => m.moduleType).sort()).toEqual(['network_switch', 'server']);
  });

  it('keeps a pairing set by a person when the rules run again', async () => {
    const project = await orderWith([SERVER, SERVER, LICENCE]);
    const [first, second, licence] = await linesOf(project);
    expect(licence.pairedToLineId).toBe(second.id); // the rule: the nearest server above
    await api.updateLine(licence.id, { pairedToLineId: first.id }, { actor: admin, reason: because });
    await api.rerunRules(project.id, { actor: admin });
    expect(await line(project, 3)).toMatchObject({ pairedToLineId: first.id, pairingSource: 'manual', pairCheck: false });
  });

  it('lets a person pair or unpair any line, also a product, and never to itself or in a circle', async () => {
    const project = await orderWith([SWITCH, SERVER, 'Sophos XGS 2100 firewall']);
    const [sw, server, firewall] = await linesOf(project);
    await api.updateLine(firewall.id, { pairedToLineId: server.id }, { actor: admin, reason: because });
    expect(await line(project, 3)).toMatchObject({
      kind: 'product',
      pairedToLineId: server.id,
      moduleType: 'server',
      pairingSource: 'manual',
    });
    await expect(api.updateLine(sw.id, { pairedToLineId: sw.id }, { actor: admin, reason: because })).rejects.toThrow('itself');
    await expect(api.updateLine(server.id, { pairedToLineId: firewall.id }, { actor: admin, reason: because })).rejects.toThrow(
      'paired back',
    );
    await api.updateLine(firewall.id, { pairedToLineId: null }, { actor: admin, reason: because });
    expect(await line(project, 3)).toMatchObject({ pairedToLineId: null, pairingSource: 'manual' });
  });

  it('changes no pairing once modules exist: the classification must be reopened first', async () => {
    const project = await orderWith([SERVER, SERVER, LICENCE]);
    const [first, , licence] = await linesOf(project);
    const before = await confirm(project);
    await expect(api.updateLine(licence.id, { pairedToLineId: first.id }, { actor: admin, reason: because })).rejects.toThrow(
      'Classification is confirmed',
    );
    await expect(api.rerunRules(project.id, { actor: admin })).rejects.toThrow('Classification is confirmed');
    expect((await api.getProject(project.id)).modules.map((m) => m.id)).toEqual(before.map((m) => m.id));
  });
});

describe('an order with a tower server, a Windows setup and endpoint protection', () => {
  const TOWER = 'Lenovo ST50 v2 Tower Server Genuine';
  const WINDOWS_SETUP =
    'Microsoft Windows Setup Installation, Configuration along with Domain Setup, User creation, User Profile ' +
    'configuration, Group Policy defining and One year tech support maintenance charges';
  const EPS_CLIENT = 'Sophos Intercept X Advanced with XDR for Client 1 Year';
  const EPS_SERVER = 'Sophos Intercept X Advanced with XDR for Server for 1 Year';

  it('makes one Server module, with the protection for the server, and one Endpoint protection module', async () => {
    const project = await orderWith([TOWER, WINDOWS_SETUP, EPS_CLIENT, EPS_SERVER], [1, 1, 9, 1]);
    const [server, setup, client, forServer] = await linesOf(project);
    const modules = await confirm(project);
    expect(modules).toHaveLength(2);
    expect(forServer.pairedToLineId).toBe(server.id);
    expect(modules.find((m) => m.moduleType === 'server')).toMatchObject({
      productLineId: server.id,
      serviceLineIds: [setup.id],
      pairedLineIds: [forServer.id],
    });
    expect(modules.find((m) => m.moduleType === 'eps')).toMatchObject({ productLineId: client.id, pairedLineIds: [] });
  });

  it('keeps protection for a server in Endpoint protection when there is no server line', async () => {
    const project = await orderWith([EPS_SERVER]);
    expect(await line(project, 1)).toMatchObject({ moduleType: 'eps', pairedToLineId: null });
    expect((await confirm(project)).map((m) => m.moduleType)).toEqual(['eps']);
  });

  it('joins two client lines into one Endpoint protection module', async () => {
    const project = await orderWith([EPS_CLIENT, EPS_CLIENT]);
    const modules = await confirm(project);
    expect(modules.map((m) => m.moduleType)).toEqual(['eps']);
    expect(modules[0].pairedLineIds).toHaveLength(1);
  });

  it('keeps a person pairing the protection for a server with the client line', async () => {
    const project = await orderWith([TOWER, EPS_CLIENT, EPS_SERVER]);
    const [, client, forServer] = await linesOf(project);
    await api.updateLine(forServer.id, { pairedToLineId: client.id }, { actor: admin, reason: because });
    await api.rerunRules(project.id, { actor: admin });
    expect(await line(project, 3)).toMatchObject({ pairedToLineId: client.id, moduleType: 'eps', pairingSource: 'manual' });
  });

  it('keeps the pairings a person set when the rules run again', async () => {
    const project = await orderWith([TOWER, TOWER, WINDOWS_SETUP, EPS_CLIENT, EPS_SERVER]);
    const [first, , setup, , forServer] = await linesOf(project);
    await api.updateLine(setup.id, { pairedToLineId: first.id }, { actor: admin, reason: because });
    await api.updateLine(forServer.id, { pairedToLineId: null }, { actor: admin, reason: because });
    await api.rerunRules(project.id, { actor: admin });
    expect(await line(project, 3)).toMatchObject({ pairedToLineId: first.id, pairingSource: 'manual' });
    expect(await line(project, 5)).toMatchObject({ pairedToLineId: null, pairingSource: 'manual' });
  });
});
