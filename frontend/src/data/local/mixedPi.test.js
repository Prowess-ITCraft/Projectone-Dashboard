import { beforeAll, describe, expect, it } from 'vitest';
import { createFixtures } from '@/data/fixtures';
import { MIXED_LINES, makeMixedPi } from '@/test/makeMixedPi';
import { createLocalApi } from './localApi';
import { createMemoryStorage } from './storage';

/* A generated PDF with invented data: a server reconfiguration next to new protection, backup and firewall work */
const admin = { role: 'admin', name: 'Asha' };

beforeAll(() => {
  globalThis.DOMMatrix ??= class {};
});

async function classified(titles) {
  let clock = Date.UTC(2026, 11, 16, 6);
  const api = createLocalApi({
    storage: createMemoryStorage(),
    fixtures: createFixtures({ allowPrivate: false }),
    now: () => (clock += 1000),
  });
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, actor: admin });
  const file = new File([makeMixedPi(titles)], 'order.pdf', { type: 'application/pdf' });
  await api.addDocument({ projectId: project.id, type: 'pi', file, actor: admin });
  await api.confirmIntake(project.id, { actor: admin });
  await api.confirmClassification(project.id, { actor: admin });
  const { lines, modules } = await api.getProject(project.id);
  return { lines: [...lines].sort((a, b) => a.no - b.no), modules };
}
const moduleOf = (modules, type) => modules.filter((m) => m.moduleType === type);

describe('a mixed proforma invoice', () => {
  it('reads each line into its module', async () => {
    const { lines } = await classified();
    // line 6: the reader ends its name before the word "Firewall"; the bullets say it, so it is a firewall line
    expect(lines.map((l) => [l.no, l.kind, l.moduleType])).toEqual([
      [1, 'service', 'eps'],
      [2, 'subscription', 'eps'],
      [3, 'service', 'eps'],
      [4, 'subscription', 'hosted_dr'],
      [5, 'service', 'server'],
      [6, 'service', 'firewall'],
    ]);
  });

  it('makes a Server module from the reconfiguration service line, with no server product', async () => {
    const { lines, modules } = await classified();
    expect(modules.map((m) => m.moduleType).sort()).toEqual(['eps', 'hosted_dr', 'server']);
    const [server] = moduleOf(modules, 'server');
    expect(server).toMatchObject({ productLineId: lines[4].id, serviceLineIds: [lines[4].id], pairedLineIds: [] });
    expect(server.scopeItems).toEqual(lines[4].scopeItems);
  });

  it('adds no second Server module when a server product is on the order', async () => {
    const { lines, modules } = await classified(['XXXXXX Tower Server', MIXED_LINES[4]]);
    const found = moduleOf(modules, 'server');
    expect(found).toHaveLength(1);
    expect(found[0]).toMatchObject({ productLineId: lines[0].id, serviceLineIds: [lines[1].id] });
  });
});
