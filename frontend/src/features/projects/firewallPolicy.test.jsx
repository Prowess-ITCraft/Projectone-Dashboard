import { describe, expect, it } from 'vitest';
import { fireEvent, screen, within } from '@testing-library/react';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import DocumentsTab from './DocumentsTab';
import { FirewallPolicyCard } from './FirewallPolicyCard';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const sheet = (name = 'policy.xlsx') => new File(['x'], name);
const called = (api, name) => api.server.calls.filter((c) => c[0] === name);
const pick = async (file) =>
  fireEvent.change(await screen.findByLabelText('Choose the firewall lookup table'), { target: { files: [file] } });

async function adminCard(status = 'in_progress') {
  const api = makeApi();
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: ADMIN });
  renderApp(<FirewallPolicyCard project={{ ...project, status }} />, { api });
  return { api, project };
}

describe("the Admin's firewall lookup table card", () => {
  it('previews with counts, customer, location and warnings, and saves nothing on Cancel', async () => {
    const { api } = await adminCard();
    expect(await screen.findByText(/No firewall lookup table yet/)).toBeInTheDocument();
    await pick(sheet());
    const preview = await screen.findByRole('region', { name: 'Preview of the firewall lookup table' });
    expect(preview).toHaveTextContent('3 users, 2 departments, 1 location.');
    expect(preview).toHaveTextContent('Customer name read: XXXXXX. Location read: Vashi.');
    expect(preview).toHaveTextContent('2 cells hold something other than Yes or No');
    fireEvent.click(within(preview).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('region', { name: 'Preview of the firewall lookup table' })).not.toBeInTheDocument();
    expect(called(api, 'saveFirewallPolicy')).toHaveLength(0);
  });

  it('saves, shows the views in tabs, and replaces with a new version', async () => {
    const { api } = await adminCard();
    await pick(sheet());
    fireEvent.click(await screen.findByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Version 1, uploaded by Asha/)).toBeInTheDocument();
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Summary', 'Policy groups', 'VPN / WFH', 'Full sheet']);
    expect(screen.getByRole('cell', { name: 'summary row' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: 'VPN / WFH' }));
    expect(screen.getByRole('cell', { name: 'vpn row' })).toBeInTheDocument();
    await pick(sheet('corrected.csv'));
    fireEvent.click(await screen.findByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Version 2, uploaded by Asha/)).toBeInTheDocument();
    expect(called(api, 'saveFirewallPolicy')).toHaveLength(2);
    expect(called(api, 'saveLookup')).toHaveLength(0); // the domain sheet is not touched
  });

  it('refuses a wrong file before sending it and shows the message of the server', async () => {
    const { api } = await adminCard();
    await pick(sheet('policy.xls'));
    expect(await screen.findByText(/Only \.xlsx and \.csv files are accepted/)).toBeInTheDocument();
    expect(called(api, 'previewFirewallPolicy')).toHaveLength(0);
    api.server.failNext = { message: 'Could not find the header row of the firewall lookup table (User Name, Department).', status: 400 };
    await pick(sheet());
    expect(await screen.findByText(/Could not find the header row of the firewall lookup table/)).toBeInTheDocument();
  });

  it('is disabled with the reason when the project is not in progress', async () => {
    await adminCard('on_hold');
    expect(await screen.findByRole('button', { name: 'Upload (.xlsx or .csv)' })).toBeDisabled();
    expect(screen.getByText(/on hold/i)).toBeInTheDocument();
  });

  it('gives an engineer the saved sheet to read and nothing to upload', async () => {
    const api = makeApi({ users: [ACCOUNT] });
    api.server.me = ACCOUNT;
    const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: ADMIN });
    await api.saveFirewallPolicy(project.id, sheet());
    renderApp(<FirewallPolicyCard project={project} />, { api, actor: ENGINEER, session: SESSION });
    expect(await screen.findByRole('cell', { name: 'summary row' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Upload \(|Replace/ })).not.toBeInTheDocument();
  });
});

describe('the Documents tab: which lookup tables show', () => {
  const SERVER = { id: 'm1', moduleType: 'server' };
  const FIREWALL = { id: 'm2', moduleType: 'firewall' };
  const tab = async (modules, upload = async () => {}) => {
    const api = makeApi();
    const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: ADMIN });
    await upload(api, project);
    renderApp(<DocumentsTab snapshot={{ project, customer: null, documents: [], lines: [], modules }} />, { api });
    await screen.findByRole('table'); // the documents table is drawn at once; the cards follow
    return api;
  };
  const shown = async () => {
    await new Promise((r) => setTimeout(r, 50));
    return screen
      .queryAllByRole('region')
      .map((r) => r.getAttribute('aria-label'))
      .filter((x) => /lookup table$/.test(x ?? '') && !/^(Preview|Views)/.test(x));
  };

  it('shows only the server table for a server module', async () => {
    await tab([SERVER]);
    expect(await screen.findByRole('region', { name: 'Server lookup table' })).toBeInTheDocument();
    expect(await shown()).toEqual(['Server lookup table']);
  });

  it('shows only the firewall table for a firewall module', async () => {
    await tab([FIREWALL]);
    expect(await screen.findByRole('region', { name: 'Firewall lookup table' })).toBeInTheDocument();
    expect(await shown()).toEqual(['Firewall lookup table']);
  });

  it('shows both, server first, for a project with both modules', async () => {
    await tab([FIREWALL, SERVER]);
    await screen.findByRole('region', { name: 'Firewall lookup table' });
    expect(await shown()).toEqual(['Server lookup table', 'Firewall lookup table']);
  });

  it.each([[[]], [[{ id: 'm3', moduleType: 'nas' }]], [undefined]])('draws no lookup section for neither module (%j)', async (modules) => {
    await tab(modules);
    expect(await shown()).toEqual([]);
    expect(screen.queryByText(/lookup table/i)).not.toBeInTheDocument();
  });

  it('keeps the server card for an uploaded server table when its module is gone', async () => {
    await tab([FIREWALL], (api, project) => api.saveLookup(project.id, sheet('domain.xlsx')));
    await screen.findByRole('region', { name: 'Server lookup table' });
    expect(await shown()).toEqual(['Server lookup table', 'Firewall lookup table']);
  });

  it('keeps the firewall card for an uploaded firewall table when its module is gone', async () => {
    await tab([], (api, project) => api.saveFirewallPolicy(project.id, sheet()));
    await screen.findByRole('region', { name: 'Firewall lookup table' });
    expect(await shown()).toEqual(['Firewall lookup table']);
  });
});
