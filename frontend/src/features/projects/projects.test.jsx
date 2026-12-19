import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { Route, Routes, useLocation } from 'react-router-dom';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from '@/data/local/localApi';
import { createMemoryStorage } from '@/data/local/storage';
import { ENGINEER, ADMIN, renderApp } from '@/test/providers.jsx';
import NewProjectPage from './NewProjectPage.jsx';
import ProjectPage from './ProjectPage.jsx';
import ProjectsPage from './ProjectsPage.jsx';

/* An api where every uploaded file is recognised as the given sample type, so no real PDF is needed */
const apiRecognising = (type) => {
  const fixtures = createFixtures({ allowPrivate: false });
  return createLocalApi({ storage: createMemoryStorage(), fixtures: { ...fixtures, lookupByHash: () => type } });
};
const pdf = (name = 'order.pdf') => new File(['%PDF sample'], name, { type: 'application/pdf' });

const orderInput = () => screen.getByLabelText(/drop it here, Order document/);
const reportInput = () => screen.getByLabelText(/drop it here, PrismSuite report/);

function Where() {
  return <output data-testid="where">{useLocation().pathname}</output>;
}
const AppRoutes = () => (
  <>
    <Routes>
      <Route path="/projects" element={<ProjectsPage />} />
      <Route path="/projects/new" element={<NewProjectPage />} />
      <Route path="/projects/:id/*" element={<ProjectPage />} />
    </Routes>
    <Where />
  </>
);

async function projectWith(api, patch = {}) {
  return api.createProject({
    customer: { name: 'Test Customer', gstin: '27AAAAA0000A1Z5' },
    entryPath: 'post_audit',
    actor: ADMIN,
    ...patch,
  });
}

/* This api has no server behind it, so the test says what the server would report */
const reportWorkTypes = (api, types) => {
  api.listWorkTypes = async () => types;
};

describe('projects list', () => {
  beforeEach(() => vi.stubEnv('VITE_SHOW_DEV_TOOLS', 'true'));
  afterEach(() => vi.unstubAllEnvs());

  it.each([undefined, '', 'false', 'TRUE', '1'])('hides the development tools when the setting is %j', async (value) => {
    vi.stubEnv('VITE_SHOW_DEV_TOOLS', value);
    renderApp(<AppRoutes />, { path: '/projects' });
    expect(await screen.findByText(/No projects yet/)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Development tools' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Load sample projects' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reset project data' })).not.toBeInTheDocument();
  });

  it('starts empty, offers a new project, and fills from the sample projects tool', async () => {
    renderApp(<AppRoutes />, { path: '/projects' });
    expect(await screen.findByText(/No projects yet/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /New project/ })).toHaveAttribute('href', '/projects/new');

    fireEvent.click(screen.getByRole('button', { name: 'Load sample projects' }));
    expect(await screen.findByText('PRJ-2627-0001')).toBeInTheDocument();
    expect(screen.getByText('PRJ-2627-0002')).toBeInTheDocument();
  });

  it('filters by search text', async () => {
    const api = apiRecognising('pi');
    await api.loadSampleProjects({ actor: ADMIN });
    renderApp(<AppRoutes />, { path: '/projects', api });
    await screen.findByText('PRJ-2627-0001');
    fireEvent.change(screen.getByLabelText('Search projects'), { target: { value: 'engineers' } });
    expect(screen.queryByText('PRJ-2627-0001')).not.toBeInTheDocument();
    expect(screen.getByText('PRJ-2627-0002')).toBeInTheDocument();
  });

  it.each(['new', 'existing', 'mixed'])('shows no work type, whatever the server reports (%s)', async (workType) => {
    const api = apiRecognising('pi');
    const project = await projectWith(api, { entryPath: null });
    reportWorkTypes(api, { [project.id]: workType });
    const list = renderApp(<AppRoutes />, { path: '/projects', api });
    expect(await screen.findByRole('columnheader', { name: 'Stage' })).toBeInTheDocument();
    expect(screen.getAllByRole('columnheader')).toHaveLength(7);
    expect(screen.queryByRole('columnheader', { name: 'Work type' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Filter by work type')).not.toBeInTheDocument();
    expect(screen.queryByText(/New installation|Reconfiguration|Mixed/)).not.toBeInTheDocument();
    list.unmount();
    renderApp(<AppRoutes />, { path: `/projects/${project.id}`, api });
    expect(await screen.findByText(/PRJ-2627-0001, created/)).toBeInTheDocument();
  });

  it('shows no work type in the cards on a phone', async () => {
    window.__narrow = true;
    const api = apiRecognising('pi');
    const project = await projectWith(api, { entryPath: null });
    reportWorkTypes(api, { [project.id]: 'mixed' });
    renderApp(<AppRoutes />, { path: '/projects', api });
    const list = await screen.findByRole('list', { name: 'Projects' });
    expect(within(list).queryByText('Work type')).not.toBeInTheDocument();
    expect(within(list).queryByText('Mixed')).not.toBeInTheDocument();
    expect(within(list).getByText('Stage')).toBeInTheDocument();
  });

  it('still opens a project made with an entry path, and keeps the value', async () => {
    const api = apiRecognising('pi');
    const project = await projectWith(api);
    renderApp(<AppRoutes />, { path: `/projects/${project.id}`, api });
    expect(await screen.findByText(/PRJ-2627-0001, Post-audit, created/)).toBeInTheDocument();
    expect((await api.getProject(project.id)).project.entryPath).toBe('post_audit');
  });

  it('asks for confirmation before resetting, and only the Admin can reset', async () => {
    const api = apiRecognising('pi');
    await projectWith(api);
    const view = renderApp(<AppRoutes />, { path: '/projects', api, actor: ENGINEER });
    await screen.findByText('PRJ-2627-0001');
    expect(screen.getByRole('button', { name: 'Reset project data' })).toBeDisabled();
    view.unmount();

    renderApp(<AppRoutes />, { path: '/projects', api, actor: ADMIN });
    await screen.findByText('PRJ-2627-0001');
    fireEvent.click(screen.getByRole('button', { name: 'Reset project data' }));
    expect(screen.getByRole('alertdialog', { name: 'Reset all project data?' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Reset' }));
    expect(await screen.findByText(/No projects yet/)).toBeInTheDocument();
  });
});

describe('new project', () => {
  it('needs a customer name before it creates anything', async () => {
    const api = apiRecognising('pi');
    renderApp(<AppRoutes />, { path: '/projects/new', api });
    fireEvent.click(await screen.findByRole('button', { name: 'Create project' }));
    expect(await screen.findByText('Enter the customer name.')).toBeInTheDocument();
    expect(await api.listProjects()).toEqual([]);
  });

  it('flags a GSTIN that is not in a valid format', async () => {
    renderApp(<AppRoutes />, { path: '/projects/new' });
    fireEvent.change(await screen.findByLabelText('GSTIN'), { target: { value: '27AAAAA' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create project' }));
    expect(await screen.findByText(/not in a valid format/)).toBeInTheDocument();
  });

  it('suggests the existing customer for a known GSTIN and reuses it', async () => {
    const api = apiRecognising('pi');
    const first = await projectWith(api);
    renderApp(<AppRoutes />, { path: '/projects/new', api });
    fireEvent.change(await screen.findByLabelText('GSTIN'), { target: { value: '27aaaaa0000a1z5' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Use CUS-0001' }));
    expect(screen.getByText(/added to the existing customer/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Create project' }));
    await waitFor(() => expect(screen.getByTestId('where').textContent).toMatch(/^\/projects\/.+\/documents$/));
    const projects = await api.listProjects();
    expect(projects).toHaveLength(2);
    expect(projects.every((p) => p.project.customerId === first.customerId)).toBe(true);
  });

  it('no longer asks for a purpose', async () => {
    renderApp(<AppRoutes />, { path: '/projects/new' });
    await screen.findByLabelText('Customer name');
    expect(screen.queryByLabelText('Purpose')).not.toBeInTheDocument();
  });

  it('no longer asks for an entry path, and offers the order document and the PrismSuite report straight away', async () => {
    renderApp(<AppRoutes />, { path: '/projects/new' });
    await screen.findByLabelText('Customer name');
    expect(screen.queryByText('Entry path')).not.toBeInTheDocument();
    for (const name of ['Post-audit', 'New infrastructure', 'Restructuring'])
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Import from PrismSuite' })).toBeInTheDocument();
    expect(orderInput()).toBeInTheDocument();
    expect(reportInput()).toBeInTheDocument();
  });

  it('marks a project created with a PrismSuite report as audited', async () => {
    const api = apiRecognising(null);
    renderApp(<AppRoutes />, { path: '/projects/new', api });
    fireEvent.change(await screen.findByLabelText('Customer name'), { target: { value: 'Test Customer' } });
    fireEvent.change(reportInput(), { target: { files: [pdf('report.pdf')] } });
    fireEvent.click(screen.getByRole('button', { name: 'Create project' }));
    await waitFor(() => expect(screen.getByTestId('where').textContent).toMatch(/\/documents$/));
    const [{ audited, project }] = await api.listProjects();
    expect(audited).toBe(true);
    expect(project.entryPath).toBeNull();
  });

  it('says PrismSuite is not integrated, and adds the chosen order document to the project it creates', async () => {
    const api = apiRecognising(null);
    renderApp(<AppRoutes />, { path: '/projects/new', api });
    fireEvent.change(await screen.findByLabelText('Customer name'), { target: { value: 'Test Customer' } });
    fireEvent.click(screen.getByRole('button', { name: 'Import from PrismSuite' }));
    expect(screen.getByText('PrismSuite is not integrated yet.')).toBeInTheDocument();

    fireEvent.change(orderInput(), { target: { files: [new File(['x'], 'order.png')] } });
    expect(screen.getByText(/order\.png: Only PDF or Word/)).toBeInTheDocument();

    fireEvent.change(orderInput(), { target: { files: [pdf('order.pdf')] } });
    expect(screen.getByText('order.pdf')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Purchase order' }));
    fireEvent.click(screen.getByRole('button', { name: 'Create project' }));

    await waitFor(() => expect(screen.getByTestId('where').textContent).toMatch(/^\/projects\/.+\/documents$/));
    const [{ documents }] = await api.listProjects();
    expect(documents.map((d) => [d.type, d.fileName])).toEqual([['po', 'order.pdf']]);
  });

  it('takes an optional PrismSuite report (PDF or Word only), lets it be removed, and adds it to the new project', async () => {
    const api = apiRecognising(null);
    renderApp(<AppRoutes />, { path: '/projects/new', api });
    fireEvent.change(await screen.findByLabelText('Customer name'), { target: { value: 'Test Customer' } });

    // Excel and pictures are refused for the report and for the order document
    fireEvent.change(reportInput(), { target: { files: [new File(['x'], 'report.xlsx')] } });
    expect(screen.getByText(/report\.xlsx: Only PDF or Word/)).toBeInTheDocument();
    fireEvent.change(orderInput(), { target: { files: [new File(['x'], 'order.xlsx')] } });
    expect(screen.getByText(/order\.xlsx: Only PDF or Word/)).toBeInTheDocument();

    fireEvent.change(reportInput(), { target: { files: [pdf('first.pdf')] } });
    expect(screen.getByText('first.pdf')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Remove prismsuite report' }));
    expect(screen.queryByText('first.pdf')).not.toBeInTheDocument();

    fireEvent.change(reportInput(), { target: { files: [pdf('report.pdf')] } });
    fireEvent.click(screen.getByRole('button', { name: 'Create project' }));
    await waitFor(() => expect(screen.getByTestId('where').textContent).toMatch(/^\/projects\/.+\/documents$/));
    const [{ documents }] = await api.listProjects();
    expect(documents.map((d) => [d.type, d.fileName])).toEqual([['prismsuite', 'report.pdf']]);
  });
});

describe('documents and review', () => {
  /* Documents are added when a project is created, so the tests add them through the data layer first */
  async function openDocuments(api, file, { actor = ADMIN, type = 'pi', path = 'documents' } = {}) {
    const project = await projectWith(api);
    if (file) await api.addDocument({ projectId: project.id, type, file, actor: ADMIN });
    renderApp(<AppRoutes />, { path: `/projects/${project.id}/${path}`, api, actor });
    if (path === 'documents') await screen.findByRole('heading', { name: 'Documents' });
    return project;
  }

  it('has no upload zones on the documents tab', async () => {
    await openDocuments(apiRecognising('pi'));
    expect(screen.queryByLabelText(/drop it here/)).not.toBeInTheDocument();
    expect(screen.getByText(/Documents are added when the project is created/)).toBeInTheDocument();
  });

  it('reads a recognised proforma invoice, shows its lines, and confirms intake and classification', async () => {
    const api = apiRecognising('pi');
    const project = await openDocuments(api, pdf('order.pdf'));
    expect(await screen.findByText('ITCRAFT/NN/2627/002')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('link', { name: /Order lines/ }));
    expect(await screen.findByLabelText('Description of line 1')).toBeInTheDocument();
    expect(screen.queryByLabelText('Rate of line 1')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Kind of line 7')).toHaveValue('product');
    expect(screen.getByLabelText('Module of line 7')).toHaveValue('firewall');

    fireEvent.click(screen.getByRole('button', { name: 'Confirm intake lines' }));
    expect(await screen.findByRole('button', { name: 'Confirm classification and create modules' })).toBeEnabled();
    expect(screen.getByLabelText('Description of line 1')).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Confirm classification and create modules' }));
    await screen.findByRole('button', { name: 'Reopen classification' });
    expect((await api.getProject(project.id)).modules).toHaveLength(5);
  });

  it('names the lines not decided yet above the buttons, and offers "No checklist needed"', async () => {
    const api = apiRecognising('pi');
    const project = await openDocuments(api, pdf(), { path: 'lines' });
    const { lines } = await api.getProject(project.id);
    const first = lines.find((l) => l.no === 1);
    const because = { actor: ADMIN, reason: 'Testing' };
    await api.updateLine(first.id, { moduleType: null }, because);
    await api.confirmIntake(project.id, { actor: ADMIN });

    const message = await screen.findByText("1 line is not decided yet: 1. Choose a module for each, or mark them 'No checklist needed'.");
    const confirm = screen.getByRole('button', { name: 'Confirm classification and create modules' });
    expect(confirm).toBeDisabled();
    expect(message.compareDocumentPosition(confirm) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const dropdown = screen.getByLabelText('Module of line 1');
    expect([...dropdown.options].map((o) => o.textContent)).toEqual(expect.arrayContaining(['Not set', 'No checklist needed']));

    await api.updateLine(first.id, { moduleType: 'none' }, because);
    expect(await screen.findByText('No checklist, on purpose')).toBeInTheDocument();
    await waitFor(() => expect(confirm).toBeEnabled());
    expect(screen.queryByText(/not decided yet/)).not.toBeInTheDocument();
  });

  it('puts the Next step buttons in one row, the main action first, and keeps the row in place', async () => {
    const api = apiRecognising('pi');
    await openDocuments(api, pdf(), { path: 'lines' });
    await screen.findByLabelText('Description of line 1');
    const rowOf = (name) => screen.getByRole('button', { name }).closest('.next-actions');
    // before intake is confirmed: Confirm intake lines and Run the rules again share the row
    expect(rowOf('Run the rules again')).toBe(rowOf('Confirm intake lines'));

    fireEvent.click(screen.getByRole('button', { name: 'Confirm intake lines' }));
    const confirm = await screen.findByRole('button', { name: 'Confirm classification and create modules' });
    const row = confirm.closest('.next-actions');
    expect([...row.querySelectorAll('button')].map((b) => b.textContent)).toEqual([
      'Confirm classification and create modules',
      'Reopen intake review',
      'Run the rules again',
    ]);
    // one primary, two secondary, all the same size
    expect(confirm).not.toHaveClass('ghost');
    for (const b of row.querySelectorAll('button')) expect(b).not.toHaveClass('sm');
    expect(screen.getByRole('button', { name: 'Reopen intake review' })).toHaveClass('ghost');
    expect(screen.getByRole('button', { name: 'Run the rules again' })).toHaveClass('ghost');
    // notes sit below the row, not inside it, so a changing note cannot move the buttons
    expect(row.querySelector('small')).toBeNull();
    expect(row.nextElementSibling).toHaveTextContent('lines a person has changed are left as they are');

    // the buttons keep their behaviour
    fireEvent.click(screen.getByRole('button', { name: 'Run the rules again' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Run the rules again' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Reopen intake review' }));
    expect(await screen.findByRole('dialog', { name: 'Reopen intake review' })).toBeInTheDocument();
  });

  it('shows no money fields on the order lines', async () => {
    await openDocuments(apiRecognising('pi'), pdf(), { path: 'lines' });
    await screen.findByLabelText('Description of line 1');
    expect(screen.queryByLabelText('Rate of line 1')).not.toBeInTheDocument();
    expect(screen.queryByText(/Grand total/)).not.toBeInTheDocument();
  });

  it('asks for a reason before a classification changes and records it', async () => {
    const api = apiRecognising('pi');
    const project = await openDocuments(api, pdf(), { path: 'lines' });
    await screen.findByLabelText('Description of line 1');

    fireEvent.change(screen.getByLabelText('Kind of line 3'), { target: { value: 'service' } });
    const dialog = await screen.findByRole('dialog', { name: 'Change the classification' });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save change' }));
    expect(await within(dialog).findByText('A reason is required.')).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: 'Setup only, no licence' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save change' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByLabelText('Kind of line 3')).toHaveValue('service'));
    expect((await api.listAudit(project.id)).find((a) => a.action === 'line_classified').reason).toBe('Setup only, no licence');
  });

  describe('pairing', () => {
    /* Invented lines shaped like a real order, for customer XXXXXX */
    const SERVER = 'Dell PowerEdge server with 2x Xeon CPU, 64 GB RAM';
    const LICENCE = 'Windows Server 2022 Standard 16 Core License OEM Pack';
    const SETUP = 'Windows Server setup, Installation, Configuration along with Active Directory Domain Setup';

    async function openOrder(titles) {
      const api = apiRecognising(null);
      const project = await projectWith(api, { customer: { name: 'XXXXXX' } });
      const file = new File(['invented order'], 'order.pdf', { type: 'application/pdf' });
      const { document } = await api.addDocument({ projectId: project.id, type: 'pi', file, actor: ADMIN });
      await api.saveDocumentDetails(document.id, {
        header: { number: 'PI/TEST/1', date: '2026-12-01', billTo: {} },
        lines: titles.map((title, i) => ({ no: i + 1, title, qty: 1, scopeItems: [] })),
        actor: ADMIN,
      });
      renderApp(<AppRoutes />, { path: `/projects/${project.id}/lines`, api });
      await screen.findByLabelText('Description of line 1');
      return { api, project };
    }
    const cellOf = (no) => screen.getByLabelText(`Paired product of line ${no}`).closest('td');

    it('offers the pairing on every line and says where each pairing came from', async () => {
      await openOrder(['Cisco Catalyst 24 port switch', SERVER, LICENCE, SETUP]);
      for (const no of [1, 2, 3, 4]) expect(screen.getByLabelText(`Paired product of line ${no}`)).toBeInTheDocument();
      const selected = (no) => {
        const box = screen.getByLabelText(`Paired product of line ${no}`);
        return box.options[box.selectedIndex].textContent;
      };
      expect(selected(3)).toMatch(/^Paired with line 2:/);
      expect(selected(4)).toMatch(/^Paired with line 2:/);
      expect(selected(2)).toBe('Not paired with a product');
      expect(within(cellOf(3)).getByText('By rule')).toBeInTheDocument();
      expect(within(cellOf(4)).getByText('By rule')).toBeInTheDocument();
      expect(within(cellOf(2)).queryByText(/By rule|Set by a person/)).not.toBeInTheDocument();
      expect(screen.queryByText('Please check')).not.toBeInTheDocument();
    });

    it('marks an unclear pairing Please check, and the Admin choice Set by a person', async () => {
      await openOrder([LICENCE, 'Cisco Catalyst 24 port switch', SERVER]);
      expect(within(cellOf(1)).getByText('Please check')).toBeInTheDocument(); // its server is below it

      // the Admin pairs the product line 2 with the server, which was not possible before
      const box = screen.getByLabelText('Paired product of line 2');
      fireEvent.change(box, { target: { value: within(box).getByRole('option', { name: /^Paired with line 3:/ }).value } });
      const dialog = await screen.findByRole('dialog', { name: 'Change the classification' });
      fireEvent.change(within(dialog).getByLabelText('Reason'), { target: { value: 'Switch is inside the server rack' } });
      fireEvent.click(within(dialog).getByRole('button', { name: 'Save change' }));
      await waitFor(() => expect(within(cellOf(2)).getByText('Set by a person')).toBeInTheDocument());
    });
  });

  it('sends an unrecognised file to manual entry and saves typed lines', async () => {
    await openDocuments(apiRecognising(null), pdf('unknown.pdf'));
    fireEvent.click(await screen.findByRole('button', { name: 'Enter details' }));
    const dialog = await screen.findByRole('dialog', { name: 'Proforma invoice details' });
    fireEvent.change(within(dialog).getByLabelText('Document number'), { target: { value: 'PI/9' } });
    fireEvent.change(within(dialog).getByLabelText('Document date'), { target: { value: '2026-11-10' } });
    fireEvent.change(within(dialog).getByLabelText('Description'), { target: { value: 'QNAP TS-464 NAS' } });
    expect(within(dialog).queryByLabelText('Rate')).not.toBeInTheDocument();
    expect(within(dialog).queryByLabelText('Amount')).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save details' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(await screen.findByText('PI/9')).toBeInTheDocument();
    expect(screen.getByText('Entered by hand')).toBeInTheDocument();
  });

  it('keeps the dialog open and explains a missing document number', async () => {
    await openDocuments(apiRecognising(null), pdf('unknown.pdf'));
    fireEvent.click(await screen.findByRole('button', { name: 'Enter details' }));
    const dialog = await screen.findByRole('dialog', { name: 'Proforma invoice details' });
    fireEvent.change(within(dialog).getByLabelText('Description'), { target: { value: 'Something' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Save details' }));
    expect(await within(dialog).findByText('Enter the document number.')).toBeInTheDocument();
  });

  describe('a blocked Save in Enter details', () => {
    async function openForm() {
      await openDocuments(apiRecognising(null), pdf('unknown.pdf'));
      fireEvent.click(await screen.findByRole('button', { name: 'Enter details' }));
      return screen.findByRole('dialog', { name: 'Proforma invoice details' });
    }
    const box = (dialog, label) => within(dialog).getByLabelText(label);
    const type = (dialog, label, value) => fireEvent.change(box(dialog, label), { target: { value } });
    const save = (dialog) => fireEvent.click(within(dialog).getByRole('button', { name: 'Save details' }));

    it.each([
      ['Document number', {}, 'Please fill in the document number.'],
      ['Document date', { 'Document number': 'PI/9' }, 'Please fill in the document date.'],
      ['Description', { 'Document number': 'PI/9', 'Document date': '2026-11-10' }, 'Please fill in the description of line 1.'],
      [
        'Quantity',
        { 'Document number': 'PI/9', 'Document date': '2026-11-10', Description: 'Switch', Quantity: '0' },
        'Please fill in a quantity above zero for line 1.',
      ],
    ])('highlights and focuses a missing %s, and says so next to the button', async (label, filled, prompt) => {
      const dialog = await openForm();
      Object.entries(filled).forEach(([name, value]) => type(dialog, name, value));
      const scrolled = vi.fn();
      box(dialog, label).scrollIntoView = scrolled;
      save(dialog);

      const note = await within(dialog).findByText(prompt);
      expect(note.parentElement).toContainElement(within(dialog).getByRole('button', { name: 'Save details' }));
      expect(box(dialog, label)).toHaveAttribute('aria-invalid', 'true');
      expect(box(dialog, label)).toHaveFocus();
      expect(scrolled).toHaveBeenCalled();
      expect(dialog.querySelectorAll('[aria-invalid="true"]')).toHaveLength(1);
    });

    it('goes back to the missing field on a second try, and saves once everything is filled in', async () => {
      const dialog = await openForm();
      save(dialog);
      box(dialog, 'Description').focus();
      save(dialog);
      await waitFor(() => expect(box(dialog, 'Document number')).toHaveFocus());

      type(dialog, 'Document number', 'PI/9');
      expect(within(dialog).queryByText(/Please fill in/)).not.toBeInTheDocument();
      expect(box(dialog, 'Document number')).not.toHaveAttribute('aria-invalid');

      type(dialog, 'Document date', '2026-11-10');
      type(dialog, 'Description', 'Switch');
      save(dialog);
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      expect(await screen.findByText('PI/9')).toBeInTheDocument();
    });
  });

  it('refuses a file type that is not supported', async () => {
    const api = apiRecognising('pi');
    const project = await projectWith(api);
    await expect(api.addDocument({ projectId: project.id, type: 'pi', file: new File(['x'], 'order.png'), actor: ADMIN })).rejects.toThrow(
      'Only PDF or Word (.docx) files can be uploaded.',
    );
  });

  it('counts every document in the table, including one waiting for a decision', async () => {
    const api = apiRecognising('pi');
    const project = await openDocuments(api, pdf('first.pdf'));
    await screen.findByText('first.pdf');
    const tab = screen.getByRole('link', { name: /^Documents/ });
    const card = screen.getByRole('heading', { name: 'Documents' }).parentElement;
    expect(tab).toHaveTextContent('Documents1');
    expect(card).toHaveTextContent('Documents1');

    await api.addDocument({ projectId: project.id, type: 'pi', file: pdf('second.pdf'), actor: ADMIN });
    await screen.findByText('Waiting for your decision');
    expect(screen.getByRole('link', { name: /^Documents/ })).toHaveTextContent('Documents2');
    expect(screen.getByRole('heading', { name: 'Documents' }).parentElement).toHaveTextContent('Documents2');
    expect(screen.getByRole('link', { name: /Order lines/ })).toHaveTextContent('Order lines10');
  });

  it('holds a repeated document for a decision and replaces the earlier one', async () => {
    const api = apiRecognising('pi');
    const project = await openDocuments(api, pdf('first.pdf'));
    await screen.findByText('first.pdf');
    await api.addDocument({ projectId: project.id, type: 'pi', file: pdf('second.pdf'), actor: ADMIN });

    fireEvent.click(await screen.findByRole('button', { name: 'Compare' }));
    const dialog = await screen.findByRole('alertdialog');
    expect(within(dialog).getByRole('region', { name: 'Already stored' })).toBeInTheDocument();
    expect(within(dialog).getByRole('region', { name: 'New upload' })).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText('Reason for the decision'), { target: { value: 'Customer sent a corrected copy' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Replace the earlier one' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(await screen.findByText('Replaced, kept as history')).toBeInTheDocument();
    const { documents, lines } = await api.getProject(project.id);
    expect(documents).toHaveLength(2);
    expect(lines).toHaveLength(10);
  });

  it('lists an attached PrismSuite report, and the Coverage and Modules tabs are gone', async () => {
    await openDocuments(apiRecognising('prismsuite'), pdf('report.pdf'), { type: 'prismsuite' });
    expect(await screen.findByText('report.pdf')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Coverage' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /^Modules/ })).not.toBeInTheDocument();
  });
});

describe('project page', () => {
  it('shows the stage tracker asking for an order, and the reason for each locked stage', async () => {
    const api = apiRecognising('pi');
    const project = await projectWith(api, { entryPath: null });
    renderApp(<AppRoutes />, { path: `/projects/${project.id}`, api });
    const stages = await screen.findByRole('list', { name: 'Project stages' });
    expect(within(stages).getByText('Upload a proforma invoice or a purchase order.')).toBeInTheDocument();
    expect(within(stages).getByText('Locked until stage 3 is done.')).toBeInTheDocument();
    expect(within(stages).getAllByText('Coming later').length).toBe(7);
  });

  it('says so when the project no longer exists', async () => {
    renderApp(<AppRoutes />, { path: '/projects/missing' });
    expect(await screen.findByRole('alert')).toHaveTextContent('That project no longer exists.');
  });
});
