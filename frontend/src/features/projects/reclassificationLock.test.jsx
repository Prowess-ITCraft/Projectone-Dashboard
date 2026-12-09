import { describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from '@/data/local/localApi';
import { createMemoryStorage } from '@/data/local/storage';
import { ADMIN, renderApp } from '@/test/providers.jsx';
import { withServer } from '@/test/fakeServer.js';
import ProjectPage from './ProjectPage.jsx';

/* Invented lines for customer XXXXXX; no client data */
const SERVER = 'Dell PowerEdge server with 2x Xeon CPU, 64 GB RAM';
const LICENCE = 'Windows Server 2022 Standard 16 Core License OEM Pack';
const SETUP = 'Windows Server setup, Installation, Configuration along with Active Directory Domain Setup';
const LOCK =
  /The classification is locked because a checklist was published for this project\. To change the order lines, discard the checklist first \(Admin\), or contact the lead\./;

const Routing = () => (
  <Routes>
    <Route path="/projects/:id/*" element={<ProjectPage />} />
  </Routes>
);

async function order(titles = [SERVER, LICENCE, SETUP]) {
  const api = withServer(
    createLocalApi({ storage: createMemoryStorage(), fixtures: { ...createFixtures({ allowPrivate: false }), lookupByHash: () => null } }),
  );
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'post_audit', actor: ADMIN });
  const file = new File(['invented order'], 'order.pdf', { type: 'application/pdf' });
  const { document } = await api.addDocument({ projectId: project.id, type: 'pi', file, actor: ADMIN });
  await api.saveDocumentDetails(document.id, {
    header: { number: 'PI/TEST/1', date: '2026-12-01', billTo: {} },
    lines: titles.map((title, i) => ({ no: i + 1, title, qty: 1, scopeItems: [] })),
    actor: ADMIN,
  });
  return { api, project };
}
const confirmAll = async (api, project) => {
  await api.confirmIntake(project.id, { actor: ADMIN });
  await api.confirmClassification(project.id, { actor: ADMIN });
};
const open = async (api, project) => {
  renderApp(<Routing />, { path: `/projects/${project.id}/lines`, api });
  await screen.findByLabelText('Description of line 1');
};
const stateOf = async (api, project) => (await api.getProject(project.id)).project;
const answerReason = async (confirmLabel = 'Reopen', reason = 'Customer changed the order') => {
  const dialog = await screen.findByRole('dialog', { name: /^Reopen/ });
  fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: reason } });
  fireEvent.click(within(dialog).getByRole('button', { name: confirmLabel }));
};

describe('the classification lock', () => {
  it('with no checklist, reopening works as before and the buttons are enabled', async () => {
    const { api, project } = await order();
    await confirmAll(api, project);
    await open(api, project);
    const button = await screen.findByRole('button', { name: 'Reopen classification' });
    expect(button).toBeEnabled();
    expect(screen.queryByText(LOCK)).not.toBeInTheDocument();
    fireEvent.click(button);
    await answerReason();
    expect(await screen.findByRole('button', { name: 'Confirm classification and create modules' })).toBeInTheDocument();
    expect((await stateOf(api, project)).classify).toBeNull();
    expect((await api.getProject(project.id)).modules).toHaveLength(0);
  });

  it('with draft checklists only, warns, changes nothing on Cancel, and discards the drafts on Continue', async () => {
    const { api, project } = await order();
    await confirmAll(api, project);
    const [serverModule] = (await api.getProject(project.id)).modules;
    api.addChecklist(project.id, { moduleRef: serverModule.id, moduleType: 'server' });
    api.addChecklist(project.id, { moduleRef: null, moduleType: null });
    await open(api, project);
    await waitFor(async () => fireEvent.click(await screen.findByRole('button', { name: 'Reopen classification' })));

    // the warning names the modules, and Cancel leaves everything as it was
    const warning = await screen.findByRole('alertdialog');
    expect(warning).toHaveTextContent('Draft checklists for this project will be discarded: Server, Whole project. Continue?');
    fireEvent.click(within(warning).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect((await stateOf(api, project)).classify).toBeTruthy();
    expect(await api.listChecklists(project.id)).toHaveLength(2);

    // Continue asks for the reason, then discards the drafts and reopens
    fireEvent.click(screen.getByRole('button', { name: 'Reopen classification' }));
    fireEvent.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Continue' }));
    await answerReason();
    expect(await screen.findByRole('button', { name: 'Confirm classification and create modules' })).toBeInTheDocument();
    expect((await stateOf(api, project)).classify).toBeNull();
    expect(await api.listChecklists(project.id)).toHaveLength(0);
  });

  it('with a published checklist, Reopen classification is disabled, says why, and a direct call is refused', async () => {
    const { api, project } = await order();
    await confirmAll(api, project);
    const [serverModule] = (await api.getProject(project.id)).modules;
    const published = api.addChecklist(project.id, { moduleRef: serverModule.id, moduleType: 'server', status: 'published' });
    api.addChecklist(project.id, { moduleRef: null, moduleType: null }); // a draft beside it
    await open(api, project);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Reopen classification' })).toBeDisabled());
    expect(await screen.findByText(LOCK)).toBeInTheDocument();

    await expect(api.reopenClassification(project.id, { actor: ADMIN, reason: 'x' })).rejects.toMatchObject({
      status: 409,
      code: 'classification_locked',
    });
    expect((await stateOf(api, project)).classify).toBeTruthy();
    expect((await api.getProject(project.id)).modules).toHaveLength(1);
    expect((await api.listChecklists(project.id)).map((c) => c.id)).toContain(published.id);
    expect(await api.listChecklists(project.id)).toHaveLength(2);
  });

  it('with a published checklist and the intake only confirmed, Reopen intake review and Run the rules again are both disabled', async () => {
    const { api, project } = await order();
    await api.confirmIntake(project.id, { actor: ADMIN });
    api.addChecklist(project.id, { moduleRef: null, moduleType: null, status: 'published' });
    await open(api, project);
    await waitFor(() => expect(screen.getByRole('button', { name: 'Reopen intake review' })).toBeDisabled());
    expect(screen.getByRole('button', { name: 'Run the rules again' })).toBeDisabled();
    expect(screen.getAllByText(LOCK)).toHaveLength(1);
  });

  it('keeps today’s behaviour for a project that is not in progress', async () => {
    const { api, project } = await order();
    await confirmAll(api, project);
    api.addChecklist(project.id, { moduleRef: null, moduleType: null, status: 'published' });
    await api.setProjectStatus(project.id, 'on_hold', { actor: ADMIN, reason: 'Waiting for the customer' });
    await open(api, project);
    const button = await screen.findByRole('button', { name: 'Reopen classification' });
    await new Promise((r) => setTimeout(r, 50));
    expect(button).toBeEnabled();
    expect(screen.queryByText(LOCK)).not.toBeInTheDocument();
  });

  it('keeps pairing working after a reopen with no checklist', async () => {
    const { api, project } = await order();
    await confirmAll(api, project);
    await api.reopenClassification(project.id, { actor: ADMIN, reason: 'Order changed' });
    await api.reopenIntake(project.id, { actor: ADMIN, reason: 'Order changed' });
    await confirmAll(api, project);
    const { lines, modules } = await api.getProject(project.id);
    const [server, licence, setup] = [...lines].sort((a, b) => a.no - b.no);
    expect([licence.pairedToLineId, setup.pairedToLineId]).toEqual([server.id, server.id]);
    expect(modules).toHaveLength(1);
    expect(modules[0]).toMatchObject({
      moduleType: 'server',
      productLineId: server.id,
      pairedLineIds: [licence.id],
      serviceLineIds: [setup.id],
    });
  });
});
