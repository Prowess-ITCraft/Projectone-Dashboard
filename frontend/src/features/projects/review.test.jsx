import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import AdminChecklists from './AdminChecklists';

const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const SESSION = { ...ACCOUNT, mustChangePassword: false };
const WHY = 'The photo is not readable';
const file = (id) => ({ id, name: `${id}.png`, mediaType: 'image/png', size: 4, uploadedByName: 'Ravi', uploadedAt: 0, attempt: 1 });
const finished = (evidence) => ({ state: 'complete', progress: 100, completedByName: 'Ravi', completedAt: 0, evidence: [file(evidence)] });

/* A published NAS checklist: two finished steps and one still open */
async function setup({ status = 'in_progress' } = {}) {
  const api = makeApi({ users: [ACCOUNT] });
  api.server.me = ACCOUNT;
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  api.assign(project.id, ENGINEER.id);
  const list = api.addChecklist(project.id, { moduleRef: 'm-nas', moduleType: 'nas', modulePosition: 0, status: 'published' });
  const add = (title, more) => api.addStep(project.id, { checklistId: list.id, title, ...more });
  const steps = [add('Fit the drives', finished('drives')), add('Create volume', finished('volume')), add('Create shares')];
  const snapshot = { project: { ...project, status }, modules: [{ id: 'm-nas', moduleType: 'nas' }], lines: [] };
  return { api, project, list, steps, snapshot };
}

const asAdmin = (ctx) => renderApp(<AdminChecklists snapshot={ctx.snapshot} />, { api: ctx.api });
const asEngineer = (ctx) =>
  renderApp(<App />, {
    path: `/projects/${ctx.project.id}/checklist/${ctx.list.id}`,
    api: ctx.api,
    actor: ENGINEER,
    session: SESSION,
  });
const row = async (title) => (await screen.findByText(title, { selector: '.ck-title' })).closest('li');
const click = (scope, name) => fireEvent.click(within(scope).getByRole('button', { name }));
const called = (ctx, name) => ctx.api.server.calls.filter((c) => c[0] === name);
const giveReason = (dialog, label, reason) => {
  fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: reason } });
  click(dialog, label);
};

describe("the Admin's review", () => {
  it('shows what waits, with the evidence open beside Approve and Reject, apart from the progress', async () => {
    const ctx = await setup();
    asAdmin(ctx);
    const step = await row('Create volume');
    expect(within(step).getByText('Waiting for review')).toBeInTheDocument();
    expect(within(step).getByRole('button', { name: 'View volume.png' })).toBeInTheDocument();
    expect(within(step).getByRole('button', { name: 'Approve Create volume' })).toBeEnabled();
    expect(within(step).getByRole('button', { name: 'Reject Create volume' })).toBeEnabled();
    expect(within(step).queryByRole('button', { name: 'Reset Create volume' })).not.toBeInTheDocument();
    expect(screen.getByText('2 of 3 steps done, 0 in progress, 1 pending (67%)')).toBeInTheDocument();
    expect(screen.getByText('Review: 0 of 3 approved, 2 waiting, 0 sent back')).toBeInTheDocument();
    expect(screen.getByText('2 waiting for review')).toBeInTheDocument();
    // the summary at the top leads to the checklist on the same page
    const scrolled = [];
    Element.prototype.scrollIntoView = function scrollIntoView() {
      scrolled.push(this.getAttribute('aria-label'));
    };
    fireEvent.click(screen.getByRole('button', { name: 'NAS (2)' }));
    delete Element.prototype.scrollIntoView;
    expect(scrolled).toEqual(['NAS']);
    const open = await row('Create shares');
    expect(within(open).queryByRole('button', { name: /^(Approve|Reject|Undo)/ })).not.toBeInTheDocument();
  });

  it('approves one step, and undoes it only with a reason', async () => {
    const ctx = await setup();
    asAdmin(ctx);
    click(await row('Create volume'), 'Approve Create volume');
    await screen.findByText(/^Approved by Asha/);
    expect(called(ctx, 'approveStep')[0].slice(2)).toEqual([ctx.steps[1].id, 1]);

    click(await row('Create volume'), 'Undo approval Create volume');
    const dialog = screen.getByRole('dialog', { name: 'Undo this approval?' });
    click(dialog, 'Undo approval');
    expect(within(dialog).getByText('A reason is required.')).toBeInTheDocument();
    expect(called(ctx, 'undoApproval')).toHaveLength(0);
    giveReason(dialog, 'Undo approval', 'Wrong step');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    const step = await row('Create volume');
    expect(await within(step).findByText('Waiting for review')).toBeInTheDocument();
    expect(within(step).getByText(/^Approval undone by Asha.*Reason: Wrong step$/)).toBeInTheDocument();
  });

  it('sends a step back with a reason and keeps the old file in the history', async () => {
    const ctx = await setup();
    asAdmin(ctx);
    click(await row('Create volume'), 'Reject Create volume');
    giveReason(screen.getByRole('dialog', { name: 'Send this step back?' }), 'Send back', WHY);
    const step = await row('Create volume');
    expect(await within(step).findByText('Sent back')).toBeInTheDocument();
    expect(within(step).getByText(`Reason: ${WHY}`)).toBeInTheDocument();
    expect(called(ctx, 'rejectStep')[0].slice(2)).toEqual([ctx.steps[1].id, 1, WHY]);
    const history = within(step).getByLabelText('History of Create volume').closest('details');
    expect(within(history).getByText('Try 1')).toBeInTheDocument();
    expect(within(history).getByRole('button', { name: 'View volume.png' })).toBeInTheDocument();
  });

  it('approves all waiting steps after a confirmation, and only those', async () => {
    const ctx = await setup();
    asAdmin(ctx);
    fireEvent.click(await screen.findByRole('button', { name: 'Approve all (2)' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Approve 2 steps?' });
    expect(called(ctx, 'approveAll')).toHaveLength(0);
    click(dialog, 'Approve all');
    await screen.findByText('Review: 2 of 3 approved, 0 waiting, 0 sent back');
    expect(called(ctx, 'approveAll')[0][3]).toEqual([ctx.steps[0].id, ctx.steps[1].id]);
    expect(screen.queryByRole('button', { name: /^Approve all/ })).not.toBeInTheDocument();
    expect(screen.queryByText('Approved', { selector: '.card-head *' })).not.toBeInTheDocument(); // one step is still open
  });

  it('says so when someone else decided first, and shows the current state', async () => {
    const ctx = await setup();
    asAdmin(ctx);
    const step = await row('Create volume');
    ctx.steps[1].attempt = 2; // sent back and done again meanwhile
    click(step, 'Approve Create volume');
    expect(await screen.findByText(/done again since you opened it.*has been refreshed/)).toBeInTheDocument();
    expect(ctx.steps[1].reviewStatus).toBeUndefined();
  });

  it('offers no decision while the project is not in progress', async () => {
    const ctx = await setup({ status: 'on_hold' });
    ctx.steps[0].reviewStatus = 'approved';
    asAdmin(ctx);
    await row('Create volume');
    const buttons = screen.getAllByRole('button', { name: /^(Approve|Reject|Undo approval)/ });
    expect(buttons).toHaveLength(4);
    buttons.forEach((b) => expect(b).toBeDisabled());
  });
});

describe('the step numbers', () => {
  const numbers = () => [...document.querySelectorAll('.ck-step')].map((li) => li.querySelector('.ck-num').textContent);
  const withTwoPhases = async (status) => {
    const ctx = await setup();
    ctx.list.status = status;
    for (const title of ['Join the domain', 'Test a restore'])
      ctx.api.addStep(ctx.project.id, { checklistId: ctx.list.id, title, phase: 'configuration' });
    return ctx;
  };

  it.each(['published', 'draft'])('run on through both phases for the Admin (%s)', async (status) => {
    asAdmin(await withTwoPhases(status));
    await screen.findByText('Test a restore');
    expect(numbers()).toEqual(['1', '2', '3', '4', '5']);
  });

  it('are the same for the engineer', async () => {
    asEngineer(await withTwoPhases('published'));
    await screen.findByText('Test a restore');
    expect(numbers()).toEqual(['1', '2', '3', '4', '5']);
  });
});

describe("the engineer's side of the review", () => {
  it('shows the status of each step and no decision buttons', async () => {
    const ctx = await setup();
    await ctx.api.approveStep(ctx.project.id, ctx.steps[0].id, 1);
    asEngineer(ctx);
    expect(within(await row('Fit the drives')).getByText('Approved')).toBeInTheDocument();
    expect(within(await row('Create volume')).getByText('Waiting for review')).toBeInTheDocument();
    expect(screen.getByText('Review: 1 of 3 approved, 1 waiting, 0 sent back')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^(Approve|Reject|Undo approval)/ })).not.toBeInTheDocument();
  });

  it('opens a step that was sent back, with the reason, while the next step stays open too', async () => {
    const ctx = await setup();
    await ctx.api.rejectStep(ctx.project.id, ctx.steps[0].id, 1, WHY);
    asEngineer(ctx);
    const step = await row('Fit the drives');
    expect(within(step).getByText('Sent back')).toBeInTheDocument();
    expect(within(step).getByText(`Reason: ${WHY}`)).toBeInTheDocument();
    expect(within(step).getByRole('button', { name: 'Complete' })).toBeDisabled(); // the old file does not count
    expect(within(step).getByText('Add at least one evidence file to complete this step.')).toBeInTheDocument();
    expect(within(step).queryByRole('button', { name: /^Remove/ })).not.toBeInTheDocument();
    expect(within(await row('Create shares')).getByText('Current step')).toBeInTheDocument();

    const input = step.querySelector('input[type="file"]:not([capture])');
    fireEvent.change(input, { target: { files: [new File(['x'], 'new.png', { type: 'image/png' })] } });
    await within(step).findByRole('button', { name: 'View new.png' });
    await waitFor(() => expect(within(step).getByRole('button', { name: 'Complete' })).toBeEnabled());
    click(step, 'Complete');
    expect(await within(step).findByText('Waiting for review')).toBeInTheDocument();
    expect(ctx.steps[0]).toMatchObject({ state: 'complete', reviewStatus: 'waiting', attempt: 2 });
  });

  it('lets a past engineer see the review but change nothing', async () => {
    const ctx = await setup();
    await ctx.api.rejectStep(ctx.project.id, ctx.steps[0].id, 1, WHY);
    ctx.api.server.assignments = [];
    ctx.api.server.handedOver.add(ctx.project.id);
    asEngineer(ctx);
    const step = await row('Fit the drives');
    expect(within(step).getByText(`Reason: ${WHY}`)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^(Complete|Skip|Upload|Take photo|Remove|Approve|Reject)/ })).not.toBeInTheDocument();
  });
});
