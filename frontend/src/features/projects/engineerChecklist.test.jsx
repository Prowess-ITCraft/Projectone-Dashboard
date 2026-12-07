import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const OWN = { addedById: ENGINEER.id, addedByName: 'Ravi', addedAt: 0, addReason: 'The rack needs earthing' };
const STEPS = [{ title: 'Rack the server' }, { title: 'Cable the server' }, { title: 'Install the OS', phase: 'configuration' }];
const NOT_ASSIGNED = 'This project is no longer assigned to you. You can view it only.';
const WRITES = /^(Complete$|Set back|Take photo|Upload files|Add comment|Add a step|Move up|Move down|Delete|Remove)/;

async function setup(steps = STEPS, { handedOver = false, removed = false, status = null } = {}) {
  const api = makeApi({ users: [ACCOUNT] });
  api.server.me = ACCOUNT;
  const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
  if (handedOver) api.server.handedOver.add(project.id);
  else if (removed) api.server.removed.add(project.id);
  else api.assign(project.id, ENGINEER.id);
  if (status) api.server.statuses[project.id] = status;
  const live = api.addChecklist(project.id, { status: 'published', moduleType: 'server' });
  steps.forEach((s) => api.addStep(project.id, { checklistId: live.id, ...s }));
  api.server.lines[project.id] = [
    {
      id: 'l1',
      number: 1,
      description: 'Firewall appliance',
      quantity: 2,
      kind: 'product',
      module: 'network_firewall',
      pairing: null,
      rate: 4999,
      total: 9998,
    },
  ];
  return { api, project, live };
}

const open = async (ctx, path = `/projects/${ctx.project.id}/checklist`) => {
  renderApp(<App />, { path, api: ctx.api, actor: ENGINEER, session: SESSION });
  await screen.findByRole('heading', { level: 1, name: 'Site Co' });
};
const titles = () => [...document.querySelectorAll('.ck-title')].map((e) => e.firstChild.textContent);
const itemOf = async (title) => {
  await waitFor(() => expect(titles()).toContain(title));
  return [...document.querySelectorAll('.ck-title')].find((e) => e.firstChild.textContent === title).closest('li');
};
const png = (name = 'rack.png') => new File([new Uint8Array([137, 80, 78, 71])], name, { type: 'image/png' });
const called = (ctx, name) => ctx.api.server.calls.filter((c) => c[0] === name);
const enabled = (name) => waitFor(() => expect(screen.getByRole('button', { name })).toBeEnabled());

describe('the engineer project page', () => {
  it('shows only the Order lines and Checklist tabs and sends other tabs back to the Checklist', async () => {
    const ctx = await setup();
    await open(ctx, `/projects/${ctx.project.id}/documents`);
    const tabs = within(screen.getByRole('navigation', { name: 'Project sections' })).getAllByRole('link');
    expect(tabs.map((t) => t.textContent.replace(/\d+$/, ''))).toEqual(['Order lines', 'Checklist']);
    expect(await screen.findByRole('region', { name: 'Server' })).toBeInTheDocument();
    expect(screen.queryByText(NOT_ASSIGNED)).not.toBeInTheDocument();
  });

  it.each(['coverage', 'modules'])('redirects the %s tab to the Checklist', async (tab) => {
    const ctx = await setup();
    await open(ctx, `/projects/${ctx.project.id}/${tab}`);
    expect(await screen.findByRole('region', { name: 'Server' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /^Checklist/ })).toHaveAttribute('aria-current', 'page');
    expect(screen.queryByRole('link', { name: /Coverage|Modules/ })).not.toBeInTheDocument();
  });

  it('shows the order lines as a read only table with no money and no edit controls', async () => {
    const ctx = await setup();
    await open(ctx, `/projects/${ctx.project.id}/lines`);
    const table = await screen.findByRole('table', { name: 'Order lines' });
    expect(
      within(table)
        .getAllByRole('columnheader')
        .map((c) => c.textContent),
    ).toEqual(['Line', 'Description', 'Quantity', 'Kind', 'Module', 'Pairing']);
    expect(within(table).getByText('Firewall appliance')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Add a line|Run the rules again|Confirm|Edit|Delete|Remove/ })).not.toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/rate|price|total|4,?999|9,?998|₹/i);
  });
});

describe('the engineer checklist', () => {
  it('shows only published checklists, with progress and steps grouped by phase', async () => {
    const ctx = await setup([{ title: 'Rack the server', state: 'complete', completedByName: 'Ravi', completedAt: 0 }, ...STEPS.slice(1)]);
    const draft = ctx.api.addChecklist(ctx.project.id, { status: 'draft', moduleType: 'storage' });
    ctx.api.addStep(ctx.project.id, { checklistId: draft.id, title: 'Secret draft step' });
    await open(ctx);
    const block = await screen.findByRole('region', { name: 'Server' });
    expect(within(block).getByText('1 of 3 steps done')).toBeInTheDocument();
    expect(within(block).getByRole('region', { name: 'Installation steps for Server' })).toBeInTheDocument();
    expect(within(block).getByRole('region', { name: 'Configuration steps for Server' })).toBeInTheDocument();
    expect(screen.queryByText('Secret draft step')).not.toBeInTheDocument();
    expect(screen.getAllByRole('progressbar')).toHaveLength(1);
    expect(await itemOf('Rack the server')).toHaveTextContent(/Completed by Ravi, /);
  });

  it('highlights the current step and locks later ones with the reason', async () => {
    const ctx = await setup();
    await open(ctx);
    expect(await itemOf('Rack the server')).toHaveAttribute('aria-current', 'step');
    const second = await itemOf('Cable the server');
    expect(second).toHaveClass('locked');
    expect(second).toHaveTextContent('Finish step 1 first');
    expect(within(second).queryByRole('button', { name: 'Complete' })).not.toBeInTheDocument();
    expect(await itemOf('Install the OS')).toHaveTextContent('Finish step 2 first');
  });

  it('keeps Complete disabled until there is evidence, then completes the step', async () => {
    const ctx = await setup();
    await open(ctx);
    const first = await itemOf('Rack the server');
    expect(within(first).getByRole('button', { name: 'Complete' })).toBeDisabled();
    expect(first).toHaveTextContent('Add at least one evidence file to complete this step.');
    expect(first).toHaveTextContent('0 of 5 files. JPG, PNG, HEIC or PDF, up to 10 MB each. HEIC photos are saved as JPG.');

    fireEvent.change(within(first).getByTestId('evidence-device'), { target: { files: [png(), png('two.png')] } });
    expect(await screen.findByRole('button', { name: 'View two.png' })).toBeInTheDocument();
    expect(called(ctx, 'completeStep')).toHaveLength(1);
    await enabled('Complete');
    fireEvent.click(screen.getByRole('button', { name: 'Complete' }));
    await waitFor(async () => expect(await itemOf('Rack the server')).toHaveAttribute('data-state', 'complete'));
    expect(await itemOf('Cable the server')).not.toHaveClass('locked');
    expect(screen.getByText('1 of 3 steps done')).toBeInTheDocument();
  });

  it('refuses a wrong file before anything is sent', async () => {
    const ctx = await setup();
    await open(ctx);
    const first = await itemOf('Rack the server');
    fireEvent.change(within(first).getByTestId('evidence-device'), { target: { files: [new File(['x'], 'notes.txt')] } });
    expect(await screen.findByText(/only JPG, PNG, HEIC or PDF files can be added/)).toBeInTheDocument();
    expect(called(ctx, 'completeStep')).toHaveLength(0);
  });

  it('refuses a file over 10 MB before anything is sent', async () => {
    const ctx = await setup();
    await open(ctx);
    const first = await itemOf('Rack the server');
    const big = png('big.png');
    Object.defineProperty(big, 'size', { value: 11 * 1024 * 1024 });
    fireEvent.change(within(first).getByTestId('evidence-device'), { target: { files: [big] } });
    expect(await screen.findByText('big.png is larger than 10 MB.')).toBeInTheDocument();
    expect(called(ctx, 'completeStep')).toHaveLength(0);
    expect(called(ctx, 'addEvidence')).toHaveLength(0);
  });

  it('opens the camera from Take photo', async () => {
    const ctx = await setup();
    await open(ctx);
    const first = await itemOf('Rack the server');
    const camera = within(first).getByTestId('evidence-camera');
    expect(camera).toHaveAttribute('type', 'file');
    expect(camera).toHaveAttribute('capture', 'environment');
    expect(camera).toHaveAttribute('accept', 'image/*');
    const opened = vi.fn();
    camera.addEventListener('click', opened);
    fireEvent.click(within(first).getByRole('button', { name: 'Take photo' }));
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it('lets a file be removed and the step set back to not started while it awaits evidence', async () => {
    const ctx = await setup();
    await open(ctx);
    const first = await itemOf('Rack the server');
    fireEvent.change(within(first).getByTestId('evidence-camera'), { target: { files: [png('photo.png')] } });
    await waitFor(async () => expect(await itemOf('Rack the server')).toHaveAttribute('data-state', 'awaiting_evidence'));

    await enabled('Remove photo.png');
    fireEvent.click(screen.getByRole('button', { name: 'Remove photo.png' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'View photo.png' })).not.toBeInTheDocument());
    expect(called(ctx, 'removeEvidence')).toHaveLength(1);

    await enabled('Set back to not started');
    fireEvent.click(screen.getByRole('button', { name: 'Set back to not started' }));
    const question = screen.getByRole('alertdialog', { name: 'Set this step back to not started?' });
    expect(called(ctx, 'untickStep')).toHaveLength(0);
    fireEvent.click(within(question).getByRole('button', { name: 'Set back' }));
    await waitFor(async () => expect(await itemOf('Rack the server')).toHaveAttribute('data-state', 'pending'));
    expect(screen.queryByRole('button', { name: 'Set back to not started' })).not.toBeInTheDocument();
  });

  it('lets an engineer view evidence but not download it', async () => {
    const evidence = [{ id: 'e1', name: 'done.png', mediaType: 'image/png', size: 4, uploadedByName: 'Ravi', uploadedAt: 0 }];
    const ctx = await setup([{ title: 'Rack the server', state: 'awaiting_evidence', evidence }]);
    // jsdom has no object URLs
    const { createObjectURL, revokeObjectURL } = URL;
    onTestFinished(() => void Object.assign(URL, { createObjectURL, revokeObjectURL }));
    Object.assign(URL, { createObjectURL: () => 'blob:evidence', revokeObjectURL: () => {} });
    await open(ctx);
    fireEvent.click(await screen.findByRole('button', { name: 'View done.png' }));
    expect(await within(screen.getByRole('dialog')).findByRole('img', { name: 'done.png' })).toBeInTheDocument();
    expect(called(ctx, 'getEvidenceViewBlob')).toHaveLength(1);
    expect(screen.queryByRole('button', { name: /Download/ })).not.toBeInTheDocument();
  });

  it('has one Add a step button, beside the sentence about the order, and asks for the component', async () => {
    const ctx = await setup();
    const other = ctx.api.addChecklist(ctx.project.id, { status: 'published', moduleType: 'storage' });
    ctx.api.addStep(ctx.project.id, { checklistId: other.id, title: 'Create volume' });
    await open(ctx);
    const button = await screen.findByRole('button', { name: 'Add a step' });
    expect(button.parentElement).toHaveTextContent('Steps are done in order.');
    fireEvent.click(button);
    const dialog = screen.getByRole('dialog', { name: 'Add a step' });
    const component = within(dialog).getByLabelText('Component');
    expect(component.options).toHaveLength(2);
    fireEvent.change(component, { target: { value: other.id } });
    expect(within(dialog).getByLabelText('Place it after')).toHaveTextContent('After step 1: Create volume');
    expect(within(dialog).getByLabelText('Place it after')).not.toHaveTextContent('Rack the server');
    fireEvent.change(within(dialog).getByLabelText('Title'), { target: { value: 'Label the disks' } });
    fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: 'The disks need labels' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add step' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(called(ctx, 'addOwnStep')[0]).toContain(other.id);
    expect((await itemOf('Label the disks')).closest('section[aria-label^="Installation"]')).not.toBeNull();
  });

  it('locks the evidence of a completed step but still accepts comments', async () => {
    const evidence = [
      { id: 'e1', name: 'done.png', mediaType: 'image/png', size: 4, uploadedByName: 'Ravi', uploadedAt: 0, canRemove: true },
    ];
    const ctx = await setup([{ title: 'Rack the server', state: 'complete', evidence }, ...STEPS.slice(1)]);
    await open(ctx);
    const done = await itemOf('Rack the server');
    fireEvent.click(within(done).getByRole('button', { name: 'Show evidence and comments for Rack the server' }));
    expect(within(done).getByRole('button', { name: 'View done.png' })).toBeInTheDocument();
    expect(within(done).queryByRole('button', { name: /^(Remove|Take photo|Upload files|Complete$|Set back)/ })).not.toBeInTheDocument();
    expect(done.querySelector('input[type="file"]')).toBeNull();

    fireEvent.change(within(done).getByLabelText('Add a comment on Rack the server'), { target: { value: 'Checked after the visit' } });
    fireEvent.click(within(done).getByRole('button', { name: 'Add comment' }));
    expect(await screen.findByText('Checked after the visit')).toBeInTheDocument();
    expect(called(ctx, 'addStepComment')).toHaveLength(1);
  });

  it('requires a reason of at least 10 characters, then adds the step and marks who added it', async () => {
    const ctx = await setup();
    await open(ctx);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a step' }));
    const dialog = screen.getByRole('dialog', { name: 'Add a step' });
    expect(within(dialog).queryByLabelText('Component')).not.toBeInTheDocument(); // one component: nothing to choose
    fireEvent.change(within(dialog).getByLabelText('Title'), { target: { value: 'Earth the rack' } });
    fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: 'short' } });
    expect(within(dialog).getByText('5 characters, at least 10 needed')).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add step' }));
    expect(within(dialog).getByText('Give a reason of at least 10 characters.')).toBeInTheDocument();
    expect(called(ctx, 'addOwnStep')).toHaveLength(0);

    fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: 'The rack needs earthing' } });
    const place = within(dialog).getByLabelText('Place it after');
    fireEvent.change(place, { target: { value: place.options[1].value } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add step' }));
    await waitFor(() => expect(titles()).toEqual(['Rack the server', 'Earth the rack', 'Cable the server', 'Install the OS']));
    expect(await itemOf('Earth the rack')).toHaveTextContent(/Added by Ravi, .*\. Reason: The rack needs earthing/);
  });

  it('never offers a place before a completed step, and shows the refusal from the server', async () => {
    const ctx = await setup([{ title: 'Rack the server', state: 'complete' }, ...STEPS.slice(1)]);
    await open(ctx);
    fireEvent.click(await screen.findByRole('button', { name: 'Add a step' }));
    const dialog = screen.getByRole('dialog', { name: 'Add a step' });
    expect(within(dialog).getByLabelText('Place it after').options[0].textContent).toBe('After step 1: Rack the server');
    ctx.api.server.failNext = { message: 'A step cannot go before a step that is already complete.', status: 409 };
    fireEvent.change(within(dialog).getByLabelText('Title'), { target: { value: 'Earth the rack' } });
    fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: 'The rack needs earthing' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add step' }));
    expect(await within(dialog).findByText(/cannot go before a step that is already complete/)).toBeInTheDocument();
    expect(called(ctx, 'refresh')).toHaveLength(1);
  });

  it('moves and deletes only a step the engineer added', async () => {
    const ctx = await setup([
      ...STEPS.slice(0, 2),
      { title: 'Earth the rack', ...OWN },
      { title: 'Their step', ...OWN, addedById: 'someone-else' },
    ]);
    await open(ctx);
    await itemOf('Earth the rack');
    expect(screen.getAllByRole('button', { name: /^(Move|Delete)/ }).map((b) => b.getAttribute('aria-label'))).toEqual([
      'Move up Earth the rack',
      'Move down Earth the rack',
      'Delete Earth the rack',
    ]);
    expect(screen.queryByRole('button', { name: /Edit/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Move up Earth the rack' }));
    await waitFor(() => expect(titles()).toEqual(['Rack the server', 'Earth the rack', 'Cable the server', 'Their step']));
    await enabled('Move down Earth the rack');
    fireEvent.click(screen.getByRole('button', { name: 'Move down Earth the rack' }));
    await waitFor(() => expect(titles()[2]).toBe('Earth the rack'));

    // dragging it onto the first step puts it at the very start; a standard step cannot be dragged
    await enabled('Move up Earth the rack');
    const dragged = await itemOf('Earth the rack');
    expect(dragged).toHaveAttribute('draggable', 'true');
    expect(await itemOf('Rack the server')).toHaveAttribute('draggable', 'false');
    fireEvent.dragStart(dragged);
    fireEvent.drop(await itemOf('Rack the server'));
    await waitFor(() => expect(titles()[0]).toBe('Earth the rack'));

    await enabled('Delete Earth the rack');
    fireEvent.click(screen.getByRole('button', { name: 'Delete Earth the rack' }));
    fireEvent.click(within(screen.getByRole('alertdialog', { name: 'Delete this step?' })).getByRole('button', { name: 'Delete step' }));
    await waitFor(() => expect(titles()).not.toContain('Earth the rack'));
  });

  it('offers no delete once the added step is touched', async () => {
    const ctx = await setup([{ title: 'Earth the rack', ...OWN, comments: [{ id: 'c1', body: 'Hi', authorName: 'Ravi', createdAt: 0 }] }]);
    await open(ctx);
    await itemOf('Earth the rack');
    expect(screen.getByRole('button', { name: 'Move up Earth the rack' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete Earth the rack' })).not.toBeInTheDocument();
  });

  it('hides every write control from a handed-over engineer, who can still read', async () => {
    const ctx = await setup(
      [
        {
          title: 'Earth the rack',
          ...OWN,
          state: 'awaiting_evidence',
          evidence: [
            { id: 'e1', name: 'done.png', mediaType: 'image/png', size: 4, uploadedByName: 'Ravi', uploadedAt: 0, canRemove: true },
          ],
          comments: [{ id: 'c1', body: 'Cable is short', authorName: 'Ravi', createdAt: 0 }],
        },
      ],
      { handedOver: true },
    );
    await open(ctx);
    expect(await screen.findByText(NOT_ASSIGNED)).toBeInTheDocument();
    expect(await screen.findByText('Cable is short')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'View done.png' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: WRITES })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Download/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(document.querySelector('input[type="file"]')).toBeNull();
    expect(document.querySelector('[draggable="true"]')).toBeNull();
  });

  it.each([
    [403, 'This project is view only for you.'],
    [409, 'This project is not in progress, so it cannot be changed.'],
  ])('shows the message of a %i refusal and reads everything again', async (status, message) => {
    const ctx = await setup();
    await open(ctx);
    const first = await itemOf('Rack the server');
    ctx.api.server.failNext = { message, status };
    if (status === 403) ctx.api.server.handedOver.add(ctx.project.id);
    fireEvent.change(within(first).getByLabelText('Add a comment on Rack the server'), { target: { value: 'Hello' } });
    fireEvent.click(within(first).getByRole('button', { name: 'Add comment' }));
    expect(await screen.findByText(`${message} The information on this page has been refreshed.`)).toBeInTheDocument();
    expect(called(ctx, 'refresh')).toHaveLength(1);
    if (status === 403) {
      expect(await screen.findByText(NOT_ASSIGNED)).toBeInTheDocument();
      await waitFor(() => expect(screen.queryByRole('button', { name: WRITES })).not.toBeInTheDocument());
    }
  });
});

describe('a past project', () => {
  const READ_ONLY_STEP = {
    title: 'Earth the rack',
    state: 'awaiting_evidence',
    evidence: [{ id: 'e1', name: 'done.png', mediaType: 'image/png', size: 4, uploadedByName: 'Ravi', uploadedAt: 0, canRemove: true }],
    comments: [{ id: 'c1', body: 'Cable is short', authorName: 'Ravi', createdAt: 0 }],
  };

  it.each([
    ['removed from it', { removed: true }, NOT_ASSIGNED],
    ['still assigned, project closed', { status: 'closed' }, 'This project is completed. You can view it only.'],
    ['still assigned, project cancelled', { status: 'cancelled' }, 'This project is cancelled. You can view it only.'],
    ['handed over, project closed since', { handedOver: true, status: 'closed' }, 'This project is completed. You can view it only.'],
  ])('opens view only when %s, with the reason on top and no write control', async (_, how, line) => {
    const ctx = await setup([READ_ONLY_STEP, { title: 'Cable the server', state: 'pending' }], how);
    await open(ctx);
    expect(await screen.findByText(line)).toBeInTheDocument();
    expect(await screen.findByText('Cable is short')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'View done.png' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: WRITES })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Skip|Save|Download/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(document.querySelector('input[type="file"]')).toBeNull();
    expect(document.querySelector('[draggable="true"]')).toBeNull();
    // the order lines stay readable
    fireEvent.click(screen.getByRole('link', { name: /^Order lines/ }));
    expect(await screen.findByRole('table', { name: 'Order lines' })).toBeInTheDocument();
  });

  it('shows no view-only line on an active project', async () => {
    const ctx = await setup();
    await open(ctx);
    await itemOf('Rack the server');
    expect(screen.queryByText(/You can view it only/)).not.toBeInTheDocument();
  });
});
