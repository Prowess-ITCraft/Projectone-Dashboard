import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';

const ENGINEERS = [
  { id: 'e1', name: 'Engineer 01', email: 'engineer01@test.com', role: 'engineer' },
  { id: 'e2', name: 'Engineer 02', email: 'engineer02@test.com', role: 'engineer' },
  { id: 'e3', name: 'Engineer 03', email: 'engineer03@test.com', role: 'engineer', active: false },
];
const ADMIN_ACCOUNT = { id: ADMIN.id, name: ADMIN.name, email: 'admin@test.com', role: 'admin' };
const engineerSession = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };

async function withProjects(api, names) {
  const made = [];
  for (const name of names) made.push(await api.createProject({ customer: { name }, entryPath: 'new_infra', actor: ADMIN }));
  return made;
}

describe('assigning engineers', () => {
  it('opens a modal from the project row, searches, and saves assignments and removals in one action', async () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, ...ENGINEERS] });
    const [project] = await withProjects(api, ['Alpha Ltd']);
    api.assign(project.id, 'e1');
    renderApp(<App />, { path: '/projects', api });
    const row = (await screen.findByRole('link', { name: project.number })).closest('tr');
    const opener = within(row).getByRole('button', { name: `Assign engineer to ${project.number}` });
    expect(within(row).queryByRole('checkbox')).not.toBeInTheDocument();

    opener.focus(); // a real click focuses the button; the dialog gives focus back to it on close
    fireEvent.click(opener);
    const dialog = screen.getByRole('dialog', { name: `Assign engineers to ${project.number}, Alpha Ltd` });
    expect(row).not.toContainElement(dialog);
    expect(dialog).toContainElement(screen.getByLabelText('Search engineers'));
    const boxes = within(dialog).getAllByRole('checkbox');
    expect(boxes.map((b) => b.closest('label').textContent)).toEqual([
      expect.stringContaining('Engineer 01'),
      expect.stringContaining('Engineer 02'),
    ]);
    expect(within(dialog).getByRole('checkbox', { name: /Engineer 01/ })).toBeChecked();
    expect(within(dialog).getByRole('checkbox', { name: /Engineer 02/ })).not.toBeChecked();
    const save = within(dialog).getByRole('button', { name: 'Save' });
    expect(save).toBeDisabled();

    fireEvent.change(within(dialog).getByLabelText('Search engineers'), { target: { value: 'engineer02@' } });
    expect(within(dialog).getAllByRole('checkbox')).toHaveLength(1);
    fireEvent.change(within(dialog).getByLabelText('Search engineers'), { target: { value: 'nobody' } });
    expect(within(dialog).getByText('No engineer matches that search.')).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText('Search engineers'), { target: { value: '' } });

    // one save adds Engineer 02 and removes Engineer 01
    fireEvent.click(within(dialog).getByRole('checkbox', { name: /Engineer 02/ }));
    fireEvent.click(within(dialog).getByRole('checkbox', { name: /Engineer 01/ }));
    expect(save).toBeEnabled();
    fireEvent.click(save);

    await waitFor(() => expect(api.server.calls).toContainEqual(['setProjectEngineers', project.id, ['e2']]));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(opener).toHaveFocus();
    const chips = await within(row).findByRole('list', { name: `Engineers on ${project.number}` });
    expect(
      within(chips)
        .getAllByRole('listitem')
        .map((li) => li.textContent),
    ).toEqual(['Engineer 02']);
    expect(await screen.findByText(/Engineers updated on .* \(1 added, 1 removed\)/)).toBeInTheDocument();
  });

  // it opens the modal three times, which can pass the default 5 seconds when every test file runs at once
  it('closes the modal with Escape, the backdrop or Cancel without changing anything', async () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, ...ENGINEERS] });
    const [project] = await withProjects(api, ['Alpha Ltd']);
    renderApp(<App />, { path: `/projects/${project.id}`, api });
    // the page can take more than the default second to appear when every test file runs at once
    const opener = await screen.findByRole('button', { name: `Assign engineer to ${project.number}` });
    for (const close of [
      () => fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' }),
      () => fireEvent.click(screen.getByRole('dialog').previousElementSibling),
      () => fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' })),
    ]) {
      opener.focus();
      fireEvent.click(opener);
      fireEvent.click(within(screen.getByRole('dialog')).getByRole('checkbox', { name: /Engineer 01/ }));
      close();
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      expect(opener).toHaveFocus();
    }
    expect(api.server.calls.some((c) => c[0] === 'setProjectEngineers')).toBe(false);
  }, 20_000);

  it('removes one engineer from the project page', async () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, ...ENGINEERS] });
    const [project] = await withProjects(api, ['Alpha Ltd']);
    api.assign(project.id, 'e1');
    api.assign(project.id, 'e2');
    renderApp(<App />, { path: `/projects/${project.id}`, api });
    fireEvent.click(await screen.findByRole('button', { name: `Remove Engineer 01 from ${project.number}` }));
    await waitFor(() => expect(api.server.calls).toContainEqual(['removeProjectEngineer', project.id, 'e1']));
    const chips = await screen.findByRole('list', { name: `Engineers on ${project.number}` });
    await waitFor(() =>
      expect(
        within(chips)
          .getAllByRole('listitem')
          .map((li) => li.textContent),
      ).toEqual(['Engineer 02']),
    );
  });

  it('shows an engineer the names on a project but no assign or remove controls', async () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, ...ENGINEERS] });
    const [project] = await withProjects(api, ['Alpha Ltd']);
    api.assign(project.id, ENGINEER.id);
    renderApp(<App />, { path: `/projects/${project.id}`, api, actor: ENGINEER, session: engineerSession });
    await screen.findByRole('heading', { level: 1, name: 'Alpha Ltd' });
    expect(screen.queryByRole('button', { name: /Assign engineer/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Remove / })).not.toBeInTheDocument();
  });
});

describe('My work', () => {
  it('lists only the projects assigned to the engineer as whole-row links, newest first', async () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' }] });
    api.server.me = api.server.users[1];
    const [older, , newer] = await withProjects(api, ['Alpha Ltd', 'Beta Ltd', 'Gamma Ltd']);
    api.assign(older.id, ENGINEER.id, Date.UTC(2026, 10, 10));
    api.assign(newer.id, ENGINEER.id, Date.UTC(2026, 10, 15));
    api.addStep(newer.id, { state: 'complete' });
    api.addStep(newer.id, {});
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    const list = await screen.findByRole('list', { name: 'Active projects' });
    const rows = within(list).getAllByRole('link');
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent('Gamma Ltd');
    expect(rows[0]).toHaveTextContent('1 of 2 steps complete');
    expect(rows[0]).toHaveTextContent(/15 Nov/);
    expect(rows[1]).toHaveTextContent('Alpha Ltd');
    expect(rows[1]).toHaveTextContent('No checklist steps yet');
    expect(screen.queryByText('Beta Ltd')).not.toBeInTheDocument();
    expect(within(list).queryByText(/Order received/)).not.toBeInTheDocument(); // no stage data
  });

  it('opens a project from anywhere on its row, which is one focusable link with nothing clickable inside', async () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' }] });
    api.server.me = api.server.users[1];
    const [project] = await withProjects(api, ['Alpha Ltd']);
    api.assign(project.id, ENGINEER.id);
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    const list = await screen.findByRole('list', { name: 'Active projects' });
    const row = within(list).getByRole('link');
    expect(row).toHaveAttribute('href', `/projects/${project.id}`);
    expect(row.tagName).toBe('A');
    expect(row.querySelector('a, button, input, select, textarea, [tabindex]')).toBeNull();
    row.focus(); // Tab reaches it; Enter on a focused link opens it, as the browser does for every link
    expect(row).toHaveFocus();
    fireEvent.click(within(row).getByText('Alpha Ltd')); // a click on any part of the row
    expect(await screen.findByRole('heading', { level: 1, name: 'Alpha Ltd' })).toBeInTheDocument();
    // it opens on the Checklist tab
    await waitFor(() => expect(screen.getByRole('link', { name: 'Checklist' })).toHaveAttribute('aria-current', 'page'));
  });

  it('shows unread alerts on top after signing in', async () => {
    const api = makeApi({
      notifications: [{ id: 'n1', type: 'project_assigned', message: 'New project assigned: PRJ-2627-0001, Alpha Ltd', projectId: 'p1' }],
    });
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    const alerts = (await screen.findByRole('heading', { name: 'Alerts' })).closest('section');
    expect(within(alerts).getByRole('link', { name: /New project assigned: PRJ-2627-0001, Alpha Ltd/ })).toHaveAttribute(
      'href',
      '/projects/p1',
    );
    expect(screen.getByText(/Nothing is assigned to you yet/)).toBeInTheDocument();
  });
});

describe('past projects', () => {
  const ENGINEER_ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };

  async function engineerWith() {
    const api = makeApi({ users: [ADMIN_ACCOUNT, ENGINEER_ACCOUNT] });
    api.server.me = api.server.users[1];
    const [active, handed, closed, cancelled, removed] = await withProjects(api, [
      'Alpha Ltd',
      'Beta Ltd',
      'Gamma Ltd',
      'Delta Ltd',
      'Echo Ltd',
    ]);
    api.assign(active.id, ENGINEER.id, Date.UTC(2026, 10, 20));
    api.server.handedOver.add(handed.id);
    api.assign(closed.id, ENGINEER.id, Date.UTC(2026, 10, 12));
    api.server.statuses[closed.id] = 'closed';
    api.assign(cancelled.id, ENGINEER.id, Date.UTC(2026, 10, 11));
    api.server.statuses[cancelled.id] = 'cancelled';
    api.server.removed.add(removed.id);
    return { api, active, handed, closed, cancelled, removed };
  }

  it('lists active and past projects in two sections, each past one with its chip', async () => {
    const { api } = await engineerWith();
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    const active = await screen.findByRole('list', { name: 'Active projects' });
    expect(
      within(active)
        .getAllByRole('link')
        .map((r) => r.textContent),
    ).toEqual([expect.stringContaining('Alpha Ltd')]);
    expect(within(active).queryByText(/Completed|Cancelled|Handed over/)).not.toBeInTheDocument();

    expect(screen.getByRole('heading', { name: 'Active projects' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Past projects' })).toBeInTheDocument();
    const past = screen.getByRole('list', { name: 'Past projects' });
    const chipOf = (name) =>
      within(within(past).getByText(name).closest('a')).getByText(/Completed|Cancelled|Handed over|No longer assigned/);
    expect(chipOf('Beta Ltd')).toHaveTextContent('Handed over');
    expect(chipOf('Gamma Ltd')).toHaveTextContent('Completed');
    expect(chipOf('Delta Ltd')).toHaveTextContent('Cancelled');
    expect(chipOf('Echo Ltd')).toHaveTextContent('No longer assigned');
    expect(within(past).getAllByRole('link')).toHaveLength(4);
    expect(screen.queryByText('Closed')).not.toBeInTheDocument(); // engineers read "Completed"
    expect(within(past).getAllByText('View only').length).toBeGreaterThan(0);
  });

  it('has no Past projects section while every project is active', async () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, ENGINEER_ACCOUNT] });
    api.server.me = api.server.users[1];
    const [project] = await withProjects(api, ['Alpha Ltd']);
    api.assign(project.id, ENGINEER.id);
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    await screen.findByRole('list', { name: 'Active projects' });
    expect(screen.queryByRole('heading', { name: 'Past projects' })).not.toBeInTheDocument();
  });

  it('opens a past project from its row in view only', async () => {
    const { api } = await engineerWith();
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    const past = await screen.findByRole('list', { name: 'Past projects' });
    fireEvent.click(within(past).getByText('Gamma Ltd'));
    expect(await screen.findByRole('heading', { level: 1, name: 'Gamma Ltd' })).toBeInTheDocument();
    expect(await screen.findByText('This project is completed. You can view it only.')).toBeInTheDocument();
  });

  it('links a removal alert to the project, which opens view only', async () => {
    const { api, removed } = await engineerWith();
    api.server.notifications.push({
      id: 'n9',
      type: 'project_removed',
      message: `Removed from project: ${removed.number}, Echo Ltd`,
      projectId: removed.id,
      read: false,
      createdAt: 0,
    });
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    fireEvent.click(await screen.findByRole('link', { name: new RegExp(`Removed from project: ${removed.number}, Echo Ltd`) }));
    expect(await screen.findByText('This project is no longer assigned to you. You can view it only.')).toBeInTheDocument();
  });

  it('lists the active and the past projects in Ctrl+K, the past ones labelled Past', async () => {
    const { api, active } = await engineerWith();
    renderApp(<App />, { path: '/my-work', api, actor: ENGINEER, session: engineerSession });
    await screen.findByRole('list', { name: 'Active projects' });
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true });
    const dialog = await screen.findByRole('dialog');
    const option = (name) => within(dialog).getByRole('button', { name: new RegExp(name) });
    await waitFor(() => expect(option('Gamma Ltd')).toBeInTheDocument());
    expect(option('Alpha Ltd')).toHaveTextContent(`${active.number} Alpha Ltd`);
    expect(option('Alpha Ltd')).toHaveTextContent(/Project$/);
    for (const name of ['Beta Ltd', 'Gamma Ltd', 'Delta Ltd', 'Echo Ltd']) expect(option(name)).toHaveTextContent(/Past$/);
    // only past ones when searching for them
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: 'past' } });
    expect(within(dialog).queryByRole('button', { name: /Alpha Ltd/ })).not.toBeInTheDocument();
    fireEvent.click(option('Gamma Ltd'));
    expect(await screen.findByRole('heading', { level: 1, name: 'Gamma Ltd' })).toBeInTheDocument();
    expect(screen.getByText('This project is completed. You can view it only.')).toBeInTheDocument();
  });
});

describe('Users page', () => {
  const open = () => {
    const api = makeApi({ users: [ADMIN_ACCOUNT, ...ENGINEERS] });
    renderApp(<App />, { path: '/users', api });
    return api;
  };

  const reset = async (name) => {
    fireEvent.click(await screen.findByRole('button', { name: `Reset the password of ${name}` }));
    const dialog = screen.getByRole('alertdialog', { name: `Reset the password of ${name}?` });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reset password' }));
  };

  it('shows the status of each account', async () => {
    const day = 24 * 3600 * 1000;
    const account = (n, more) => ({ id: `s${n}`, name: `Person ${n}`, email: `p${n}@test.com`, role: 'engineer', ...more });
    const pending = (at) => ({ mustChangePassword: true, temporaryPasswordExpiresAt: at });
    const users = [
      account(1),
      account(2, pending(Date.now() + day)),
      account(3, pending(Date.now() - day)),
      account(4, { mustChangePassword: true }),
      account(5, { active: false }),
    ];
    renderApp(<App />, { path: '/users', api: makeApi({ users: [ADMIN_ACCOUNT, ...users] }) });
    const row = async (n) => (await screen.findByRole('cell', { name: `Person ${n}` })).closest('tr');
    expect(await row(1)).toHaveTextContent('Active');
    expect(await row(2)).toHaveTextContent(/Temporary passworduntil /);
    expect(await row(3)).toHaveTextContent('Temporary password expired');
    expect(await row(4)).toHaveTextContent('Must change password');
    expect(await row(5)).toHaveTextContent('Deactivated');
  });

  it('changes no password until the reset is confirmed, and shows why when the server refuses', async () => {
    const api = open();
    const resets = () => api.server.calls.filter(([name]) => name === 'resetPassword');
    fireEvent.click(await screen.findByRole('button', { name: 'Reset the password of Engineer 01' }));
    expect(resets()).toEqual([]);
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(resets()).toEqual([]);

    api.server.failNext = { message: 'The server is busy.', code: 'x', status: 503 };
    await reset('Engineer 01');
    expect(await within(screen.getByRole('alertdialog')).findByText('The server is busy.')).toBeInTheDocument();
    expect(api.server.passwords['engineer01@test.com']).toBeUndefined();
  });

  it('edits a name without touching the password', async () => {
    const api = open();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit Engineer 01' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Edit Engineer 01' }));
    expect(dialog.queryByLabelText(/Role/)).not.toBeInTheDocument();
    fireEvent.change(dialog.getByLabelText('Full name'), { target: { value: 'Priya Shah' } });
    expect(dialog.queryByText(/replaces their password/)).not.toBeInTheDocument();
    fireEvent.click(dialog.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('cell', { name: 'Priya Shah' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.queryByText(/This password is shown only now/)).not.toBeInTheDocument();
    expect(api.server.passwords['engineer01@test.com']).toBeUndefined();
  });

  it('warns before a new email, keeps the dialog on a refusal, then shows the new password once', async () => {
    const api = open();
    fireEvent.click(await screen.findByRole('button', { name: 'Edit Engineer 01' }));
    const dialog = within(screen.getByRole('dialog'));
    const type = (value) => fireEvent.change(dialog.getByLabelText('Email'), { target: { value } });
    type('engineer02@test.com');
    expect(dialog.getByText(/replaces their password/)).toBeInTheDocument();
    const save = dialog.getByRole('button', { name: 'Save and replace password' });
    fireEvent.click(save);
    expect(await dialog.findByText('An account with this email already exists.')).toBeInTheDocument();
    type('nonsense');
    fireEvent.click(save);
    expect(dialog.getByText('Enter a valid email address.')).toBeInTheDocument();
    type('priya@test.com');
    fireEvent.click(save);
    expect(await screen.findByText('New email and temporary password for Engineer 01')).toBeInTheDocument();
    expect(screen.getByText(api.server.passwords['priya@test.com'])).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('offers no reset for an Admin, and warns while only one Admin can sign in', async () => {
    const other = { id: 'a2', name: 'Second Admin', email: 'second@test.com', role: 'admin' };
    const api = makeApi({ users: [ADMIN_ACCOUNT, other, ENGINEERS[0]] });
    renderApp(<App />, { path: '/users', api });
    expect(await screen.findByRole('button', { name: 'Reset the password of Engineer 01' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reset the password of Second Admin' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit Second Admin' })).not.toBeInTheDocument();
    expect(screen.queryByText('Only one Admin can sign in')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Deactivate Second Admin' }));
    fireEvent.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Deactivate' }));
    expect(await screen.findByText('Only one Admin can sign in')).toBeInTheDocument();
  });

  it('lists the accounts and adds an engineer, whose temporary password is shown once', async () => {
    const api = open();
    const table = await screen.findByRole('table', { name: 'Accounts' });
    expect(within(table).getByRole('cell', { name: 'Engineer 03' }).closest('tr')).toHaveTextContent('Deactivated');

    fireEvent.click(screen.getByRole('button', { name: 'Add engineer' }));
    expect(screen.getByText("Enter the engineer's full name.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'New Person' } });
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'new@test.com' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add engineer' }));
    expect(await screen.findByText('Account created for New Person')).toBeInTheDocument();
    const password = api.server.passwords['new@test.com'];
    expect(screen.getByText(password)).toBeInTheDocument();
    expect(await within(table).findByText('new@test.com')).toBeInTheDocument();
    expect(api.server.users.at(-1)).toMatchObject({ role: 'engineer', mustChangePassword: true });
    fireEvent.click(screen.getByRole('button', { name: 'Done' }));
    expect(screen.queryByText('Account created for New Person')).not.toBeInTheDocument();
    expect(screen.queryByText(password)).not.toBeInTheDocument();
  });

  it('copies the login details of a new password, and says so when the browser refuses', async () => {
    const written = [];
    const clipboard = { writeText: async (t) => written.push(t) };
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: clipboard });
    const api = open();
    await reset('Engineer 01');
    fireEvent.click(await screen.findByRole('button', { name: 'Copy login details' }));
    expect(await screen.findByText('Copied. Send it privately.')).toBeInTheDocument();
    const password = api.server.passwords['engineer01@test.com'];
    expect(written).toHaveLength(1);
    expect(written[0]).toContain(`ProjectOne login\nEmail: engineer01@test.com\nTemporary password: ${password}\nSign in before `);

    clipboard.writeText = async () => {
      throw new Error('denied');
    };
    fireEvent.click(screen.getByRole('button', { name: 'Copy login details' }));
    expect(await screen.findByText(/did not allow copying/)).toBeInTheDocument();
    expect(screen.getByText(password)).toBeInTheDocument();
  });

  it('resets a password and deactivates an account after confirming, but never the Admin themself', async () => {
    const api = open();
    await reset('Engineer 01');
    expect(await screen.findByText('New temporary password for Engineer 01')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Deactivate Engineer 01' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Deactivate Engineer 01?' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Deactivate' }));
    await waitFor(() => expect(api.server.users.find((u) => u.id === 'e1').active).toBe(false));

    const self = screen.getByRole('cell', { name: ADMIN.name }).closest('tr');
    expect(within(self).queryByRole('button')).not.toBeInTheDocument();
  });
});
