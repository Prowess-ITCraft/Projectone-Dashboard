import { statusOf } from './projects';
import { currentStage } from './stages';

/*
  The figures on the Admin's dashboard, worked out from what is already loaded: project snapshots, customers, active
  assignments and the engineers. Nothing is stored or estimated.
*/
const OPEN = ['in_progress', 'on_hold'];
const RECENT = 6;
const MONTHS = 6;

/* Why an open project needs an Admin. A checklist's "Format required" is not here: it is not part of the loaded data. */
function reasonsFor({ documents }, engineers) {
  const reasons = [];
  const waiting = documents.filter((d) => d.pendingDuplicate);
  if (waiting.length) reasons.push(waiting.some((d) => d.type === 'pi') ? 'Repeated PI waiting' : 'Repeated document waiting');
  if (!engineers.length) reasons.push('No engineer assigned');
  return reasons;
}

/* The last six calendar months, oldest first, with the number of projects created in each */
export function projectsPerMonth(snapshots, now) {
  const today = new Date(now);
  return Array.from({ length: MONTHS }, (_, i) => {
    const start = new Date(today.getFullYear(), today.getMonth() - (MONTHS - 1 - i), 1);
    const end = new Date(start.getFullYear(), start.getMonth() + 1, 1);
    return {
      start: start.getTime(),
      label: start.toLocaleDateString('en-US', { month: 'short' }),
      count: snapshots.filter((s) => s.project.createdAt >= start.getTime() && s.project.createdAt < end.getTime()).length,
      current: i === MONTHS - 1,
    };
  });
}

export function summarise({ snapshots, customers, assignments, engineers, now }) {
  const byProject = new Map();
  assignments.forEach((a) => {
    if (!byProject.has(a.projectId)) byProject.set(a.projectId, []);
    byProject.get(a.projectId).push(a);
  });
  const rows = [...snapshots]
    .sort((a, b) => b.lastActivityAt - a.lastActivityAt)
    .map((s) => ({
      id: s.project.id,
      number: s.project.number,
      customer: s.customer?.name ?? '',
      stage: currentStage(s.tracker).name,
      status: statusOf(s.project),
      engineers: byProject.get(s.project.id) ?? [],
      lastActivityAt: s.lastActivityAt,
      snapshot: s,
    }));
  const count = (status) => rows.filter((r) => r.status === status).length;
  const statusById = new Map(rows.map((r) => [r.id, r.status]));

  return {
    total: rows.length,
    inProgress: count('in_progress'),
    customers: customers.length,
    statuses: [
      { key: 'progress', label: 'In progress', value: count('in_progress') },
      { key: 'done', label: 'Completed', value: count('closed') },
      { key: 'hold', label: 'On hold', value: count('on_hold') },
      { key: 'cancelled', label: 'Cancelled', value: count('cancelled') },
    ],
    months: projectsPerMonth(snapshots, now),
    recent: rows.slice(0, RECENT),
    attention: rows
      .filter((r) => OPEN.includes(r.status))
      .map((r) => ({ id: r.id, number: r.number, customer: r.customer, reasons: reasonsFor(r.snapshot, r.engineers) }))
      .filter((r) => r.reasons.length),
    // the busiest engineer first; engineers with the same figures stay in name order
    load: engineers
      .map((e) => {
        const theirs = assignments.filter((a) => a.engineerId === e.id).map((a) => statusById.get(a.projectId));
        return {
          id: e.id,
          name: e.name,
          active: theirs.filter((s) => s === 'in_progress').length,
          done: theirs.filter((s) => s === 'closed').length,
        };
      })
      .sort((a, b) => b.active - a.active || b.done - a.done || a.name.localeCompare(b.name, 'en', { numeric: true })),
  };
}

export function greetingFor(hour) {
  if (hour < 12) return 'Good morning';
  return hour < 17 ? 'Good afternoon' : 'Good evening';
}
