import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';

const ADMIN_ACCOUNT = { id: ADMIN.id, name: ADMIN.name, email: 'admin@test.com', role: 'admin' };
const ENGINEER_ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const session = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };

async function setup(names, { notifications = [] } = {}) {
  const api = makeApi({ users: [ADMIN_ACCOUNT, ENGINEER_ACCOUNT], notifications });
  api.server.me = api.server.users[1];
  const projects = [];
  for (const name of names) projects.push(await api.createProject({ customer: { name }, entryPath: 'new_infra', actor: ADMIN }));
  return { api, projects };
}

const open = (api) => renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session });
const figure = (label) => screen.getByText(label, { selector: 'dt' }).parentElement;

describe('My work: the start page', () => {
  it('greets the engineer and shows the three numbers with their captions', async () => {
    const { api, projects } = await setup(['Alpha Ltd', 'Beta Ltd', 'Gamma Ltd'], {
      notifications: [
        {
          id: 'n1',
          title: 'Project assigned to you',
          message: 'Project assigned to you: PRJ-1, Alpha Ltd',
          projectId: 'p1',
          createdAt: 1000,
        },
        { id: 'n2', title: 'Newer alert', message: 'Newer alert: PRJ-2, Beta Ltd', projectId: 'p2', createdAt: 2000 },
        { id: 'n3', message: 'Already read', read: true, createdAt: 3000 },
      ],
    });
    const [alpha, beta, past] = projects;
    api.assign(alpha.id, ENGINEER.id, 1);
    api.assign(beta.id, ENGINEER.id, 2);
    api.assign(past.id, ENGINEER.id, 3);
    api.server.statuses[past.id] = 'closed'; // a past project is in neither count
    api.addStep(alpha.id, { state: 'complete' });
    api.addStep(alpha.id, {});
    api.addStep(alpha.id, {});
    api.addStep(alpha.id, { applies: false }); // a hidden step is not counted
    api.addStep(beta.id, {});
    api.addStep(beta.id, {});
    api.addStep(past.id, {});
    open(api);

    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening), Ravi$/ })).toBeInTheDocument();
    const active = figure('Active projects');
    expect(active).toHaveTextContent('2');
    expect(active).toHaveTextContent('Assigned to you');
    const left = figure('Steps left');
    expect(left.querySelector('dd.num')).toHaveTextContent('4');
    expect(left).toHaveTextContent('1 of 5 done on your projects');
    const alerts = figure('New alerts');
    expect(alerts.querySelector('dd.num')).toHaveTextContent('2');
    expect(alerts.querySelector('dd.num')).toHaveClass('accent'); // the accent colour comes from the theme token in the stylesheet
    expect(alerts).toHaveTextContent('Newer alert'); // the latest unread alert
  });

  it('continues the project worked on most recently, with its next step', async () => {
    const { api, projects } = await setup(['Alpha Ltd', 'Beta Ltd']);
    const [alpha, beta] = projects;
    api.assign(alpha.id, ENGINEER.id, 1);
    api.assign(beta.id, ENGINEER.id, 2); // assigned later, but not worked on
    api.addStep(alpha.id, { title: 'Rack the server', state: 'complete', workedAt: 5000, moduleType: 'server', workType: 'existing' });
    api.addStep(alpha.id, { title: 'Cable the server', evidenceHint: 'photo of the cabling', moduleType: 'server' });
    api.addStep(alpha.id, { title: 'Label the cables' });
    api.addStep(beta.id, { title: 'Unpack' });
    open(api);

    const card = await screen.findByRole('region', { name: 'Continue where you left off' });
    expect(within(card).getByText(alpha.number)).toBeInTheDocument();
    expect(card).toHaveTextContent('Alpha Ltd · Server');
    expect(card).not.toHaveTextContent('Reconfiguration');
    expect(card).toHaveTextContent('1 of 3 steps complete');
    expect(card).toHaveTextContent('33%');
    expect(within(card).getByRole('progressbar', { name: `Progress of ${alpha.number}` })).toHaveAttribute('aria-valuenow', '33');
    expect(card).toHaveTextContent('2 · Cable the server');
    expect(card).toHaveTextContent('Evidence: photo of the cabling');
    expect(within(card).getByRole('link', { name: /Continue/ })).toHaveAttribute('href', `/projects/${alpha.id}/checklist/next`);
  });

  it('falls back to the most recently assigned project when none has been worked on', async () => {
    const { api, projects } = await setup(['Alpha Ltd', 'Beta Ltd']);
    const [alpha, beta] = projects;
    api.assign(alpha.id, ENGINEER.id, 1);
    api.assign(beta.id, ENGINEER.id, 2);
    api.addStep(alpha.id, { title: 'First of Alpha' });
    api.addStep(beta.id, { title: 'First of Beta' });
    open(api);
    const card = await screen.findByRole('region', { name: 'Continue where you left off' });
    expect(card).toHaveTextContent(beta.number);
    expect(card).toHaveTextContent('1 · First of Beta');
    expect(within(card).getByRole('link', { name: /Continue/ })).toHaveAttribute('href', `/projects/${beta.id}/checklist/next`);
  });

  it('lists the active projects as whole-row links under it', async () => {
    const { api, projects } = await setup(['Alpha Ltd']);
    api.assign(projects[0].id, ENGINEER.id, Date.UTC(2026, 10, 15));
    api.addStep(projects[0].id, { state: 'complete' });
    api.addStep(projects[0].id, {});
    open(api);
    const list = await screen.findByRole('list', { name: 'Active projects' });
    const row = within(list).getByRole('link');
    expect(row).toHaveAttribute('href', `/projects/${projects[0].id}`);
    expect(row).toHaveTextContent('1 of 2 steps complete');
    expect(row).toHaveTextContent(/Assigned 15 Nov/);
    expect(within(row).getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50');
  });

  it('shows an empty state for no projects, no alerts and no past projects', async () => {
    const { api } = await setup([]);
    open(api);
    expect(await screen.findByText(/Nothing is assigned to you yet/)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Continue where you left off' })).not.toBeInTheDocument();
    const alerts = screen.getByRole('heading', { name: 'Alerts' }).closest('section');
    expect(within(alerts).getByText('No new alerts.')).toBeInTheDocument();
    expect(within(alerts).queryByRole('button', { name: 'Mark all as read' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Past projects' })).not.toBeInTheDocument();
    expect(figure('Active projects')).toHaveTextContent('0');
    expect(figure('Steps left')).toHaveTextContent('0 of 0 done');
    expect(figure('New alerts')).toHaveTextContent('No new alerts');
  });

  it('marks every alert as read from the Alerts card', async () => {
    const { api } = await setup([], {
      notifications: [{ id: 'n1', title: 'Project assigned to you', message: 'Project assigned to you: PRJ-1, Alpha Ltd', createdAt: 1 }],
    });
    open(api);
    const alerts = (await screen.findByRole('heading', { name: 'Alerts' })).closest('section');
    expect(within(alerts).getByText('Project assigned to you')).toBeInTheDocument();
    expect(within(alerts).getByText('PRJ-1, Alpha Ltd')).toBeInTheDocument();
    fireEvent.click(within(alerts).getByRole('button', { name: 'Mark all as read' }));
    await waitFor(() => expect(within(alerts).getByText('No new alerts.')).toBeInTheDocument());
    expect(api.server.notifications.every((n) => n.read)).toBe(true);
  });

  it('keeps past projects view only: not continued, not counted, and opened read-only', async () => {
    const { api, projects } = await setup(['Alpha Ltd', 'Beta Ltd']);
    const [handed, closed] = projects;
    api.assign(handed.id, ENGINEER.id, 1);
    api.server.handedOver.add(handed.id);
    api.assign(closed.id, ENGINEER.id, 2);
    api.server.statuses[closed.id] = 'closed';
    api.addStep(closed.id, { title: 'Done long ago', state: 'complete', workedAt: 9000 });
    open(api);

    const card = (await screen.findByRole('heading', { name: 'Past projects' })).closest('section');
    expect(within(card).getByText('You can open these to view, not change.')).toBeInTheDocument();
    const list = within(card).getByRole('list', { name: 'Past projects' });
    const rows = within(list).getAllByRole('link');
    expect(rows).toHaveLength(2);
    rows.forEach((row) => expect(within(row).getByText('View only')).toBeInTheDocument());
    expect(within(list).getByText('Handed over')).toBeInTheDocument();
    expect(within(list).getByText('Completed')).toBeInTheDocument();
    expect(within(card).queryByRole('button')).not.toBeInTheDocument();
    // only past projects: nothing to continue, and nothing active is listed
    expect(screen.queryByRole('region', { name: 'Continue where you left off' })).not.toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Active projects' })).not.toBeInTheDocument();
    expect(figure('Active projects')).toHaveTextContent('0');

    fireEvent.click(within(list).getByText('Beta Ltd'));
    expect(await screen.findByText('This project is completed. You can view it only.')).toBeInTheDocument();
  });

  it('lists the steps that were sent back first, with the reason and a link to their checklist', async () => {
    const { api, projects } = await setup(['Alpha Ltd', 'Beta Ltd'], {
      notifications: [{ id: 'n1', type: 'step_sent_back', title: 'Step sent back', message: 'See the reason', projectId: 'p9' }],
    });
    const [alpha, past] = projects;
    for (const p of projects) {
      api.assign(p.id, ENGINEER.id, 1);
      api.addStep(p.id, { checklistId: 'c1', title: 'Fit the rails' });
      const step = api.addStep(p.id, { checklistId: 'c1', title: 'Rack the server', moduleType: 'server', state: 'complete' });
      await api.rejectStep(p.id, step.id, 1, 'The photo is not readable');
    }
    api.server.statuses[past.id] = 'closed'; // nothing can be redone there
    open(api);

    const list = await screen.findByRole('list', { name: 'Steps sent back to you' });
    const [link, ...more] = within(list).getAllByRole('link');
    expect(more).toHaveLength(0);
    expect(link).toHaveTextContent('Step 2: Rack the server');
    expect(link).toHaveTextContent('Reason: The photo is not readable');
    expect(link).toHaveAttribute('href', `/projects/${alpha.id}/checklist/c1`);
    // its alert opens the checklists too
    expect(screen.getByRole('link', { name: /^Step sent back/ })).toHaveAttribute('href', '/projects/p9/checklist');
  });
});
