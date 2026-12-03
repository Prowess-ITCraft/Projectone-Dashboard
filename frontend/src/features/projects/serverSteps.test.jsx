import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import AdminChecklists from './AdminChecklists';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const SETTINGS = { optional: false, canSkip: false, asksServerName: false, serverNameSuggestion: '', evidenceSlots: [], subPoints: [] };
const NAMED = { ...SETTINGS, asksServerName: true, serverNameSuggestion: 'Site Co Server' };
const SLOTS = {
  ...SETTINGS,
  evidenceSlots: [
    { key: 'components', label: 'Components initialization check (must match the order 100%)' },
    { key: 'raid', label: 'RAID' },
    { key: 'rps', label: 'RPS (Redundant Power Supply)' },
  ],
};
const OPTIONAL = { ...SETTINGS, optional: true, canSkip: true };
const file = (id, slot, name = `${id}.png`) => ({
  id,
  slot,
  name,
  mediaType: 'image/png',
  size: 4,
  uploadedByName: 'Ravi',
  uploadedAt: 0,
  canRemove: true,
});
const called = (api, name) => api.server.calls.filter((c) => c[0] === name);
const png = () => new File([new Uint8Array([137, 80, 78, 71])], 'a.png', { type: 'image/png' });

async function setup(steps, { handedOver = false } = {}) {
  const api = makeApi({ users: [ACCOUNT] });
  api.server.me = ACCOUNT;
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  if (handedOver) api.server.handedOver.add(project.id);
  else api.assign(project.id, ENGINEER.id);
  const live = api.addChecklist(project.id, { status: 'published', moduleType: 'server' });
  steps.forEach((s) => api.addStep(project.id, { checklistId: live.id, ...s }));
  return { api, project };
}

async function open(steps, options) {
  const ctx = await setup(steps, options);
  renderApp(<App />, { path: `/projects/${ctx.project.id}/checklist`, api: ctx.api, actor: ENGINEER, session: SESSION });
  // the first page of a test file can take more than the default second to appear
  await screen.findByRole('region', { name: 'Server' }, { timeout: 5000 });
  return ctx;
}
const complete = () => screen.getByRole('button', { name: 'Complete' });

describe('the server name step', () => {
  const step = (extra) => ({ title: 'Define server name', settings: NAMED, state: 'awaiting_evidence', evidence: [file('e1')], ...extra });

  it('uses the suggested name without a Save', async () => {
    const { api } = await open([step()]);
    expect(screen.getByLabelText('Server name')).toHaveValue('Site Co Server');
    expect(screen.getByText('This suggested name is used automatically unless you change it and save.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save name' })).toBeDisabled();
    expect(complete()).toBeEnabled();
    fireEvent.click(complete());
    expect(await screen.findByText('Site Co Server')).toBeInTheDocument();
    expect(called(api, 'saveServerName')).toHaveLength(0);
    await waitFor(() => expect(screen.queryByLabelText('Server name')).not.toBeInTheDocument()); // read only now
  });

  it('saves an edited name, and does not complete over a change that is not saved', async () => {
    const { api } = await open([step()]);
    const box = screen.getByLabelText('Server name');
    fireEvent.change(box, { target: { value: '   ' } });
    expect(screen.getByText('Give the server a name.')).toBeInTheDocument();
    fireEvent.change(box, { target: { value: 'x'.repeat(101) } });
    expect(screen.getByText('Use at most 100 characters.')).toBeInTheDocument();

    fireEvent.change(box, { target: { value: '  ACME-DC01 ' } });
    expect(complete()).toBeDisabled();
    expect(screen.getByText('Save the name you typed before completing this step.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Save name' }));
    await waitFor(() => expect(complete()).toBeEnabled());
    expect(called(api, 'saveServerName')[0].at(-1)).toBe('ACME-DC01');
    fireEvent.click(complete());
    expect(await screen.findByText('ACME-DC01')).toBeInTheDocument();
  });

  it('asks for a name when the project has no customer name', async () => {
    await open([step({ settings: { ...NAMED, serverNameSuggestion: '' } })]);
    expect(screen.getByText('This project has no customer name. Type a server name and save it.')).toBeInTheDocument();
    expect(complete()).toBeDisabled();
  });
});

describe('the three evidence fields', () => {
  it('uploads into its field, says which are missing, and lists older files under Other', async () => {
    const { api } = await open([
      { title: 'Components check', settings: SLOTS, state: 'awaiting_evidence', evidence: [file('e1', 'components'), file('old', null)] },
    ]);
    const field = (name) => screen.getByRole('region', { name });
    expect(within(field(SLOTS.evidenceSlots[0].label)).getByText('e1.png')).toBeInTheDocument();
    expect(within(field('RAID')).getByText('Missing: needs at least one file.')).toBeInTheDocument();
    expect(within(field('Other')).getByText('old.png')).toBeInTheDocument();
    expect(screen.getByText('Add a file for: RAID; RPS (Redundant Power Supply).')).toBeInTheDocument();
    expect(complete()).toBeDisabled();

    for (const [name, key] of [
      ['RAID', 'raid'],
      ['RPS (Redundant Power Supply)', 'rps'],
    ]) {
      await waitFor(() => expect(within(field(name)).getByRole('button', { name: 'Upload files' })).toBeEnabled());
      fireEvent.change(within(field(name)).getByTestId('evidence-device'), { target: { files: [png()] } });
      expect(await within(field(name)).findByText('a.png')).toBeInTheDocument();
      expect(called(api, 'addEvidence').at(-1).at(-1)).toBe(key);
    }
    await waitFor(() => expect(complete()).toBeEnabled());
  });
});

describe('the limit of an evidence field', () => {
  it('allows five files per field, whatever the other fields and older files hold', async () => {
    const full = [1, 2, 3, 4, 5].map((n) => file(`r${n}`, 'raid'));
    const { api } = await open([
      { title: 'Components check', settings: SLOTS, state: 'awaiting_evidence', evidence: [...full, file('old', null)] },
    ]);
    const field = (name) => screen.getByRole('region', { name });
    expect(field('RAID')).toHaveTextContent('5 of 5 files in this field.');
    expect(field('RPS (Redundant Power Supply)')).toHaveTextContent('0 of 5 files in this field.');
    fireEvent.change(within(field('RAID')).getByTestId('evidence-device'), { target: { files: [png()] } });
    expect(await screen.findByText('Each field can have at most 5 files.')).toBeInTheDocument();
    expect(called(api, 'addEvidence')).toHaveLength(0);
    fireEvent.change(within(field('RPS (Redundant Power Supply)')).getByTestId('evidence-device'), { target: { files: [png()] } });
    await waitFor(() => expect(called(api, 'addEvidence')).toHaveLength(1));
  });
});

describe('sub-points and skipping', () => {
  const STEPS = [
    { title: 'Drivers update', settings: { ...SETTINGS, subPoints: ['Motherboard driver update', 'Windows update'] }, state: 'complete' },
    { title: 'Select features', settings: OPTIONAL },
    { title: 'Next one' },
  ];

  it('shows the sub-points, and skips an optional step with a reason of at least 10 characters', async () => {
    const { api } = await open(STEPS);
    const parts = screen.getByRole('list', { name: 'Parts of Drivers update' });
    expect(
      within(parts)
        .getAllByRole('listitem')
        .map((li) => li.textContent),
    ).toEqual(['Motherboard driver update', 'Windows update']);
    fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
    const dialog = screen.getByRole('dialog', { name: 'Skip this step?' });
    fireEvent.change(within(dialog).getByLabelText('Reason for skipping'), { target: { value: 'short' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Skip step' }));
    expect(within(dialog).getByText('Give a reason of at least 10 characters.')).toBeInTheDocument();
    expect(called(api, 'skipStep')).toHaveLength(0);

    fireEvent.change(within(dialog).getByLabelText('Reason for skipping'), { target: { value: 'Not wanted at this site' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Skip step' }));
    expect(await screen.findByText(/Skipped by Ravi, .*Reason: Not wanted at this site/)).toBeInTheDocument();
    expect(screen.getByText('Skipped')).toBeInTheDocument();
    expect(screen.getByText('2 of 3 steps done')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Skip|undo/i })).not.toBeInTheDocument();
    expect(screen.getByText('Next one').closest('li')).toHaveAttribute('aria-current', 'step');
  });

  it('offers no Skip on a normal step or on one that is started', async () => {
    await open([{ title: 'Select features', settings: OPTIONAL, state: 'awaiting_evidence' }]);
    expect(screen.queryByRole('button', { name: 'Skip' })).not.toBeInTheDocument();
  });

  it('gives a handed-over engineer no name box, upload or Skip', async () => {
    await open([{ title: 'Define server name', settings: { ...NAMED, ...OPTIONAL, asksServerName: true }, serverName: 'DC01' }], {
      handedOver: true,
    });
    expect(screen.getByText('DC01')).toBeInTheDocument();
    expect(screen.queryByLabelText('Server name')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Skip|Save name|Upload/ })).not.toBeInTheDocument();
  });
});

describe("the Admin's view", () => {
  it('shows the saved name, the skip with its reason and the evidence by field, with nothing to enter', async () => {
    const { api, project } = await setup([
      { title: 'Define server name', settings: NAMED, serverName: 'ACME-DC01', state: 'complete' },
      {
        title: 'Select features',
        settings: OPTIONAL,
        state: 'complete',
        skippedAt: 0,
        skippedByName: 'Ravi',
        skipReason: 'Not wanted here',
      },
      { title: 'Components check', settings: SLOTS, state: 'awaiting_evidence', evidence: [file('e1', 'raid'), file('old', null)] },
    ]);
    renderApp(<AdminChecklists snapshot={{ project, modules: [{ id: 'm', moduleType: 'server' }], lines: [] }} />, { api });
    expect(await screen.findByText('ACME-DC01', {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText(/Skipped by Ravi, .*Reason: Not wanted here/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Show evidence and comments for Components check' }));
    expect(within(screen.getByRole('region', { name: 'RAID' })).getByRole('button', { name: 'Download e1.png' })).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Other' })).getByText('old.png')).toBeInTheDocument();
    expect(screen.queryByLabelText('Server name')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Skip|Save name|Upload files/ })).not.toBeInTheDocument();
  });
});
