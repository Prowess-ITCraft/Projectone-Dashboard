import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import { LookupTableCard } from './LookupTableCard';
import { NOT_UPLOADED } from './lookup/constants';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const PANEL = /Customer details from the lookup sheet/;
const sheet = (name = 'domain.xlsx') => new File(['x'], name);
const called = (api, name) => api.server.calls.filter((c) => c[0] === name);
const pick = async (file) => fireEvent.change(await screen.findByLabelText('Choose the lookup sheet'), { target: { files: [file] } });

async function adminCard(status = 'in_progress') {
  const api = makeApi();
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  renderApp(<LookupTableCard project={{ ...project, status }} />, { api });
  return { api, project };
}

describe("the Admin's lookup table card", () => {
  it('previews with the counts, customer, location and warnings, and saves nothing on Cancel', async () => {
    const { api } = await adminCard();
    await pick(sheet());
    const preview = await screen.findByRole('region', { name: 'Preview of the server lookup table' });
    expect(preview).toHaveTextContent('2 users, 1 department, 1 location section.');
    expect(preview).toHaveTextContent('Customer name read: Site Co. Location read: Vashi.');
    expect(preview).toHaveTextContent('Designation shows an Excel error such as #N/A on row 24.');
    fireEvent.click(within(preview).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('region', { name: 'Preview of the server lookup table' })).not.toBeInTheDocument();
    expect(called(api, 'saveLookup')).toHaveLength(0);
  });

  it('saves, shows the views in tabs, and replaces with a new version', async () => {
    const { api } = await adminCard();
    await pick(sheet());
    fireEvent.click(await screen.findByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Version 1, uploaded by Asha/)).toHaveTextContent('2 users, 1 department.');
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual([
      'Departments',
      'Users',
      'Groups',
      'Folders',
      'Rights',
      'Policies',
      'Full sheet',
    ]);
    expect(screen.getByRole('cell', { name: 'departments row' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('tab', { name: 'Rights' }));
    expect(screen.getByRole('cell', { name: 'rights row' })).toBeInTheDocument();

    expect(screen.getByRole('button', { name: 'Replace' })).toBeEnabled();
    await pick(sheet('corrected.xlsx'));
    fireEvent.click(await screen.findByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Version 2, uploaded by Asha/)).toBeInTheDocument();
    expect(screen.getByText('corrected.xlsx')).toBeInTheDocument();
    expect(called(api, 'saveLookup')).toHaveLength(2);
  });

  it('refuses a wrong file before sending it, and shows the message of the server', async () => {
    const { api } = await adminCard();
    await pick(sheet('domain.xls'));
    expect(await screen.findByText(/Only \.xlsx and \.csv files are accepted/)).toBeInTheDocument();
    expect(called(api, 'previewLookup')).toHaveLength(0);
    api.server.failNext = { message: 'Could not find the header row (User Name, Department)', status: 400 };
    await pick(sheet());
    expect(await screen.findByText('Could not find the header row (User Name, Department)')).toBeInTheDocument();
  });

  it('takes a CSV: it says so, previews it and saves it', async () => {
    const { api } = await adminCard();
    expect(await screen.findByText(/Excel \(\.xlsx\) or CSV \(\.csv\)/)).toBeInTheDocument();
    expect(screen.getByLabelText('Choose the lookup sheet')).toHaveAttribute('accept', '.xlsx,.csv');
    await pick(sheet('domain.CSV'));
    const preview = await screen.findByRole('region', { name: 'Preview of the server lookup table' });
    expect(preview).toHaveTextContent('2 users, 1 department, 1 location section.');
    fireEvent.click(within(preview).getByRole('button', { name: 'Save' }));
    expect(await screen.findByText(/Version 1, uploaded by Asha/)).toBeInTheDocument();
    expect(called(api, 'saveLookup')[0].at(-1)).toBe('domain.CSV');
  });

  it('is disabled with the reason when the project is not in progress', async () => {
    await adminCard('on_hold');
    expect(await screen.findByRole('button', { name: 'Upload (.xlsx or .csv)' })).toBeDisabled();
    expect(screen.getByText(/on hold/i)).toBeInTheDocument();
  });
});

async function engineerChecklist({ handedOver = false } = {}) {
  const api = makeApi({ users: [ACCOUNT] });
  api.server.me = ACCOUNT;
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  if (handedOver) api.server.handedOver.add(project.id);
  else api.assign(project.id, ENGINEER.id);
  const live = api.addChecklist(project.id, { status: 'published', moduleType: 'server' });
  const add = (title, view) => api.addStep(project.id, { checklistId: live.id, title, lookup: view ? { table: 'domain', view } : null });
  add('Unbox');
  add('Create departments and users', 'users');
  add('User mapping', 'rights');
  const open = async () => {
    renderApp(<App />, { path: `/projects/${project.id}/checklist/${live.id}`, api, actor: ENGINEER, session: SESSION });
    // the first page of a test file can take more than the default second to appear
    await screen.findByRole('button', { name: /lookup sheet: User mapping/ });
  };
  return { api, project, open };
}

const upload = (ctx) => ctx.api.saveLookup(ctx.project.id, sheet());
const panel = (title) => fireEvent.click(screen.getByRole('button', { name: `Customer details from the lookup sheet: ${title}` }));

describe('the lookup beside the checklist steps', () => {
  it('shows the empty state, then the table on the open checklist once the Admin has uploaded it', async () => {
    const ctx = await engineerChecklist();
    await ctx.open();
    expect(screen.getAllByRole('button', { name: PANEL })).toHaveLength(2); // not on a step without a lookup
    panel('Create departments and users');
    expect(await screen.findByText(NOT_UPLOADED)).toBeInTheDocument();

    // the Admin uploads in another session: this screen learns of it when it next asks the server
    const table = await ctx.api.previewLookup(ctx.project.id, sheet());
    ctx.api.server.lookups[ctx.project.id] = [{ ...table, version: 1 }];
    fireEvent(document, new Event('visibilitychange'));
    expect(await screen.findByRole('cell', { name: 'users row' })).toBeInTheDocument();
    expect(screen.queryByText(NOT_UPLOADED)).not.toBeInTheDocument();
  });

  it('shows the right view on the right step, and the full sheet, with nothing to edit', async () => {
    const ctx = await engineerChecklist();
    await upload(ctx);
    await ctx.open();
    panel('Create departments and users');
    const users = await screen.findByRole('region', { name: /for Create departments and users/ });
    expect(within(users).getByRole('cell', { name: 'users row' })).toBeInTheDocument();
    panel('User mapping');
    const rights = screen.getByRole('region', { name: /for User mapping/ });
    expect(within(rights).getByRole('cell', { name: 'rights row' })).toBeInTheDocument();
    expect(within(rights).queryByRole('textbox')).not.toBeInTheDocument();
    expect(within(rights).queryByRole('button')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Upload \(|Replace/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getAllByRole('button', { name: 'View full sheet' })[0]);
    expect(within(screen.getByRole('dialog')).getByRole('cell', { name: 'full row' })).toBeInTheDocument();
  });

  it('is readable by a handed-over engineer', async () => {
    const ctx = await engineerChecklist({ handedOver: true });
    await upload(ctx);
    await ctx.open();
    panel('User mapping');
    await waitFor(() => expect(screen.getByRole('cell', { name: 'rights row' })).toBeInTheDocument());
  });
});
