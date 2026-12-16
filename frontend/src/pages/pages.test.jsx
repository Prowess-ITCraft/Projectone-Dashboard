import { describe, expect, it } from 'vitest';
import { fireEvent, screen, within } from '@testing-library/react';
import { Route, Routes } from 'react-router-dom';
import { ADMIN, makeApi, renderApp } from '@/test/providers.jsx';
import ImplementationServices from './ImplementationServices.jsx';
import Dashboard from './Dashboard.jsx';
import Detail from './Detail.jsx';
import Questionnaire from './Questionnaire.jsx';

const Routing = () => (
  <Routes>
    <Route path="/dashboard" element={<Dashboard />} />
    <Route path="/services" element={<ImplementationServices />} />
    <Route path="/services/:id/:mode?" element={<Detail />} />
    <Route path="/q/:kind" element={<Questionnaire kind="firewall" />} />
  </Routes>
);

describe('component pages on the data layer', () => {
  it('shows the dashboard from the projects on the data layer', async () => {
    const api = makeApi({ users: [{ id: 'u-eng', name: 'Ravi', email: 'eng@test.com', role: 'engineer', active: true }] });
    const project = await api.createProject({ customer: { name: 'Dash Customer' }, actor: ADMIN });
    renderApp(<Routing />, { path: '/dashboard', api });
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening), ITCraft$/ })).toBeInTheDocument();
    const figure = (label) => screen.getByText(label, { selector: 'dt' }).nextElementSibling.textContent;
    expect(['Total projects', 'In progress', 'Needs attention', 'Customers'].map(figure)).toEqual(['1', '1', '1', '1']);
    const table = screen.getByRole('table', { name: 'Recent projects' });
    expect(within(table).getByRole('link', { name: project.number })).toHaveAttribute('href', `/projects/${project.id}`);
    expect(screen.getByText('No engineer assigned')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'In progress 1, Completed 0, On hold 0, Cancelled 0' })).toBeInTheDocument();
  });

  it('lists the implementation services and filters them', async () => {
    renderApp(<Routing />, { path: '/services' });
    expect(await screen.findByRole('heading', { level: 1, name: 'Implementation services' })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Search implementation services'), { target: { value: 'zzzz' } });
    expect(await screen.findByText(/No services match/)).toBeInTheDocument();
  });

  it('opens AD/DC with its name and description and nothing else yet', async () => {
    renderApp(<Routing />, { path: '/services/ad-dc' });
    expect(await screen.findByRole('heading', { level: 1, name: 'AD/DC' })).toBeInTheDocument();
    expect(screen.queryByText('Work type')).not.toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Export CSV/ })).not.toBeInTheDocument();
  });
});
