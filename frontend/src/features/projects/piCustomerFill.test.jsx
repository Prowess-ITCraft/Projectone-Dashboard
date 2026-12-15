import { beforeAll, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { createFixtures } from '@/data/fixtures';
import { createLocalApi } from '@/data/local/localApi';
import { createMemoryStorage } from '@/data/local/storage';
import { makePi } from '@/test/makePi';
import { makePdf } from '@/test/makePdf';
import { ADMIN, renderApp } from '@/test/providers.jsx';
import CustomerPage from '../customers/CustomerPage.jsx';
import NewProjectPage, { NOT_FOUND } from './NewProjectPage.jsx';

/* Every PDF here is generated in the test with invented data (customer XXXXXX) */
beforeAll(() => {
  globalThis.DOMMatrix ??= class {};
});

const NAME = 'M/S XXXXXX Limited';
const pdf = (bytes, name = 'order.pdf') => new File([bytes], name, { type: 'application/pdf' });
const orderInput = () => screen.getByLabelText(/drop it here, Order document/);
const field = (label) => screen.getByLabelText(label);
const choose = (bytes, name) => fireEvent.change(orderInput(), { target: { files: [pdf(bytes, name)] } });
const marks = () => screen.queryAllByText('Please check');

async function open({ api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }) }) } = {}) {
  renderApp(
    <Routes>
      <Route path="/projects/new" element={<NewProjectPage />} />
      <Route path="/customers/:id" element={<CustomerPage />} />
      <Route path="/projects/:id/*" element={<p>project page</p>} />
    </Routes>,
    { path: '/projects/new', api, actor: ADMIN },
  );
  await screen.findByLabelText('Customer name');
  return api;
}

describe('customer details from the PI', () => {
  it('puts the PI upload above the customer fields', async () => {
    await open();
    const upload = screen.getByRole('group', { name: 'Order document' });
    const name = field('Customer name');
    expect(upload.compareDocumentPosition(name) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByLabelText('Contact phone')).toBeInTheDocument();
  });

  it('fills the empty fields as soon as the PI is chosen, marks them, and saves nothing yet', async () => {
    const api = await open();
    const added = vi.spyOn(api, 'addDocument');
    choose(makePi({ block: 'labelled', margin: 18 }));
    await waitFor(() => expect(field('Customer name')).toHaveValue(NAME));
    expect(field('Address')).toHaveValue('Plot 1, Example Estate, Sample City 400001');
    expect(field('Contact person')).toHaveValue('A. Contact');
    expect(field('Contact email')).toHaveValue('contact@xxxxxx.example.invalid');
    expect(field('Contact phone')).toHaveValue('+91 90000 00000');
    expect(field('GSTIN')).toHaveValue('27AAAAA0000A1Z5');
    expect(marks()).toHaveLength(6);
    expect(added).not.toHaveBeenCalled();
    expect(await api.listProjects()).toHaveLength(0);
    expect(await api.listCustomers()).toHaveLength(0);
    // the filled name is checked against the customers that exist
    expect(screen.queryByText(NOT_FOUND)).not.toBeInTheDocument();
  });

  it('keeps what was typed, and fills only the empty fields', async () => {
    await open();
    fireEvent.change(field('Customer name'), { target: { value: 'Typed Name Ltd' } });
    fireEvent.change(field('Contact person'), { target: { value: 'Typed Person' } });
    choose(makePi({ block: 'labelled' }));
    await waitFor(() => expect(field('Address')).toHaveValue('Plot 1, Example Estate, Sample City 400001'));
    expect(field('Customer name')).toHaveValue('Typed Name Ltd');
    expect(field('Contact person')).toHaveValue('Typed Person');
    expect(marks()).toHaveLength(4); // address, email, phone and GSTIN
  });

  it('takes the mark away when a field is edited, and removing the file clears what was filled and not edited', async () => {
    await open();
    choose(makePi({ block: 'labelled' }));
    await waitFor(() => expect(field('Customer name')).toHaveValue(NAME));
    fireEvent.change(field('Address'), { target: { value: 'Edited address' } });
    expect(marks()).toHaveLength(5);
    fireEvent.click(screen.getByRole('button', { name: 'Remove order document' }));
    await waitFor(() => expect(field('Customer name')).toHaveValue(''));
    expect(field('Address')).toHaveValue('Edited address'); // edited, so it stays
    expect(field('GSTIN')).toHaveValue('');
    expect(marks()).toHaveLength(0);
  });

  it('replaces the fills of one PI with those of the next, and does not read a purchase order', async () => {
    await open();
    choose(makePi({ block: 'labelled' }));
    await waitFor(() => expect(field('Customer name')).toHaveValue(NAME));
    fireEvent.click(screen.getByRole('button', { name: 'Remove order document' }));
    await waitFor(() => expect(field('Customer name')).toHaveValue(''));
    choose(makePi({ block: 'basic', margin: 18 }));
    await waitFor(() => expect(field('Customer name')).toHaveValue(NAME));
    expect(field('GSTIN')).toHaveValue(''); // the second PI has no GSTIN
    expect(field('Customer name')).toHaveValue(NAME);
    fireEvent.click(screen.getByRole('button', { name: 'Purchase order' }));
    await waitFor(() => expect(field('Customer name')).toHaveValue(''));
    expect(marks()).toHaveLength(0);
  });

  it.each([
    ['a PI with no Bill To block', () => makePi({ block: 'none' })],
    ['a scan (no text)', () => makePdf([[]])],
  ])('leaves the fields empty and says so for %s', async (_label, build) => {
    await open();
    choose(build());
    expect(await screen.findByText(NOT_FOUND)).toBeInTheDocument();
    expect(field('Customer name')).toHaveValue('');
    expect(marks()).toHaveLength(0);
    // and the form still works by hand
    fireEvent.change(field('Customer name'), { target: { value: 'By Hand Ltd' } });
    expect(field('Customer name')).toHaveValue('By Hand Ltd');
  });

  it('does nothing when an existing customer is chosen', async () => {
    const api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }) });
    await api.createProject({ customer: { name: NAME, gstin: '27AAAAA0000A1Z5' }, entryPath: 'new_infra', actor: ADMIN });
    await open({ api });
    fireEvent.change(field('GSTIN'), { target: { value: '27AAAAA0000A1Z5' } });
    fireEvent.click(await screen.findByRole('button', { name: /Use CUS-/ }));
    choose(makePi({ block: 'labelled' }));
    await act(async () => {});
    expect(screen.getByText(/added to the existing customer/)).toBeInTheDocument();
    expect(screen.queryByText(NOT_FOUND)).not.toBeInTheDocument();
    expect(marks()).toHaveLength(0);
  });

  it('shows the similar customer warning for the name it filled in', async () => {
    const api = createLocalApi({ storage: createMemoryStorage(), fixtures: createFixtures({ allowPrivate: false }) });
    await api.createProject({ customer: { name: 'XXXXXX Limited' }, entryPath: 'new_infra', actor: ADMIN });
    await open({ api });
    choose(makePi({ block: 'basic' }));
    expect(await screen.findByText('A customer with a similar name exists')).toBeInTheDocument();
  });

  it('creates the customer with the phone, and the customer page shows it', async () => {
    const api = await open();
    choose(makePi({ block: 'labelled' }));
    await waitFor(() => expect(field('Contact phone')).toHaveValue('+91 90000 00000'));
    fireEvent.change(field('Contact phone'), { target: { value: '+91 91111 11111' } });
    fireEvent.click(screen.getByRole('button', { name: 'Restructuring' }));
    fireEvent.click(screen.getByRole('button', { name: 'Create project' }));
    await screen.findByText('project page');
    const [customer] = await api.listCustomers();
    expect(customer).toMatchObject({ name: NAME, phone: '+91 91111 11111', email: 'contact@xxxxxx.example.invalid' });

    renderApp(
      <Routes>
        <Route path="/customers/:id" element={<CustomerPage />} />
      </Routes>,
      { path: `/customers/${customer.id}`, api, actor: ADMIN },
    );
    const card = (await screen.findAllByText('Contact phone')).at(-1).closest('dl');
    expect(within(card).getByText('+91 91111 11111')).toBeInTheDocument();
  });
});
