import { describe, expect, it } from 'vitest';
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import AdminChecklists from './AdminChecklists';

const SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const ACCOUNT = { id: ENGINEER.id, name: ENGINEER.name, email: 'eng@test.com', role: 'engineer' };
const BASE = { optional: false, canSkip: false, asksServerName: false, serverNameSuggestion: '', evidenceSlots: [], subPoints: [] };
const CONDITION = {
  ...BASE,
  fields: [
    { key: 'unstable', type: 'yesno', label: 'Is the server unstable?', required: true, requiredIf: null },
    { key: 'what_you_see', type: 'text', label: 'What you see', required: false, requiredIf: { field: 'unstable', equals: true } },
  ],
};
const EVENTS = {
  ...BASE,
  fields: [
    { key: 'total_errors', type: 'number', label: 'Total errors', required: true, requiredIf: null },
    { key: 'kernel_error', type: 'checkbox', label: 'A Windows kernel error is present', required: false, requiredIf: null },
  ],
};
const PATH = {
  checklistId: 'cl-1',
  recommendedStart: 'format',
  recommendedStartLabel: 'Format',
  severity: 'required',
  reason: 'The server is unstable or shows constant critical errors.',
  badges: ['format_required', 'blocked'],
  blockedCount: 2,
};
const called = (api, name) => api.server.calls.filter((c) => c[0] === name);

async function open({ steps, paths = [], handedOver = false }) {
  const api = makeApi({ users: [ACCOUNT] });
  api.server.me = ACCOUNT;
  const project = await api.createProject({ customer: { name: 'Site Co' }, actor: ADMIN });
  if (handedOver) api.server.handedOver.add(project.id);
  else api.assign(project.id, ENGINEER.id);
  const live = api.addChecklist(project.id, { id: 'cl-1', status: 'published', moduleType: 'server', workType: 'existing' });
  live.id = 'cl-1';
  steps.forEach((s) => api.addStep(project.id, { checklistId: 'cl-1', ...s }));
  api.server.paths[project.id] = paths;
  renderApp(<App />, { path: `/projects/${project.id}/checklist/${live.id}`, api, actor: ENGINEER, session: SESSION });
  await screen.findByRole('region', { name: 'Server' });
  return { api, project };
}

describe('the questions on a step (engineer)', () => {
  const steps = (extra) => [
    { title: 'Server condition', settings: CONDITION, state: 'pending', ...extra },
    { title: 'Event Viewer', settings: EVENTS, state: 'pending' },
  ];

  it('saves the answers, and does not complete over a change that is not saved or a missing answer', async () => {
    const { api } = await open({ steps: steps() });
    const complete = () => screen.getByRole('button', { name: 'Complete' });
    expect(complete()).toBeDisabled();
    expect(screen.getByText('Answer: Is the server unstable?.')).toBeInTheDocument();

    const form = screen.getByRole('form', { name: 'Questions for Server condition' });
    fireEvent.click(within(form).getByRole('button', { name: 'Yes' }));
    expect(screen.getByText('Save your answers before completing this step.')).toBeInTheDocument();
    fireEvent.click(within(form).getByRole('button', { name: 'Save answers' }));
    await waitFor(() => expect(called(api, 'saveAnswers')).toHaveLength(1));
    expect(called(api, 'saveAnswers')[0].at(-1)).toEqual({ unstable: true });
    // yes needs the text too
    await screen.findByText('Answer: What you see.');
    fireEvent.change(within(form).getByLabelText('What you see'), { target: { value: '  Reboots every hour ' } });
    fireEvent.click(within(form).getByRole('button', { name: 'Save answers' }));
    await waitFor(() => expect(called(api, 'saveAnswers')).toHaveLength(2));
    expect(called(api, 'saveAnswers')[1].at(-1)).toEqual({ unstable: true, what_you_see: 'Reboots every hour' });
    await waitFor(() => expect(screen.queryByText(/^Answer:/)).not.toBeInTheDocument());
    // evidence is still needed
    expect(screen.getByText('Add at least one evidence file to complete this step.')).toBeInTheDocument();
  });

  it('shows saved answers read only once the step is complete, and the questions of later steps are locked', async () => {
    await open({
      steps: steps({ state: 'complete', answers: { unstable: false }, completedByName: 'Ravi', completedAt: 0 }),
    });
    expect(screen.queryByRole('form', { name: 'Questions for Server condition' })).not.toBeInTheDocument();
    expect(screen.getByText('Is the server unstable?')).toBeInTheDocument();
    expect(screen.getByText('No')).toBeInTheDocument();
    expect(screen.getByRole('form', { name: 'Questions for Event Viewer' })).toBeInTheDocument(); // the current step
  });

  it('shows no write control on a handed-over project, but still the saved answers', async () => {
    await open({ steps: steps({ state: 'complete', answers: { unstable: true, what_you_see: 'x' } }), handedOver: true });
    expect(screen.queryByRole('form')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save answers' })).not.toBeInTheDocument();
    expect(screen.getByText('Yes')).toBeInTheDocument();
    expect(screen.getByText('x')).toBeInTheDocument();
  });
});

describe('the path through the checklist', () => {
  it('shows the recommended start, the badges and the reason, hides what does not apply and says why a step is blocked', async () => {
    await open({
      steps: [
        { title: 'Server condition', settings: CONDITION, state: 'complete', answers: { unstable: true, what_you_see: 'x' } },
        { title: 'System file check', applies: false },
        { title: 'Data backup before format', state: 'pending' },
        { title: 'OS installation', blockedReason: 'Format required: finish the data backup and the format first.' },
      ],
      paths: [PATH],
    });
    const banner = screen.getByText('Recommended start: Format').closest('.notice');
    expect(within(banner).getAllByText('Format required')).toHaveLength(1);
    expect(within(banner).getByText('Blocked')).toBeInTheDocument();
    expect(within(banner).getByText('The server is unstable or shows constant critical errors.')).toBeInTheDocument();
    expect(within(banner).getByText('2 steps are blocked. The reason is shown on each step.')).toBeInTheDocument();
    expect(within(banner).getByText('1 step is not needed on this path and not shown.')).toBeInTheDocument();
    expect(screen.queryByText('System file check')).not.toBeInTheDocument();
    // only the steps that apply are counted
    expect(screen.getByText('1 of 3 steps done')).toBeInTheDocument();
    expect(screen.getByText('Format required: finish the data backup and the format first.')).toBeInTheDocument();
    // the project header carries the badges too
    expect(screen.getAllByText('Format required').length).toBeGreaterThan(1);
  });

  it('does not call a step current while it is locked, and does again once it opens', async () => {
    const reason = 'The data backup was sent back. This step opens once the backup is done again and approved.';
    const sentBack = { id: 'r-1', attempt: 1, decision: 'sent_back', reason: 'Not complete', decidedByName: 'Asha', decidedAt: 0 };
    const steps = (blockedReason) => [
      { title: 'Data backup before format', reviewStatus: 'sent_back', attempt: 2, reviews: [sentBack] },
      { title: 'Format (C drive) done', state: 'pending', blockedReason },
    ];
    await open({ steps: steps(reason) });
    const format = () => screen.getByText('Format (C drive) done', { selector: '.ck-title' }).closest('li');
    expect(within(format()).getByText(reason)).toBeInTheDocument();
    expect(screen.queryByText('Current step')).not.toBeInTheDocument();
    expect(format()).not.toHaveAttribute('aria-current');
    expect(format()).not.toHaveClass('current');
    cleanup();

    await open({ steps: steps(null) });
    expect(within(format()).getByText('Current step')).toBeInTheDocument();
    expect(format()).toHaveAttribute('aria-current', 'step');
  });

  it('shows nothing extra on an ordinary checklist', async () => {
    await open({ steps: [{ title: 'Unbox' }] });
    expect(screen.queryByText(/Recommended start/)).not.toBeInTheDocument();
    expect(screen.queryByText('Blocked')).not.toBeInTheDocument();
  });

  it('only recommends a format for a kernel error, with no blocked step', async () => {
    await open({
      steps: [{ title: 'Event Viewer', settings: EVENTS }],
      paths: [
        { ...PATH, severity: 'recommended', badges: ['format_recommended'], blockedCount: 0, reason: 'A Windows kernel error is present.' },
      ],
    });
    expect(screen.getAllByText('Format recommended').length).toBeGreaterThan(0);
    expect(screen.queryByText('Blocked')).not.toBeInTheDocument();
  });
});

describe('Generate checklist (Admin)', () => {
  const modules = [
    { id: 'm-server', moduleType: 'server' },
    { id: 'm-fw', moduleType: 'firewall' },
    { id: 'm-nas', moduleType: 'nas' },
  ];
  const says = { source: { line: 5, word: 'Re-configuration', snippet: 'Server AD Re-configuration: Windows...' }, more: 0 };
  const NOT_AVAILABLE = 'Reconfiguration steps for this module are not available yet';

  const NOT_AVAILABLE_BRAND = 'Checklist steps for this brand are not available yet';

  async function open({ suggestions = { server: says }, entryPath, noBrand = [], draftOptions } = {}) {
    const api = makeApi({
      sops: { new: [{ title: 'Rack it' }], existing: [{ title: 'Check it' }] },
      existingFor: ['server'],
      suggestions,
      noBrand,
      draftOptions,
    });
    const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath, actor: ADMIN });
    renderApp(<AdminChecklists snapshot={{ project, modules, lines: [] }} />, { api });
    return { api, project };
  }
  const box = (name) => screen.findByLabelText(`Work type for ${name}`);
  const region = (name) => screen.getByRole('region', { name });
  const button = (name) => within(region(name)).getByRole('button', { name: 'Generate checklist' });
  const starts = async (name, value) => {
    const select = await box(name);
    await waitFor(() => expect(select.value).toBe(value));
    return select;
  };
  const generate = async (api, name) => {
    await waitFor(() => expect(button(name)).toBeEnabled());
    fireEvent.click(button(name));
    await waitFor(() => expect(called(api, 'generateChecklist')).toHaveLength(1));
    return called(api, 'generateChecklist')[0].slice(2, 4);
  };

  it('suggests per module from its own lines and names the line; no suggestion is New installation with no note', async () => {
    const { api } = await open({ suggestions: { server: { ...says, more: 2 } } });
    await starts('Server', 'existing');
    expect(
      within(region('Server')).getByText(
        "Suggested: Existing setup, because line 5 says 'Server AD Re-configuration: Windows...' and 2 more.",
      ),
    ).toBeInTheDocument();
    await starts('Firewall', 'new');
    await starts('NAS', 'new');
    expect(screen.getAllByText(/^Suggested:/)).toHaveLength(1);
    expect(await generate(api, 'Server')).toEqual(['m-server', 'existing']);
  });

  it('ignores the entry path an older project carries', async () => {
    await open({ suggestions: {}, entryPath: 'restructuring' });
    await waitFor(() => expect(button('Server')).toBeEnabled());
    expect((await box('Server')).value).toBe('new');
  });

  it('lets the Admin override the suggestion, and keeps saying what was suggested', async () => {
    const { api } = await open();
    const select = await starts('Server', 'existing');
    fireEvent.change(select, { target: { value: 'new' } });
    expect(select.value).toBe('new');
    expect(within(region('Server')).getByText(/^Suggested: Existing setup/)).toBeInTheDocument();
    expect(await generate(api, 'Server')).toEqual(['m-server', 'new']);
  });

  it('generates nothing for a module with no existing setup steps, and says why', async () => {
    const { api } = await open({ suggestions: {} });
    fireEvent.change(await box('Firewall'), { target: { value: 'existing' } });
    expect(await within(region('Firewall')).findByText(NOT_AVAILABLE)).toBeInTheDocument();
    expect(button('Firewall')).toBeDisabled();
    fireEvent.click(button('Firewall'));
    expect(called(api, 'generateChecklist')).toEqual([]);
    fireEvent.change(await box('Firewall'), { target: { value: 'new' } });
    await waitFor(() => expect(button('Firewall')).toBeEnabled());
    expect(within(region('Firewall')).queryByText(NOT_AVAILABLE)).not.toBeInTheDocument();
  });

  it('generates nothing for a firewall whose brand has no checklist, and says why', async () => {
    const { api } = await open({ suggestions: {}, noBrand: ['m-fw'] });
    await starts('Firewall', 'new');
    expect(await within(region('Firewall')).findByText(NOT_AVAILABLE_BRAND)).toBeInTheDocument();
    expect(button('Firewall')).toBeDisabled();
    fireEvent.click(button('Firewall'));
    expect(called(api, 'generateChecklist')).toEqual([]);
    expect(within(region('Firewall')).queryByText(NOT_AVAILABLE)).not.toBeInTheDocument();
    // the other modules are not affected
    await waitFor(() => expect(button('Server')).toBeEnabled());
    expect(button('NAS')).toBeEnabled();
    expect(within(region('NAS')).queryByText(NOT_AVAILABLE_BRAND)).not.toBeInTheDocument();
    expect(await generate(api, 'NAS')).toEqual(['m-nas', 'new']);
  });

  it('asks a firewall module "VPN needed?", pre-selected from its setup line, and sends the answer', async () => {
    const vpn = {
      key: 'vpn',
      label: 'VPN needed?',
      suggested: true,
      matched: 'SSL VPN',
      source: { line: 2, word: 'SSL VPN', snippet: 'SSL VPN Configuration for remote users' },
      more: 0,
    };
    const { api } = await open({ suggestions: {}, draftOptions: { firewall: [vpn] } });
    await starts('Firewall', 'new');
    const group = await within(region('Firewall')).findByRole('group', { name: 'VPN needed? (Firewall)' });
    expect(within(group).getByRole('button', { name: 'Yes' })).toHaveAttribute('aria-pressed', 'true');
    expect(
      within(region('Firewall')).getByText(
        "Yes adds the steps for: VPN. Suggested because line 2 says 'SSL VPN Configuration for remote users'.",
      ),
    ).toBeInTheDocument();
    expect(within(region('Server')).queryByRole('group', { name: /VPN needed/ })).not.toBeInTheDocument();
    fireEvent.click(button('Firewall'));
    await waitFor(() => expect(called(api, 'generateChecklist')).toHaveLength(1));
    expect(called(api, 'generateChecklist')[0].at(-1)).toEqual({ vpn: true });
  });

  it('still says reconfiguration is not available for a firewall of a known brand set to Existing setup', async () => {
    await open({ suggestions: {}, noBrand: [] });
    await starts('Firewall', 'new');
    fireEvent.change(await box('Firewall'), { target: { value: 'existing' } });
    expect(await within(region('Firewall')).findByText(NOT_AVAILABLE)).toBeInTheDocument();
    expect(within(region('Firewall')).queryByText(NOT_AVAILABLE_BRAND)).not.toBeInTheDocument();
  });

  it('says so straight away when the suggestion itself has no steps', async () => {
    await open({ suggestions: { nas: says } });
    await starts('NAS', 'existing');
    expect(await within(region('NAS')).findByText(NOT_AVAILABLE)).toBeInTheDocument();
    expect(button('NAS')).toBeDisabled();
  });
});
