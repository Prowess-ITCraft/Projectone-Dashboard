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
  it('lists the checklists waiting for review, each leading to the checklists of its project', async () => {
    const api = makeApi();
    renderApp(<Routing />, { path: '/dashboard', api });
    expect(await screen.findByText('Nothing is waiting for review.')).toBeInTheDocument();
    api.server.waitingReviews = [
      {
        projectId: 'p1',
        projectNumber: 'PRJ-1',
        customerName: 'Alpha Ltd',
        checklistId: 'c1',
        moduleType: 'nas',
        lineTitle: null,
        stepCount: 5,
        stepsDone: 3,
        stepsWaiting: 2,
        stepsApproved: 1,
        waitingSince: 1,
      },
    ];
    api.refresh();
    const list = await screen.findByRole('list', { name: 'Waiting for review' });
    expect(within(list).getByRole('link')).toHaveAttribute('href', '/projects/p1/checklist');
    expect(list).toHaveTextContent('PRJ-1Alpha LtdNAS2 waiting3 of 5 done');
  });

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

  it('shows the five busiest engineers on the load card, and the rest after "Show all"', async () => {
    const users = Array.from({ length: 7 }, (_, i) => ({
      id: `u-${i}`,
      name: `Engineer 0${i + 1}`,
      email: `e${i}@test.com`,
      role: 'engineer',
      active: true,
    }));
    const api = makeApi({ users });
    const project = await api.createProject({ customer: { name: 'Load Customer' }, actor: ADMIN });
    // the last two engineers are the only ones with a project, so they come first
    api.assign(project.id, 'u-5');
    api.assign(project.id, 'u-6');
    renderApp(<Routing />, { path: '/dashboard', api });
    const card = (await screen.findByRole('heading', { name: 'Engineer load' })).closest('.card');
    const names = () =>
      within(card)
        .getAllByText(/^Engineer 0\d$/)
        .map((n) => n.textContent);
    expect(names()).toEqual(['Engineer 06', 'Engineer 07', 'Engineer 01', 'Engineer 02', 'Engineer 03']);
    fireEvent.click(within(card).getByRole('button', { name: 'Show all 7' }));
    expect(names()).toHaveLength(7);
    fireEvent.click(within(card).getByRole('button', { name: 'Show fewer' }));
    expect(names()).toHaveLength(5);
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
