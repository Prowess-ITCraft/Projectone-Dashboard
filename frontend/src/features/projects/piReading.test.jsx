import { beforeAll, describe, expect, it } from 'vitest';
import { fireEvent, screen, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from '@/data/local/localApi';
import { createMemoryStorage } from '@/data/local/storage';
import { makePi } from '@/test/makePi';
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
    expect(await screen.findByText(/These lines were read from the PDF/)).toBeInTheDocument();
    expect(screen.getByLabelText('Description of line 1')).toHaveValue('XXXXXX Tower Server');
    expect(screen.getByLabelText('Quantity of line 3')).toHaveValue('9');
    expect(screen.getByRole('button', { name: 'Confirm intake lines' })).toBeEnabled();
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
