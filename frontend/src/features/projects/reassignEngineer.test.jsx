import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, makeApi, renderApp } from '@/test/providers.jsx';

const ENGINEERS = [
  { id: 'u-one', name: 'Ravi', email: 'one@test.com', role: 'engineer' },
  { id: 'u-two', name: 'Meena', email: 'two@test.com', role: 'engineer' },
  { id: 'u-off', name: 'Old', email: 'off@test.com', role: 'engineer', active: false },
];

async function openProject(status) {
  const api = makeApi({ users: ENGINEERS });
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  api.assign(project.id, 'u-one');
  if (status) await api.setProjectStatus(project.id, status, { actor: ADMIN, reason: 'Waiting for the customer' });
  renderApp(<App />, { path: `/projects/${project.id}`, api });
  await screen.findByRole('heading', { level: 1, name: 'Site Co' });
  return { api, project };
}

async function openDialog() {
  const button = await screen.findByRole('button', { name: 'Reassign engineer' });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  const dialog = screen.getByRole('alertdialog');
  const to = within(dialog).getByLabelText('New engineer');
  await within(to).findByRole('option', { name: 'Meena' });
  return { dialog, to, confirm: within(dialog).getByRole('button', { name: 'Confirm reassignment' }) };
}

describe('reassigning the engineer', () => {
  it('hands over from one engineer to another after a confirmation that explains view-only access', async () => {
    const ctx = await openProject();
    const { dialog, to, confirm } = await openDialog();
    expect(dialog).toHaveTextContent('keeps view-only access until the project is closed or cancelled');
    expect(confirm).toBeDisabled();
    // neither someone already on the project nor a deactivated account is offered
    expect(within(to).queryByRole('option', { name: 'Ravi' })).not.toBeInTheDocument();
    expect(within(to).queryByRole('option', { name: 'Old' })).not.toBeInTheDocument();
    fireEvent.change(to, { target: { value: 'u-two' } });
    fireEvent.click(confirm);
    expect(await screen.findByText(/handed over from Ravi to Meena/)).toBeInTheDocument();
    expect(ctx.api.server.calls).toContainEqual(['reassignProject', ctx.project.id, 'u-one', 'u-two']);
  });

  it('shows a refusal and reads the data again', async () => {
    const ctx = await openProject();
    const { to, confirm } = await openDialog();
    ctx.api.server.failNext = { message: 'That engineer is already on this project.', code: 'already_assigned', status: 409 };
    fireEvent.change(to, { target: { value: 'u-two' } });
    fireEvent.click(confirm);
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(screen.getByRole('alert')).toHaveTextContent('already on this project. The information on this page has been refreshed.');
    expect(ctx.api.server.calls).toContainEqual(['refresh']);
  });

  it('is disabled with the reason when the project is on hold', async () => {
    await openProject('on_hold');
    const button = await screen.findByRole('button', { name: 'Reassign engineer' });
    expect(button).toBeDisabled();
    expect(button.getAttribute('title')).toMatch(/on hold/);
  });
});
