import { describe, expect, it } from 'vitest';
import { greetingFor, projectsPerMonth, summarise } from './dashboard';

const NOW = new Date(2026, 11, 16, 10).getTime();
const at = (month, day = 5) => new Date(2026, month, day).getTime();
const snapshot = (id, { status, createdAt = NOW, lastActivityAt = createdAt, documents = [] } = {}) => ({
  project: { id, number: `PRJ-${id}`, status, createdAt },
  customer: { name: `Customer ${id}` },
  documents,
  lastActivityAt,
  tracker: [{ id: 'trigger', name: 'Order received', state: 'todo' }],
});

describe('dashboard figures', () => {
  const snapshots = [
    snapshot('1', { status: 'in_progress', lastActivityAt: at(11, 2) }),
    snapshot('2', { status: 'on_hold', createdAt: at(10), documents: [{ type: 'pi', pendingDuplicate: true }] }),
    snapshot('3', { status: 'closed', createdAt: at(8), lastActivityAt: at(11, 9) }),
    snapshot('4', { status: 'cancelled', createdAt: at(0) }),
  ];
  const engineers = [
    { id: 'e1', name: 'Ravi Kumar' },
    { id: 'e2', name: 'Meena' },
  ];
  const assignments = [
    { projectId: '1', engineerId: 'e1', name: 'Ravi Kumar' },
    { projectId: '3', engineerId: 'e1', name: 'Ravi Kumar' },
  ];
  const data = summarise({ snapshots, customers: [{}, {}], assignments, engineers, now: NOW });

  it('counts projects, customers and statuses', () => {
    expect([data.total, data.inProgress, data.customers]).toEqual([4, 1, 2]);
    expect(data.statuses.map((s) => s.value)).toEqual([1, 1, 1, 1]);
  });

  it('lists only open projects that need attention, with why', () => {
    expect(data.attention.map((r) => [r.number, r.reasons])).toEqual([['PRJ-2', ['Repeated PI waiting', 'No engineer assigned']]]);
  });

  it('orders recent projects by last activity and keeps their engineers', () => {
    expect(data.recent.map((r) => r.number)).toEqual(['PRJ-3', 'PRJ-1', 'PRJ-2', 'PRJ-4']);
    expect(data.recent[0].engineers.map((e) => e.name)).toEqual(['Ravi Kumar']);
  });

  it('gives each engineer their active and done projects', () => {
    expect(data.load.map((e) => [e.name, e.active, e.done])).toEqual([
      ['Ravi Kumar', 1, 1],
      ['Meena', 0, 0],
    ]);
  });

  it('sorts the engineers by active projects, highest first, then by done projects, then by name', () => {
    const team = ['Engineer 10', 'Engineer 2', 'Engineer 1', 'Zoe'].map((name, i) => ({ id: `x${i}`, name }));
    const rows = [
      { projectId: '1', engineerId: 'x0' },
      { projectId: '3', engineerId: 'x0' },
      { projectId: '1', engineerId: 'x3' },
      { projectId: '3', engineerId: 'x1' },
    ];
    const sorted = summarise({ snapshots, customers: [], assignments: rows, engineers: team, now: NOW }).load;
    expect(sorted.map((e) => [e.name, e.active, e.done])).toEqual([
      ['Engineer 10', 1, 1],
      ['Zoe', 1, 0],
      ['Engineer 2', 0, 1],
      ['Engineer 1', 0, 0],
    ]);
  });

  it('counts the last six months and marks the current one', () => {
    const months = projectsPerMonth(snapshots, NOW);
    expect(months.map((m) => [m.label, m.count])).toEqual([
      ['Jul', 0],
      ['Aug', 0],
      ['Sep', 1],
      ['Oct', 0],
      ['Nov', 1],
      ['Dec', 1],
    ]);
    expect(months.filter((m) => m.current).map((m) => m.label)).toEqual(['Dec']);
  });

  it('greets by the time of day', () => {
    expect([greetingFor(9), greetingFor(13), greetingFor(19)]).toEqual(['Good morning', 'Good afternoon', 'Good evening']);
  });
});
