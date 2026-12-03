import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { ADMIN, makeApi, renderApp } from '@/test/providers.jsx';
import AdminChecklists from './AdminChecklists';

const MODULES = [
  { id: 'm-server', moduleType: 'server' },
  { id: 'm-fw', moduleType: 'firewall' },
  { id: 'm-nas', moduleType: 'nas' },
];

async function setup({ status = 'in_progress' } = {}) {
  const api = makeApi({ sops: { new: [{ title: 'Rack it' }] } });
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  const draft = api.addChecklist(project.id, { moduleRef: 'm-fw', moduleType: 'firewall' });
  api.addStep(project.id, {
    checklistId: draft.id,
    title: 'Mount',
    sopStepId: 'sop-1',
    sopVersionId: 'v1',
    evidenceHint: 'Photo of the rack',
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
  api.server.optional = ['sop-1'];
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
    click(await block('Server'), 'Generate checklist');
    await waitFor(async () => expect(within(await block('Server')).getByText('Draft')).toBeInTheDocument());
    expect(called(ctx, 'generateChecklist')).toEqual([['generateChecklist', ctx.project.id, 'm-server', 'new']]);
  });

  it('says clearly when no SOP matches', async () => {
    show(await setup());
    const server = await block('Server');
    fireEvent.change(within(server).getByLabelText('Work type for Server'), { target: { value: 'existing' } });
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

    click(live, 'Show evidence and comments for Create volume');
    expect(within(live).getByText('Used RAID 5')).toBeInTheDocument();
    expect(within(live).getByRole('button', { name: 'Download volume.png' })).toBeInTheDocument();
    click(live, 'View volume.png');
    expect(await within(screen.getByRole('dialog')).findByRole('img', { name: 'volume.png' })).toBeInTheDocument();
    expect(called(ctx, 'getEvidenceViewBlob')).toHaveLength(1);
    click(screen.getByRole('dialog'), 'Close');

    click(live, 'Reset Create volume');
    expect(called(ctx, 'resetStep')).toHaveLength(0);
    answer('Reset step');
    await waitFor(() => expect(within(live).getByText('0 of 2 steps done, 0 in progress, 2 pending (0%)')).toBeInTheDocument());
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
