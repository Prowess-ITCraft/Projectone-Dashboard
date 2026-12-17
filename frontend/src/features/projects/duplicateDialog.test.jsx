import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { Dialog, DialogBoundary, ErrorBoundary, WENT_WRONG } from '@/components';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from '@/data/local/localApi';
import { createMemoryStorage } from '@/data/local/storage';
import { ADMIN, renderApp } from '@/test/providers.jsx';
import ProjectPage from './ProjectPage.jsx';

/* Invented customer XXXXXX; every file is read as the same sample proforma invoice, so a second upload is a duplicate */
const MISSING = 'The matching document could not be found. You can keep this document or remove it.';
const pdf = (name) => new File(['invented order'], name, { type: 'application/pdf' });

const Routing = () => (
  <Routes>
    <Route path="/projects/:id/*" element={<ProjectPage />} />
  </Routes>
);

function makeApi() {
  const storage = createMemoryStorage();
  const fixtures = { ...createFixtures({ allowPrivate: false }), lookupByHash: () => 'pi' };
  return { storage, api: createLocalApi({ storage, fixtures }) };
}
const project = (api, name = 'XXXXXX') => api.createProject({ customer: { name }, entryPath: 'post_audit', actor: ADMIN });
const upload = (api, p, name) => api.addDocument({ projectId: p.id, type: 'pi', file: pdf(name), actor: ADMIN });

/* The same order uploaded to two projects: the second project holds the duplicate, waiting */
async function crossProject() {
  const { api, storage } = makeApi();
  const first = await project(api);
  const second = await project(api);
  const earlier = (await upload(api, first, 'first.pdf')).document;
  const { document: waiting, duplicateOf } = await upload(api, second, 'second.pdf');
  expect(duplicateOf.id).toBe(earlier.id);
  return { api, storage, first, second, earlier, waiting };
}
const open = async (api, p, actor = ADMIN) => {
  renderApp(<Routing />, { path: `/projects/${p.id}/documents`, api, actor });
  return screen.findByRole('button', { name: 'Compare' });
};
const decide = (dialog, label, reason = 'Checked with the customer') => {
  fireEvent.change(within(dialog).getByLabelText('Reason for the decision'), { target: { value: reason } });
  fireEvent.click(within(dialog).getByRole('button', { name: label }));
};

describe('the duplicate dialog', () => {
  it('opens without a crash and says so when the matching document cannot be found', async () => {
    const { api, storage, first, second, earlier } = await crossProject();
    await storage.delete('documents', earlier.id); // the earlier upload is gone (removed in an older version); the waiting one still points to it
    fireEvent.click(await open(api, second));
    const dialog = await screen.findByRole('alertdialog');
    expect(await within(dialog).findByText(MISSING)).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Cancel the new upload' })).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Replace the earlier one' })).toBeInTheDocument();
    expect(first.id).not.toBe(second.id);
  });

  it('lets the Admin keep the document when the match is gone, and cancel it', async () => {
    const { api, storage, second, earlier, waiting } = await crossProject();
    await storage.delete('documents', earlier.id);
    fireEvent.click(await open(api, second));
    let dialog = await screen.findByRole('alertdialog');
    await within(dialog).findByText(MISSING);
    decide(dialog, 'Replace the earlier one');
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(await screen.findByText('Details')).toBeInTheDocument();
    expect((await api.getDocument(waiting.id)).active).toBe(true);
  });

  it('cancels the new upload when the match is gone', async () => {
    const { api, storage, second, earlier, waiting } = await crossProject();
    await storage.delete('documents', earlier.id);
    fireEvent.click(await open(api, second));
    const dialog = await screen.findByRole('alertdialog');
    await within(dialog).findByText(MISSING);
    decide(dialog, 'Cancel the new upload');
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(await api.getDocument(waiting.id)).toBeNull();
  });

  it('shows both documents when the match is in another project, which can only be cancelled', async () => {
    const { api, second } = await crossProject();
    fireEvent.click(await open(api, second));
    const dialog = await screen.findByRole('alertdialog');
    expect(await within(dialog).findByRole('region', { name: 'Already stored' })).toHaveTextContent('first.pdf');
    expect(within(dialog).getByRole('region', { name: 'New upload' })).toHaveTextContent('second.pdf');
    expect(within(dialog).queryByText(MISSING)).not.toBeInTheDocument();
    expect(within(dialog).getByText(/belongs to another project/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText('Reason for the decision'), { target: { value: 'x' } });
    expect(within(dialog).getByRole('button', { name: 'Replace the earlier one' })).toBeDisabled();
    expect(within(dialog).getByRole('button', { name: 'Cancel the new upload' })).toBeEnabled();
  });

  it('still replaces the earlier document when both are in this project', async () => {
    const { api } = makeApi();
    const p = await project(api);
    const { document: earlier } = await upload(api, p, 'first.pdf');
    const { document: waiting } = await upload(api, p, 'second.pdf');
    fireEvent.click(await open(api, p));
    const dialog = await screen.findByRole('alertdialog');
    expect(await within(dialog).findByRole('region', { name: 'Already stored' })).toHaveTextContent('first.pdf');
    expect(within(dialog).queryByText(MISSING)).not.toBeInTheDocument();
    decide(dialog, 'Replace the earlier one');
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect((await api.getDocument(waiting.id)).supersedes).toBe(earlier.id);
    expect((await api.getDocument(earlier.id)).active).toBe(false);
  });
});

describe('a document waiting for a decision', () => {
  it('can be viewed and removed, next to Compare, with the usual confirmation', async () => {
    const { api, second, waiting } = await crossProject();
    const compare = await open(api, second);
    const row = compare.closest('tr');
    expect(within(row).getByRole('button', { name: 'View original' })).toBeInTheDocument();
    fireEvent.click(within(row).getByRole('button', { name: 'Remove' }));
    const confirm = await screen.findByRole('alertdialog', { name: 'Remove this document?' });
    fireEvent.click(within(confirm).getByRole('button', { name: 'Remove' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Compare' })).not.toBeInTheDocument());
    expect(await api.getDocument(waiting.id)).toBeNull();
  });

  it('cannot be removed once the intake review is confirmed, and says why', async () => {
    const { api, storage, first, earlier } = await crossProject();
    await storage.delete('documents', earlier.id);
    const { document: order } = await upload(api, first, 'third.pdf');
    await api.confirmIntake(first.id, { actor: ADMIN });
    // a waiting duplicate in the confirmed project, as left by an older version
    await storage.put('documents', order.id, { ...order, active: false, pendingDuplicate: true, duplicateOfId: 'gone' });
    const compare = await open(api, first);
    const row = compare.closest('tr');
    expect(within(row).getByRole('button', { name: 'Remove' })).toBeDisabled();
    expect(within(row).getByText('The intake review is confirmed. Reopen it to remove this document.')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: 'View original' })).toBeInTheDocument();
  });
});

describe('the PI of an existing project', () => {
  it('has no Remove action, says why, and still shows View original and Details', async () => {
    const { api } = makeApi();
    const p = await project(api);
    await upload(api, p, 'first.pdf');
    renderApp(<Routing />, { path: `/projects/${p.id}/documents`, api, actor: ADMIN });
    const row = (await screen.findByRole('button', { name: 'View original' })).closest('tr');
    expect(within(row).queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument();
    expect(within(row).getByText('The PI cannot be removed after the project is created.')).toBeInTheDocument();
    expect(within(row).getByRole('button', { name: /Details|Enter details/ })).toBeInTheDocument();
  });

  it('is refused by the data layer too, and stays stored', async () => {
    const { api } = makeApi();
    const p = await project(api);
    const { document } = await upload(api, p, 'first.pdf');
    await expect(api.removeDocument(document.id, { actor: ADMIN })).rejects.toMatchObject({
      code: 'pi_locked',
      message: 'The PI cannot be removed after the project is created.',
    });
    expect(await api.getDocument(document.id)).not.toBeNull();
  });

  it('keeps Remove on a duplicate that is waiting for a decision', async () => {
    const { api, second } = await crossProject();
    const compare = await open(api, second);
    expect(within(compare.closest('tr')).getByRole('button', { name: 'Remove' })).toBeInTheDocument();
  });
});

describe('the error boundary', () => {
  const Boom = () => {
    throw new Error('boom');
  };
  const quiet = (fn) => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    try {
      fn();
    } finally {
      spy.mockRestore();
    }
  };

  it('shows its fallback when a child throws', () => {
    quiet(() => {
      render(
        <ErrorBoundary fallback={<p>fallback</p>}>
          <Boom />
        </ErrorBoundary>,
      );
      expect(screen.getByText('fallback')).toBeInTheDocument();
    });
  });

  it('shows the message inside a dialog whose content throws, and the dialog can still be closed', () => {
    quiet(() => {
      let closed = false;
      render(
        <Dialog open title="Compare" onClose={() => (closed = true)}>
          <Boom />
        </Dialog>,
      );
      const dialog = screen.getByRole('dialog', { name: 'Compare' });
      expect(within(dialog).getByText(WENT_WRONG)).toBeInTheDocument();
      fireEvent.click(within(dialog).getByRole('button', { name: 'Close' }));
      expect(closed).toBe(true);
    });
  });

  it('puts a message dialog in place of a dialog component that throws while rendering', () => {
    quiet(() => {
      render(
        <DialogBoundary onClose={() => {}}>
          <Boom />
        </DialogBoundary>,
      );
      expect(within(screen.getByRole('alertdialog')).getByText('Something went wrong. Please reload.')).toBeInTheDocument();
    });
  });
});
