import { beforeEach, describe, expect, it } from 'vitest';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from './localApi';
import { createMemoryStorage } from './storage';

/* Invented customer and lines; no client data */
const admin = { role: 'admin', name: 'Asha' };
const because = 'Checked against the order';
const SERVER = 'XXXXXX Tower Server';
const OTHER = 'XXXXXX Widget';

let api;
beforeEach(() => {
  let clock = Date.UTC(2026, 11, 10, 6);
  api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }), now: () => (clock += 1000) });
});

async function orderWith(titles) {
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: admin });
  const file = new File(['invented order'], 'order.pdf', { type: 'application/pdf' });
  const { document } = await api.addDocument({ projectId: project.id, type: 'pi', file, actor: admin });
  await api.saveDocumentDetails(document.id, {
    header: { number: 'PI/TEST/1', date: '2026-12-01', billTo: {} },
    lines: titles.map((title, i) => ({ no: i + 1, title, qty: 1, scopeItems: [] })),
    actor: admin,
  });
  return project;
}
const linesOf = async (project) => [...(await api.getProject(project.id)).lines].sort((a, b) => a.no - b.no);
const set = (line, patch) => api.updateLine(line.id, patch, { actor: admin, reason: because });
const confirm = (project) => api.confirmClassification(project.id, { actor: admin });

describe('Confirm needs every line decided', () => {
  it('is blocked while a line is "Not set", and names the lines', async () => {
    const project = await orderWith([SERVER, OTHER, OTHER]);
    const [, second, third] = await linesOf(project);
    await set(second, { kind: 'product' });
    await set(third, { kind: 'service', moduleType: null });
    await api.confirmIntake(project.id, { actor: admin });
    await expect(confirm(project)).rejects.toThrow(
      "2 lines are not decided yet: 2, 3. Choose a module for each, or mark them 'No checklist needed'.",
    );
    const tracker = (await api.getProject(project.id)).tracker.find((s) => s.id === 'classify');
    expect(tracker.state).toBe('blocked');
  });

  it('works once each line has a module, "No checklist needed", or a pairing', async () => {
    const project = await orderWith([SERVER, OTHER, OTHER]);
    const [server, second, third] = await linesOf(project);
    await set(second, { kind: 'product', moduleType: 'none' });
    await set(third, { kind: 'product', pairedToLineId: server.id });
    await api.confirmIntake(project.id, { actor: admin });
    await confirm(project);
    const { modules } = await api.getProject(project.id);
    expect(modules).toHaveLength(1);
    expect(modules[0]).toMatchObject({ productLineId: server.id, pairedLineIds: [third.id], serviceLineIds: [] });
  });

  it('counts a paired line as decided even with no module of its own', async () => {
    const project = await orderWith([SERVER, OTHER]);
    const [server, second] = await linesOf(project);
    await set(second, { kind: 'product', pairedToLineId: server.id, moduleType: null });
    await api.confirmIntake(project.id, { actor: admin });
    await expect(confirm(project)).resolves.toBeTruthy();
  });
});

describe('"No checklist needed"', () => {
  it('creates no module, for a product or a service', async () => {
    const project = await orderWith([OTHER, OTHER]);
    const [first, second] = await linesOf(project);
    await set(first, { kind: 'product', moduleType: 'none' });
    await set(second, { kind: 'service', moduleType: 'none' });
    await api.confirmIntake(project.id, { actor: admin });
    await confirm(project);
    expect((await api.getProject(project.id)).modules).toEqual([]);
  });

  it('takes the line out of its pairing', async () => {
    const project = await orderWith([SERVER, OTHER]);
    const [server, second] = await linesOf(project);
    await set(second, { kind: 'product', pairedToLineId: server.id });
    await set(second, { moduleType: 'none' });
    expect((await linesOf(project))[1]).toMatchObject({ moduleType: 'none', pairedToLineId: null, pairingSource: 'manual' });
  });

  it('keeps the choice of a person when the rules run again', async () => {
    const project = await orderWith([SERVER]);
    const [server] = await linesOf(project);
    await set(server, { moduleType: 'none' });
    await api.rerunRules(project.id, { actor: admin });
    expect((await linesOf(project))[0]).toMatchObject({ moduleType: 'none', classificationSource: 'manual' });
  });
});

describe('services the rules cannot place', () => {
  it('marks a service with no module and no pairing "No checklist needed", so it does not block Confirm', async () => {
    const project = await orderWith([SERVER, 'XXXXXX one time visit charges setup']);
    expect((await linesOf(project))[1]).toMatchObject({ kind: 'service', moduleType: 'none', classificationSource: 'rule' });
    await api.confirmIntake(project.id, { actor: admin });
    await confirm(project);
    expect((await api.getProject(project.id)).modules.map((m) => m.moduleType)).toEqual(['server']);
  });
});

describe('an order with a rack, a UPS and a battery', () => {
  const ITEMS = [SERVER, 'XXXXXX 42U rack cabinet', 'XXXXXX UPS 6KVA', 'Exide 12V 42AH battery', 'UPS Installation Charges'];

  it('marks them "No checklist needed" by rule and makes only the server module', async () => {
    const project = await orderWith(ITEMS);
    const [, ...rest] = await linesOf(project);
    expect(rest.map((l) => [l.moduleType, l.classificationSource, l.pairedToLineId])).toEqual(Array(4).fill(['none', 'rule', null]));
    await api.confirmIntake(project.id, { actor: admin });
    await confirm(project);
    expect((await api.getProject(project.id)).modules.map((m) => m.moduleType)).toEqual(['server']);
  });

  it('keeps the choice of a person who wants a checklist after all', async () => {
    const project = await orderWith(ITEMS);
    const ups = (await linesOf(project))[2];
    await set(ups, { moduleType: 'server' });
    await api.rerunRules(project.id, { actor: admin });
    expect((await linesOf(project))[2]).toMatchObject({ moduleType: 'server', classificationSource: 'manual' });
  });
});
