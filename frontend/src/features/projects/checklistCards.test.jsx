import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { useNavigate } from 'react-router-dom';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const done = { state: 'complete', completedByName: 'Ravi', completedAt: 0 };

/*
  Made in another order than the Admin's page shows the modules, so the cards have to follow the positions the server
  sends. The order lines are in a third order, which must make no difference.
*/
async function setup({ assigned = true } = {}) {
  const api = makeApi({ users: [ACCOUNT] });
  api.server.me = ACCOUNT;
  const project = await api.createProject({ customer: { name: 'Lantern Works' }, entryPath: 'new_infra', actor: ADMIN });
  if (assigned) api.assign(project.id, ENGINEER.id);
  const add = (moduleType, status, steps, modulePosition) => {
    const made = api.addChecklist(project.id, { status, moduleType, moduleRef: `m-${moduleType}`, modulePosition });
    steps.forEach(([title, more]) => api.addStep(project.id, { checklistId: made.id, title, ...more }));
    return made;
  };
  const nas = add('nas', 'published', [['Fit the drives'], ['Create the share']], 1);
  const firewall = add('firewall', 'published', [['Power on the firewall', done], ['Set the rules']], 0);
  const server = add('server', 'published', [['Rack the server', done]], 2);
  const draft = add('domain_controller', 'draft', [['Secret draft step']], 3);
  const line = (number, module) => ({ id: `l${number}`, number, description: `Item ${number}`, module, kind: 'product', pairing: null });
  api.server.lines[project.id] = [line(1, 'nas'), line(2, 'server'), line(3, 'firewall'), line(4, 'domain_controller')];
  return { api, project, nas, firewall, server, draft, base: `/projects/${project.id}/checklist` };
}

/* the browser's Back button, for a router that lives in memory */
function BrowserBack() {
  const nav = useNavigate();
  return (
    <button type="button" onClick={() => nav(-1)}>
      Browser back
    </button>
  );
}

const open = (ctx, path = ctx.base) =>
  renderApp(
    <>
      <App />
      <BrowserBack />
    </>,
    { path, api: ctx.api, actor: ENGINEER, session: SESSION },
  );
const cards = async () => within(await screen.findByRole('list', { name: 'Checklists' })).getAllByRole('link');

describe('the engineer checklist cards', () => {
  it('lists published checklists only, in the order of the Admin page, with counts and a status', async () => {
    const ctx = await setup();
    open(ctx);
    const links = await cards();
    expect(links.map((l) => l.textContent)).toEqual([
      'Firewall1 of 2 steps doneReview: 0 of 2 approved, 1 waiting, 0 sent backIn progress',
      'NAS0 of 2 steps doneNot started',
      'Server1 of 1 steps doneReview: 0 of 1 approved, 1 waiting, 0 sent backDone',
    ]);
    expect(links[0]).toHaveAttribute('href', `${ctx.base}/${ctx.firewall.id}`);
    expect(screen.queryByText(/Domain controller|Secret draft step|Set the rules/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add a step' })).not.toBeInTheDocument();
  });

  it('says Approved only when every step is, and puts sent-back work first', async () => {
    const ctx = await setup();
    const [, , power, rules, rack] = ctx.api.server.steps[ctx.project.id];
    await ctx.api.approveStep(ctx.project.id, rack.id, 1);
    await ctx.api.approveStep(ctx.project.id, power.id, 1);
    Object.assign(rules, { state: 'complete' });
    await ctx.api.rejectStep(ctx.project.id, rules.id, 1, 'Wrong rule');
    open(ctx);
    const status = (await cards()).map((l) => l.querySelector('.badge').textContent);
    expect(status).toEqual(['1 sent back', 'Not started', 'Approved']);
  });

  it('names two modules of one type by their order lines, in the order of the Admin page', async () => {
    const ctx = await setup();
    // generated in the opposite order to the one the Admin's page shows them in
    for (const [title, modulePosition] of [
      ['Backup server', 5],
      ['File server', 4],
    ]) {
      const made = ctx.api.addChecklist(ctx.project.id, {
        status: 'published',
        moduleType: 'server',
        moduleRef: `m-${modulePosition}`,
        modulePosition,
        lineTitle: title,
      });
      ctx.api.addStep(ctx.project.id, { checklistId: made.id, title: `Rack the ${title}` });
    }
    open(ctx);
    const names = (await cards()).map((l) => l.querySelector('b').textContent);
    expect(names).toEqual(['Firewall', 'NAS', 'Server', 'Server: File server', 'Server: Backup server']);
  });

  it('puts a checklist of no current module last, named as on the Admin page', async () => {
    const ctx = await setup();
    const gone = ctx.api.server.checklists[ctx.project.id].find((c) => c.id === ctx.nas.id);
    gone.modulePosition = null;
    open(ctx);
    const names = (await cards()).map((l) => l.querySelector('b').textContent);
    expect(names).toEqual(['Firewall', 'Server', 'NAS (no longer in the order)']);
  });

  it('counts a step awaiting evidence as started', async () => {
    const ctx = await setup();
    ctx.api.server.steps[ctx.project.id].find((s) => s.title === 'Fit the drives').state = 'awaiting_evidence';
    open(ctx);
    expect((await cards())[1]).toHaveTextContent('In progress');
  });

  it('opens one checklist from its card, and goes back by the link or the Back button', async () => {
    const ctx = await setup();
    open(ctx);
    fireEvent.click((await cards())[0]);
    expect(await screen.findByRole('region', { name: 'Firewall' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'NAS' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: /^Checklist/ })).toHaveAttribute('aria-current', 'page');

    fireEvent.click(screen.getByRole('link', { name: 'All checklists' }));
    fireEvent.click((await cards())[1]);
    expect(await screen.findByRole('region', { name: 'NAS' })).toBeInTheDocument();
    // two steps back: the list, then the first checklist
    fireEvent.click(screen.getByRole('button', { name: 'Browser back' }));
    expect(await cards()).toHaveLength(3);
    fireEvent.click(screen.getByRole('button', { name: 'Browser back' }));
    expect(await screen.findByRole('region', { name: 'Firewall' })).toBeInTheDocument();
  });

  it('stays on a checklist when its address is opened afresh, as after a refresh', async () => {
    const ctx = await setup();
    open(ctx, `${ctx.base}/${ctx.nas.id}`);
    expect(await screen.findByRole('region', { name: 'NAS' })).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Checklists' })).not.toBeInTheDocument();
  });

  it.each([
    ['a draft', (ctx) => ctx.draft.id],
    ['an unknown id', () => 'no-such-checklist'],
  ])('shows not found for %s, with the way back and nothing of the checklist', async (_, idOf) => {
    const ctx = await setup();
    open(ctx, `${ctx.base}/${idOf(ctx)}`);
    expect(await screen.findByText('This checklist could not be opened')).toBeInTheDocument();
    expect(screen.queryByText('Secret draft step')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add a step' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', { name: 'All checklists' }));
    expect(await cards()).toHaveLength(3);
  });

  it('shows no access for a checklist of a project the engineer was never on', async () => {
    const ctx = await setup({ assigned: false });
    // the server refuses the project to anyone never on it; the stand-in server has to be told to
    ctx.api.getWork = async () => {
      throw new Error('Project not found.');
    };
    open(ctx, `${ctx.base}/${ctx.nas.id}`);
    expect(await screen.findByText('This project could not be opened')).toBeInTheDocument();
    expect(screen.queryByText('Fit the drives')).not.toBeInTheDocument();
  });

  it('opens the checklist that holds the next step from the Continue address', async () => {
    const ctx = await setup();
    open(ctx, `${ctx.base}/next`);
    // the server takes the next step from the oldest unfinished checklist, whatever the order of the cards
    expect(await screen.findByRole('region', { name: 'NAS' })).toBeInTheDocument();
  });

  it('keeps the empty message when nothing is published', async () => {
    const ctx = await setup();
    ctx.api.server.checklists[ctx.project.id].forEach((c) => (c.status = 'draft'));
    open(ctx);
    expect(await screen.findByText('No checklist yet. It appears here once your Admin publishes it.')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Checklists' })).not.toBeInTheDocument();
  });

  it('leads from a notification to the cards of its project', async () => {
    const ctx = await setup();
    ctx.api.server.notifications = [
      { id: 'n1', userId: ENGINEER.id, projectId: ctx.project.id, message: 'Checklist for NAS is ready', createdAt: 0, read: false },
    ];
    open(ctx, '/my-work');
    fireEvent.click(await screen.findByRole('button', { name: /^Alerts/ }));
    fireEvent.click(within(screen.getByRole('region', { name: 'Alerts' })).getByRole('button', { name: /NAS is ready/ }));
    await waitFor(async () => expect(await cards()).toHaveLength(3));
  });
});
