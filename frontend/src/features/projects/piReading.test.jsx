import { beforeAll, describe, expect, it } from 'vitest';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from '@/data/local/localApi';
import { createMemoryStorage } from '@/data/local/storage';
import { CLIENT_ROW, FULL_LINE, makePi } from '@/test/makePi';
import { makePdf } from '@/test/makePdf';
import { ADMIN, renderApp } from '@/test/providers.jsx';
import ProjectPage from './ProjectPage.jsx';

/* Every PDF is generated here with invented data */
beforeAll(() => {
  globalThis.DOMMatrix ??= class {};
});

async function openWith(bytes, tab) {
  const api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }) });
  const project = await api.createProject({ customer: { name: 'XXXXXX' }, entryPath: 'new_infra', actor: ADMIN });
  const file = new File([bytes], 'order.pdf', { type: 'application/pdf' });
  await api.addDocument({ projectId: project.id, type: 'pi', file, actor: ADMIN });
  renderApp(
    <Routes>
      <Route path="/projects/:id/*" element={<ProjectPage />} />
    </Routes>,
    { path: `/projects/${project.id}/${tab}`, api },
  );
  return { api, project };
}

describe('what the Admin sees after uploading a PI', () => {
  it('shows "Lines read", the lines to review, and nothing confirmed', async () => {
    await openWith(makePi(), 'documents');
    expect(await screen.findByText('Lines read')).toBeInTheDocument();
    expect(screen.getByText('TEST/PI/0001')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('link', { name: /Order lines/ }));
    expect(await screen.findByText('Read from the PDF. Check against the original before confirming.')).toBeInTheDocument();
    expect(screen.queryByText('Please check')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Description of line 1')).toHaveValue('XXXXXX Tower Server');
    expect(screen.getByLabelText('Quantity of line 3')).toHaveValue('9');
    expect(screen.getByRole('button', { name: 'Confirm intake lines' })).toBeEnabled();
  });

  it('marks a doubtful line "Please check" with the reason, until a person edits it', async () => {
    const row = { qty: 1, text: [FULL_LINE, 'XXXXXX Replication Enterprise'], extra: 'XXXXXX Replication Enterprise' };
    const { api, project } = await openWith(makePi({ pages: [[row, CLIENT_ROW]] }), 'lines');
    expect(await screen.findByText('Please check')).toBeInTheDocument();
    expect(screen.getByText(/An extra item with its own price is listed in this row/)).toBeInTheDocument();

    const first = (await api.getProject(project.id)).lines.find((l) => l.no === 1);
    await api.updateLine(first.id, { qty: 2 }, { actor: ADMIN });
    await waitFor(() => expect(screen.queryByText('Please check')).not.toBeInTheDocument());
  });

  it('leaves a missing quantity blank in the form, and names a missing row', async () => {
    await openWith(
      makePi({
        pages: [
          [
            { ...CLIENT_ROW, qty: null },
            { ...CLIENT_ROW, no: 3 },
          ],
        ],
      }),
      'documents',
    );
    expect(await screen.findByText(/Row 2 missing\. No quantity was read for line 1\./)).toBeInTheDocument();
    expect(screen.getByText('Needs details')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Enter details' }));
    expect(within(await screen.findByRole('dialog')).getAllByLabelText('Quantity')[0]).toHaveValue('');
  });

  it('says what is missing, and opens the form with what was read', async () => {
    await openWith(makePi({ number: '' }), 'documents');
    expect(await screen.findByText(/The PI number was not found/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Enter details' }));
    const form = await screen.findByRole('dialog');
    expect(within(form).getByLabelText('Document date')).toHaveValue('2026-03-05');
    expect(within(form).getAllByLabelText('Description')[0]).toHaveValue('XXXXXX Tower Server');
    expect(within(form).getByText(/The PI number was not found/)).toBeInTheDocument();
  });

  it('asks for the lines by hand when the PDF is a scan', async () => {
    await openWith(makePdf([[]]), 'documents');
    expect(await screen.findByText(/Could not read this PDF, please enter the lines by hand/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Enter details' })).toBeInTheDocument();
  });
});
