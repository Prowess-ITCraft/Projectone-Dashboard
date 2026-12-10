import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, screen, waitFor } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from '@/data/local/localApi';
import { readPiFile } from '@/data/local/readPiFile';
import { createMemoryStorage } from '@/data/local/storage';
import { extractPdfText } from '@/lib/pdfText';
import { makePi } from '@/test/makePi';
import { ADMIN, renderApp } from '@/test/providers.jsx';
import NewProjectPage from './NewProjectPage.jsx';
import ProjectPage from './ProjectPage.jsx';

/* The text extractor is replaced so a test can hold it open or make it fail; every file is invented */
vi.mock('@/lib/pdfText', () => ({ extractPdfText: vi.fn() }));
let real;
beforeAll(async () => {
  globalThis.DOMMatrix ??= class {};
  real = (await vi.importActual('@/lib/pdfText')).extractPdfText;
});
beforeEach(() => {
  extractPdfText.mockReset();
});

async function createProjectWith(bytes) {
  const api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }) });
  renderApp(
    <Routes>
      <Route path="/projects/new" element={<NewProjectPage />} />
      <Route path="/projects/:id/*" element={<ProjectPage />} />
    </Routes>,
    { path: '/projects/new', api, actor: ADMIN },
  );
  fireEvent.change(await screen.findByLabelText('Customer name'), { target: { value: 'XXXXXX' } });
  fireEvent.click(screen.getByText('New infrastructure'));
  const file = new File([bytes], 'order.pdf', { type: 'application/pdf' });
  fireEvent.change(screen.getByLabelText(/drop it here, Order document/), { target: { files: [file] } });
  fireEvent.click(screen.getByRole('button', { name: 'Create project' }));
  return api;
}

describe('creating a project with a PI', () => {
  it('says "Reading the PDF..." while it reads, then shows the lines as read', async () => {
    let release;
    const held = new Promise((resolve) => (release = resolve));
    extractPdfText.mockImplementation(async (bytes) => {
      await held;
      return real(bytes);
    });
    await createProjectWith(makePi());
    expect(await screen.findByText('Reading the PDF...')).toBeInTheDocument();
    release();
    expect(await screen.findByText('Lines read')).toBeInTheDocument();
    expect(screen.queryByText('Reading the PDF...')).not.toBeInTheDocument();
  });

  it('still creates the project and keeps the file when reading fails', async () => {
    extractPdfText.mockRejectedValue(new Error('boom'));
    const api = await createProjectWith(makePi());
    expect(await screen.findByText(/Could not read this PDF, please enter the lines by hand/)).toBeInTheDocument();
    const [project] = await api.listProjects();
    const { documents } = await api.getProject(project.project?.id ?? project.id);
    expect(documents[0]).toMatchObject({ status: 'needs_manual', fileName: 'order.pdf' });
    expect(await api.getFile(documents[0].fileId)).toBeTruthy();
  });

  it('gives up on a read that never finishes', async () => {
    extractPdfText.mockReturnValue(new Promise(() => {}));
    await expect(readPiFile(makePi().buffer, { timeout: 20 })).resolves.toEqual({ extraction: null, problems: [] });
    await waitFor(() => expect(extractPdfText).toHaveBeenCalled());
  });
});
