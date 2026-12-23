import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import { POLICY_NOT_UPLOADED } from './lookup/constants';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const sheet = (name = 'policy.xlsx') => new File(['x'], name);
const called = (api, name) => api.server.calls.filter((c) => c[0] === name);

describe('the firewall policy beside the checklist steps', () => {
  async function checklist() {
    const api = makeApi({ users: [ACCOUNT] });
    api.server.me = ACCOUNT;
    const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: ADMIN });
    api.assign(project.id, ENGINEER.id);
    const live = api.addChecklist(project.id, { status: 'published', moduleType: 'firewall' });
    const add = (title, lookup) => api.addStep(project.id, { checklistId: live.id, title, lookup });
    add('Create user groups', { table: 'firewall_policy', view: 'policy_groups' });
    add('Allow remote users', { table: 'firewall_policy', view: 'vpn' });
    renderApp(<App />, { path: `/projects/${project.id}/checklist/${live.id}`, api, actor: ENGINEER, session: SESSION });
    await screen.findByRole('button', { name: /customer's sheet: Create user groups/ });
    return { api, project };
  }
  const panel = (title) => fireEvent.click(screen.getByRole('button', { name: `Firewall policy from the customer's sheet: ${title}` }));

  it('says so when the sheet is not uploaded, reading only the firewall policy sheet', async () => {
    const { api } = await checklist();
    panel('Create user groups');
    expect(await screen.findByText(POLICY_NOT_UPLOADED)).toBeInTheDocument();
    expect(called(api, 'getLookup')).toHaveLength(0);
  });

  it('shows the right view on the right step, and the full sheet, read only', async () => {
    const { api, project } = await checklist();
    await api.saveFirewallPolicy(project.id, sheet());
    fireEvent(document, new Event('visibilitychange'));
    panel('Allow remote users');
    const vpn = await screen.findByRole('region', { name: /for Allow remote users/ });
    await waitFor(() => expect(within(vpn).getByRole('cell', { name: 'vpn row' })).toBeInTheDocument());
    expect(within(vpn).queryByRole('button')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'View full sheet' }));
    expect(within(screen.getByRole('dialog')).getByRole('cell', { name: 'full row' })).toBeInTheDocument();
  });
});
