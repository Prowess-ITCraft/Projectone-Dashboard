import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { ADMIN, makeApi, renderApp } from '@/test/providers.jsx';
import AdminChecklists from './AdminChecklists';

const MODULES = [
  { id: 'm-server', moduleType: 'server' },
  { id: 'm-fw', moduleType: 'firewall' },
  { id: 'm-nas', moduleType: 'nas' },
];

async function setup({ status = 'in_progress', draftOptions } = {}) {
  const api = makeApi({ sops: { new: [{ title: 'Rack it' }] }, draftOptions });
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  const draft = api.addChecklist(project.id, { moduleRef: 'm-fw', moduleType: 'firewall' });
  api.addStep(project.id, {
    checklistId: draft.id,
    title: 'Mount',
    sopStepId: 'sop-1',
    sopVersionId: 'v1',
    evidenceHint: 'Photo of the rack',
    settings: { optional: true },
  });
  api.addStep(project.id, {
    checklistId: draft.id,
    title: 'Cable',
    instructions: 'Label both ends',
    addedByName: 'Ravi',
    addedAt: 0,
    addReason: 'Needed on this site',
  });
  api.addStep(project.id, { checklistId: draft.id, title: 'Rules', phase: 'configuration' });
  const live = api.addChecklist(project.id, { moduleRef: 'm-nas', moduleType: 'nas', status: 'published' });
  api.addStep(project.id, {
    checklistId: live.id,
    title: 'Create volume',
    state: 'complete',
    progress: 100,
    completedByName: 'Ravi',
    completedAt: 0,
    evidence: [{ id: 'ev1', name: 'volume.png', mediaType: 'image/png', size: 4, uploadedByName: 'Ravi', uploadedAt: 0 }],
    comments: [{ id: 'c1', body: 'Used RAID 5', authorName: 'Ravi', createdAt: 0 }],
  });
  api.addStep(project.id, { checklistId: live.id, title: 'Create shares' });
  const snapshot = { project: { ...project, status }, modules: MODULES, lines: [] };
  return { api, project, draft, live, snapshot };
}

const show = (ctx) => renderApp(<AdminChecklists snapshot={ctx.snapshot} />, { api: ctx.api });
const block = (name) => screen.findByRole('region', { name });
const called = (ctx, name) => ctx.api.server.calls.filter((c) => c[0] === name);
const click = (scope, name) => fireEvent.click(within(scope).getByRole('button', { name }));
const answer = (name) => click(screen.getByRole('alertdialog'), name);
const ready = (scope, name) => waitFor(() => expect(within(scope).getByRole('button', { name })).toBeEnabled());

describe("the Admin's checklists", () => {
  // jsdom has no object URLs
  const { createObjectURL, revokeObjectURL } = URL;
  beforeAll(() => {
    URL.createObjectURL = () => 'blob:evidence';
    URL.revokeObjectURL = () => {};
  });
  afterAll(() => {
    Object.assign(URL, { createObjectURL, revokeObjectURL });
  });

  it('shows one block per component with its state', async () => {
    show(await setup());
    expect(within(await block('Server')).getByText('No checklist')).toBeInTheDocument();
    expect(within(await block('Firewall')).getByText('Draft')).toBeInTheDocument();
    expect(within(await block('NAS')).getByText('Published')).toBeInTheDocument();
  });

  it('shows a draft by phase with instructions, evidence hint, optional tag and who added a step', async () => {
    show(await setup());
    const draft = await block('Firewall');
    const install = within(draft).getByRole('region', { name: 'Installation steps for Firewall' });
    expect(within(install).getByText('Label both ends')).toBeInTheDocument();
    expect(within(install).getByText('Evidence: Photo of the rack')).toBeInTheDocument();
    expect(await within(install).findByText('optional')).toBeInTheDocument();
    expect(within(install).getByText(/Added by Ravi, .*Reason: Needed on this site/)).toBeInTheDocument();
    const config = within(draft).getByRole('region', { name: 'Configuration steps for Firewall' });
    expect(within(config).getByText('Rules')).toBeInTheDocument();
  });

  it('generates a draft for the module', async () => {
    const ctx = await setup();
    show(ctx);
    await ready(await block('Server'), 'Generate checklist');
    click(await block('Server'), 'Generate checklist');
    await waitFor(async () => expect(within(await block('Server')).getByText('Draft')).toBeInTheDocument());
    expect(called(ctx, 'generateChecklist')).toEqual([['generateChecklist', ctx.project.id, 'm-server', 'new']]);
  });

  describe('the Hyper-V choice', () => {
    const asks = (suggested) => ({ server: [{ key: 'hyper_v', suggested, matched: suggested ? 'VM' : null }] });
    const choice = (scope) => within(scope).findByRole('group', { name: 'Hyper-V needed for Server?' });
    const pressed = (group, name) => within(group).getByRole('button', { name }).getAttribute('aria-pressed');
    const generate = async (ctx) => {
      click(await block('Server'), 'Generate checklist');
      await waitFor(() => expect(called(ctx, 'generateChecklist')).toHaveLength(1));
      return called(ctx, 'generateChecklist')[0].at(-1);
    };

    it('is No unless chosen, is sent as chosen and is shown in the draft', async () => {
      const ctx = await setup({ draftOptions: asks(false) });
      show(ctx);
      const group = await choice(await block('Server'));
      expect(pressed(group, 'No')).toBe('true');
      expect(screen.queryByText(/Suggested because/)).not.toBeInTheDocument();
      expect(await generate(ctx)).toEqual({ hyper_v: false });
      expect(await within(await block('Server')).findByText('Hyper-V: not included (chosen by Admin when generated)')).toBeInTheDocument();
    });

    it('is pre-selected Yes with a note when the PI suggests it', async () => {
      const ctx = await setup({ draftOptions: asks(true) });
      show(ctx);
      const server = await block('Server');
      expect(pressed(await choice(server), 'Yes')).toBe('true');
      expect(within(server).getByText(/Suggested because the PI has a line with VM\./)).toBeInTheDocument();
      expect(await generate(ctx)).toEqual({ hyper_v: true });
      expect(await within(await block('Server')).findByText('Hyper-V: included')).toBeInTheDocument();
    });

    it.each([
      ['VMs', 0, "Suggested because line 12 says '...includes 2 VMs...'."],
      ['VMs', 1, "Suggested because line 12 says '...includes 2 VMs...' and 1 more."],
      ['Hyper-V', 0, "Suggested because line 12 says 'Hyper-V'."],
    ])('names the line that suggested it (%s, %i more)', async (word, more, note) => {
      const source = { line: 12, word, snippet: '...includes 2 VMs...' };
      show(await setup({ draftOptions: { server: [{ key: 'hyper_v', suggested: true, matched: word, source, more }] } }));
      const server = await block('Server');
      expect(pressed(await choice(server), 'Yes')).toBe('true');
      expect(within(server).getByText((text) => text.includes(note))).toBeInTheDocument();
      expect(within(server).queryByText(/the PI has a line with/)).not.toBeInTheDocument();
    });

    it('lets the Admin switch a suggestion off', async () => {
      const ctx = await setup({ draftOptions: asks(true) });
      show(ctx);
      click(await choice(await block('Server')), 'No');
      expect(await generate(ctx)).toEqual({ hyper_v: false });
    });

    it('is not asked for a component without conditional steps, or for a work type without them', async () => {
      show(await setup({ draftOptions: asks(false) }));
      const server = await block('Server');
      await choice(server);
      expect(screen.getAllByRole('group', { name: /Hyper-V needed/ })).toHaveLength(1);
      fireEvent.change(within(server).getByLabelText('Work type for Server'), { target: { value: 'existing' } });
      await within(server).findByText('Reconfiguration steps for this module are not available yet');
      expect(within(server).queryByRole('group', { name: /Hyper-V needed/ })).not.toBeInTheDocument();
    });
  });

  describe('the options of a firewall or NAS checklist', () => {
    const VPN = {
      key: 'vpn',
      label: 'VPN needed?',
      suggested: true,
      matched: 'SSL VPN',
      source: { line: 2, word: 'SSL VPN', snippet: '...SSL VPN...' },
      more: 0,
    };
    const BANDWIDTH = { key: 'bandwidth', label: 'Bandwidth allocation needed?', suggested: false, matched: null, source: null, more: 0 };
    const group = (scope, name) => within(scope).findByRole('group', { name: `${name} (Server)` });
    const pressed = (g, name) => within(g).getByRole('button', { name }).getAttribute('aria-pressed');

    it('asks each option with its own question, pre-selected from the PI with the reason, and sends every answer', async () => {
      const ctx = await setup({ draftOptions: { server: [VPN, BANDWIDTH] } });
      show(ctx);
      const server = await block('Server');
      expect(pressed(await group(server, 'VPN needed?'), 'Yes')).toBe('true');
      expect(pressed(await group(server, 'Bandwidth allocation needed?'), 'No')).toBe('true');
      expect(within(server).getByText(/Suggested because line 2 says '...SSL VPN...'/)).toBeInTheDocument();
      expect(within(server).queryByRole('group', { name: /Hyper-V needed/ })).not.toBeInTheDocument();
      click(await group(server, 'Bandwidth allocation needed?'), 'Yes');
      click(await group(server, 'VPN needed?'), 'No');
      click(server, 'Generate checklist');
      await waitFor(() => expect(called(ctx, 'generateChecklist')).toHaveLength(1));
      expect(called(ctx, 'generateChecklist')[0].at(-1)).toEqual({ vpn: false, bandwidth: true });
      const shown = await block('Server');
      expect(await within(shown).findByText('VPN: not included (chosen by Admin when generated)')).toBeInTheDocument();
      expect(within(shown).getByText('Bandwidth allocation: included')).toBeInTheDocument();
    });

    it('keeps Hyper-V and the other options apart', async () => {
      const hyperV = { key: 'hyper_v', suggested: true, matched: 'VM' };
      const ctx = await setup({ draftOptions: { server: [hyperV, VPN] } });
      show(ctx);
      const server = await block('Server');
      await within(server).findByRole('group', { name: 'Hyper-V needed for Server?' });
      expect(await group(server, 'VPN needed?')).toBeInTheDocument();
      click(server, 'Generate checklist');
      await waitFor(() => expect(called(ctx, 'generateChecklist')).toHaveLength(1));
      expect(called(ctx, 'generateChecklist')[0].at(-1)).toEqual({ hyper_v: true, vpn: true });
    });
  });

  it('says clearly when no SOP matches', async () => {
    const ctx = await setup();
    delete ctx.api.server.sops.new;
    show(ctx);
    const server = await block('Server');
    await ready(server, 'Generate checklist');
    click(server, 'Generate checklist');
    expect(await within(server).findByRole('alert')).toHaveTextContent('No published SOP matches Server');
    expect(within(server).getByText('No checklist')).toBeInTheDocument();
  });

  it('reorders draft steps with the buttons and by dragging, inside a phase only', async () => {
    const ctx = await setup();
    show(ctx);
    const draft = await block('Firewall');
    const item = (title) =>
      within(draft)
        .getByRole('button', { name: `Edit ${title}` })
        .closest('li');
    const idOf = (title) => ctx.api.server.steps[ctx.project.id].find((s) => s.title === title).id;
    click(draft, 'Move down Mount');
    await waitFor(() => expect(called(ctx, 'reorderSteps')).toHaveLength(1));
    expect(called(ctx, 'reorderSteps')[0]).toEqual([
      'reorderSteps',
      ctx.project.id,
      ctx.draft.id,
      [idOf('Cable'), idOf('Mount'), idOf('Rules')],
    ]);
    await waitFor(() => expect(within(draft).getByRole('button', { name: 'Move up Cable' })).toBeDisabled());

    await waitFor(() => expect(item('Mount')).toHaveAttribute('draggable', 'true'));
    fireEvent.dragStart(item('Mount'));
    fireEvent.drop(item('Rules')); // another phase: nothing happens
    expect(called(ctx, 'reorderSteps')).toHaveLength(1);
    fireEvent.dragStart(item('Mount'));
    fireEvent.drop(item('Cable'));
    await waitFor(() => expect(called(ctx, 'reorderSteps')).toHaveLength(2));
  });

  it('adds, edits and deletes draft steps', async () => {
    const ctx = await setup();
    show(ctx);
    const draft = await block('Firewall');
    click(draft, 'Add a step');
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Update firmware' } });
    click(screen.getByRole('dialog'), 'Add step');
    expect(await within(draft).findByText('Update firmware')).toBeInTheDocument();

    await ready(draft, 'Edit Rules');
    click(draft, 'Edit Rules');
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Base rules' } });
    click(screen.getByRole('dialog'), 'Save step');
    expect(await within(draft).findByText('Base rules')).toBeInTheDocument();

    await ready(draft, 'Delete Base rules');
    click(draft, 'Delete Base rules');
    answer('Delete step');
    await waitFor(() => expect(within(draft).queryByText('Base rules')).not.toBeInTheDocument());
  });

  it('publishes only after the confirmation', async () => {
    const ctx = await setup();
    show(ctx);
    const draft = await block('Firewall');
    click(draft, 'Publish');
    answer('Cancel');
    expect(called(ctx, 'publishChecklist')).toHaveLength(0);
    click(draft, 'Publish');
    answer('Publish');
    await waitFor(async () => expect(within(await block('Firewall')).getByText('Published')).toBeInTheDocument());
  });

  it('warns that hand-made changes are lost before discarding a draft', async () => {
    const ctx = await setup();
    show(ctx);
    click(await block('Firewall'), 'Discard draft');
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Steps you added or edited by hand in this draft will be lost.');
    expect(called(ctx, 'discardChecklist')).toHaveLength(0);
  });

  it('discards a draft only after the confirmation', async () => {
    const ctx = await setup();
    show(ctx);
    click(await block('Firewall'), 'Discard draft');
    expect(called(ctx, 'discardChecklist')).toHaveLength(0);
    answer('Discard draft');
    await waitFor(async () => expect(within(await block('Firewall')).getByText('No checklist')).toBeInTheDocument());
  });

  it.each([
    [403, 'Only an Admin can change the checklist.'],
    [409, 'This checklist is already published.'],
  ])('shows a %i refusal and reads the data again', async (status, message) => {
    const ctx = await setup();
    show(ctx);
    const draft = await block('Firewall');
    ctx.api.server.failNext = { message, code: 'refused', status };
    click(draft, 'Publish');
    answer('Publish');
    expect(await within(draft).findByRole('alert')).toHaveTextContent(`${message} The information on this page has been refreshed.`);
    expect(called(ctx, 'refresh')).toHaveLength(1);
  });

  it('shows progress, completion, evidence and comments of a published checklist, and resets a started step', async () => {
    const ctx = await setup();
    show(ctx);
    const live = await block('NAS');
    expect(within(live).getByText('1 of 2 steps done, 0 in progress, 1 pending (50%)')).toBeInTheDocument();
    expect(within(live).getByText(/100% done\. Completed by Ravi/)).toBeInTheDocument();
    expect(within(live).queryByRole('button', { name: 'Reset Create shares' })).not.toBeInTheDocument();
    expect(within(live).queryByRole('button', { name: /^(Delete|Move)/ })).not.toBeInTheDocument();

    // it waits for review, so its evidence and comments are open already
    expect(within(live).getByText('Used RAID 5')).toBeInTheDocument();
    expect(within(live).getByRole('button', { name: 'Download volume.png' })).toBeInTheDocument();
    click(live, 'View volume.png');
    expect(await within(screen.getByRole('dialog')).findByRole('img', { name: 'volume.png' })).toBeInTheDocument();
    expect(called(ctx, 'getEvidenceViewBlob')).toHaveLength(1);
    click(screen.getByRole('dialog'), 'Close');

    // a finished step is reviewed, never reset; one that was started can be
    expect(within(live).queryByRole('button', { name: 'Reset Create volume' })).not.toBeInTheDocument();
    ctx.api.server.steps[ctx.project.id].find((s) => s.title === 'Create shares').state = 'awaiting_evidence';
    ctx.api.refresh();
    fireEvent.click(await within(live).findByRole('button', { name: 'Reset Create shares' }));
    expect(called(ctx, 'resetStep')).toHaveLength(0);
    answer('Reset step');
    await waitFor(() => expect(within(live).getByText('1 of 2 steps done, 0 in progress, 1 pending (50%)')).toBeInTheDocument());
  });

  it('disables every write button, with the reason, when the project is not in progress', async () => {
    const ctx = await setup({ status: 'on_hold' });
    show(ctx);
    await block('Server');
    const buttons = screen.getAllByRole('button', {
      name: /^(Generate checklist|Add a step|Publish|Discard draft|Edit |Delete |Move |Reset )/,
    });
    expect(buttons.length).toBeGreaterThan(8);
    buttons.forEach((b) => {
      expect(b).toBeDisabled();
      expect(b.getAttribute('title')).toMatch(/on hold/);
    });
    expect(screen.getByText(/Checklists can be read but not changed/)).toBeInTheDocument();
  });
});
