import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import App from './App.jsx';
import { ADMIN, ENGINEER, makeApi, renderApp } from '@/test/providers.jsx';
import { NO_COMPONENTS } from '@/features/projects/AdminChecklists.jsx';
import { NO_STEPS } from '@/features/projects/ChecklistTab.jsx';

const renderAt = (path) => renderApp(<App />, { path });

describe('App shell', () => {
  it('renders the overview with the navigation', async () => {
    renderAt('/dashboard');
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument();
  });

  it('redirects unknown paths to the overview', async () => {
    renderAt('/nowhere');
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
  });

  it('shows only built areas in the menu', async () => {
    renderAt('/dashboard');
    const menu = await screen.findByRole('navigation', { name: 'Main' });
    expect(within(menu).getByRole('link', { name: 'Dashboard' })).toBeInTheDocument();
    expect(within(menu).getByRole('link', { name: 'Projects' })).toBeInTheDocument();
    expect(within(menu).queryByRole('link', { name: 'Approvals' })).not.toBeInTheDocument();
  });
});

describe('the top navigation', () => {
  it('marks the current page and opens the questionnaire links under their tab', async () => {
    renderAt('/dashboard');
    const menu = await screen.findByRole('navigation', { name: 'Main' });
    expect(within(menu).getByRole('link', { name: 'Dashboard' })).toHaveAttribute('aria-current', 'page');
    fireEvent.click(within(menu).getByRole('button', { name: 'Questionnaire' }));
    expect(within(menu).getByRole('link', { name: 'Server' })).toHaveAttribute('href', '/q/server');
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(within(menu).queryByRole('link', { name: 'Server' })).not.toBeInTheDocument();
  });

  it('switches the theme and remembers it', async () => {
    document.documentElement.dataset.theme = 'dark';
    renderAt('/dashboard');
    fireEvent.click(await screen.findByRole('button', { name: 'Switch to light theme' }));
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(localStorage.getItem('projectone.theme')).toBe('light');
    fireEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }));
    expect(document.documentElement.dataset.theme).toBe('dark');
  });
});

describe('Reset all data in the account menu', () => {
  afterEach(() => vi.unstubAllEnvs());
  const openMenu = async () => {
    renderAt('/dashboard');
    fireEvent.click(await screen.findByRole('button', { name: /^Account menu/ }));
  };

  it.each([undefined, 'false'])('is hidden when the setting is %j', async (value) => {
    vi.stubEnv('VITE_SHOW_DEV_TOOLS', value);
    await openMenu();
    expect(screen.queryByRole('menuitem', { name: 'Reset all data' })).not.toBeInTheDocument();
  });

  it('is offered when the setting is "true"', async () => {
    vi.stubEnv('VITE_SHOW_DEV_TOOLS', 'true');
    await openMenu();
    expect(screen.getByRole('menuitem', { name: 'Reset all data' })).toBeInTheDocument();
  });
});

describe('App shell on a phone', () => {
  it('starts with the drawer closed and a bottom bar of Dashboard, Projects and More', async () => {
    window.__narrow = true;
    renderAt('/dashboard');
    const bar = await screen.findByRole('navigation', { name: 'Quick' });
    expect(
      within(bar)
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(['Dashboard', 'Projects']);
    expect(within(bar).getByRole('link', { name: 'Dashboard' })).toHaveAttribute('aria-current', 'page');
    expect(within(bar).getByRole('button', { name: 'More' })).toHaveAttribute('aria-expanded', 'false');
    expect(document.getElementById('app-sidebar')).toHaveAttribute('inert');
  });

  it('opens the drawer from More and closes it from the backdrop or Escape', async () => {
    window.__narrow = true;
    renderAt('/dashboard');
    const more = await screen.findByRole('button', { name: 'More' });
    fireEvent.click(more);
    expect(more).toHaveAttribute('aria-expanded', 'true');
    expect(document.getElementById('app-sidebar')).not.toHaveAttribute('inert');

    fireEvent.click(screen.getByRole('button', { name: 'Close navigation' }));
    expect(more).toHaveAttribute('aria-expanded', 'false');

    fireEvent.click(more);
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
  });

  it('closes the drawer after picking a page', async () => {
    window.__narrow = true;
    renderAt('/dashboard');
    fireEvent.click(await screen.findByRole('button', { name: 'More' }));
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Main' })).getByRole('button', { name: 'Implementation services' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Implementation services' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'More' })).toHaveAttribute('aria-expanded', 'false');
  });
});

describe('project tabs', () => {
  it('switches between the tabs of a project without losing the page', async () => {
    const api = makeApi();
    const project = await api.createProject({ customer: { name: 'Tab Customer' }, entryPath: 'post_audit', actor: ADMIN });
    await api.saveLookup(project.id, new File(['x'], 'domain.xlsx')); // an uploaded table keeps its card
    renderApp(<App />, { path: `/projects/${project.id}/documents`, api });
    await screen.findByRole('heading', { level: 1, name: 'Tab Customer' });
    for (const gone of ['Coverage', 'Modules'])
      expect(screen.queryByRole('link', { name: new RegExp(`^${gone}`) })).not.toBeInTheDocument();
    // the lookup table is on the Documents tab, where the page opened
    expect(await screen.findByRole('region', { name: 'Server lookup table' })).toBeInTheDocument();
    expect(screen.queryByText(/No server lookup table yet/)).not.toBeInTheDocument();
    for (const [tab, text] of [
      ['Order lines', /There are no order lines yet/],
      ['Overview', /In strict order/],
      ['Checklist', new RegExp(NO_COMPONENTS.slice(0, 30))],
    ]) {
      fireEvent.click(screen.getByRole('link', { name: new RegExp(`^${tab}`) }));
      expect(await screen.findByText(text)).toBeInTheDocument();
      expect(screen.getByRole('heading', { level: 1, name: 'Tab Customer' })).toBeInTheDocument();
    }
  });
});

describe('the lookup table', () => {
  it('is a section of the Documents tab and no longer on the Overview', async () => {
    const api = makeApi();
    const project = await api.createProject({ customer: { name: 'Tab Customer' }, entryPath: 'post_audit', actor: ADMIN });
    await api.saveLookup(project.id, new File(['x'], 'domain.xlsx'));
    renderApp(<App />, { path: `/projects/${project.id}`, api });
    await screen.findByText(/In strict order/);
    expect(screen.queryByRole('region', { name: 'Server lookup table' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', { name: /^Documents/ }));
    const section = await screen.findByRole('region', { name: 'Server lookup table' });
    expect(within(section).getByLabelText('Choose the lookup sheet')).toBeInTheDocument();
  });
});

describe('App shell when the window changes width', () => {
  it('closes the sidebar when a wide window becomes narrow, so the drawer does not cover the page', async () => {
    const listeners = new Set();
    const original = window.matchMedia;
    let narrow = false;
    window.matchMedia = (query) => ({
      get matches() {
        return /max-width/.test(query) ? narrow : false;
      },
      media: query,
      addEventListener: (_e, l) => listeners.add(l),
      removeEventListener: (_e, l) => listeners.delete(l),
      addListener: (l) => listeners.add(l),
      removeListener: (l) => listeners.delete(l),
    });
    try {
      renderAt('/dashboard');
      await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ });
      expect(document.getElementById('app-sidebar')).not.toBeInTheDocument();
      act(() => {
        narrow = true;
        listeners.forEach((l) => l({ matches: true }));
      });
      expect(document.getElementById('app-sidebar')).toHaveAttribute('inert');
      expect(screen.queryByRole('button', { name: 'Close navigation' })).not.toBeInTheDocument();
    } finally {
      window.matchMedia = original;
    }
  });
});

const ENGINEER_SESSION = { id: ENGINEER.id, email: 'eng@test.com', name: ENGINEER.name, role: 'engineer', mustChangePassword: false };
const asEngineer = (path, api = makeApi()) => renderApp(<App />, { path, api, actor: ENGINEER, session: ENGINEER_SESSION });

describe('an engineer', () => {
  it('sees only My work in the menu, and is sent there from the Admin pages', async () => {
    asEngineer('/dashboard');
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
    const menu = screen.getByRole('navigation', { name: 'Main' });
    expect(within(menu).getByRole('link', { name: 'My work' })).toBeInTheDocument();
    for (const name of ['Dashboard', 'Projects', 'Customers', 'Users', 'Implementation services']) {
      expect(within(menu).queryByRole('link', { name })).not.toBeInTheDocument();
    }
  });

  it('cannot open the Users page', async () => {
    asEngineer('/users');
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Users' })).not.toBeInTheDocument();
  });

  it('sees that there is no published checklist yet on an assigned project', async () => {
    const api = makeApi();
    const project = await api.createProject({ customer: { name: 'Site Co' }, entryPath: 'new_infra', actor: ADMIN });
    asEngineer(`/projects/${project.id}/checklist`, api);
    expect(await screen.findByText(NO_STEPS)).toBeInTheDocument();
    expect(screen.queryByText(/Dell R740/)).not.toBeInTheDocument();
    expect(document.querySelector('.back')).toHaveAttribute('href', '/my-work');
  });

  it('is asked for a new password before anything else after a temporary one', async () => {
    renderApp(<App />, { path: '/my-work', actor: ENGINEER, session: { ...ENGINEER_SESSION, mustChangePassword: true } });
    expect(await screen.findByRole('heading', { level: 1, name: 'Choose a new password' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument();
  });
});

describe('the alerts bell', () => {
  it('shows the unread count, lists alerts newest first, and opens the project of one it marks read', async () => {
    const api = makeApi();
    const project = await api.createProject({ customer: { name: 'Bell Co' }, entryPath: 'new_infra', actor: ADMIN });
    api.server.notifications.push(
      {
        id: 'n1',
        type: 'project_assigned',
        message: 'New project assigned: PRJ-2627-0001, Bell Co',
        projectId: project.id,
        read: false,
        createdAt: 2,
      },
      { id: 'n0', type: 'project_assigned', message: 'An older alert', projectId: null, read: true, createdAt: 1 },
    );
    asEngineer('/my-work', api);
    const bell = await screen.findByRole('button', { name: 'Alerts, 1 unread' });
    fireEvent.click(bell);
    const panel = screen.getByRole('region', { name: 'Alerts' });
    expect(
      within(panel)
        .getAllByRole('button')
        .slice(1)
        .map((b) => b.textContent),
    ).toEqual([expect.stringContaining('New project assigned: PRJ-2627-0001, Bell Co'), expect.stringContaining('An older alert')]);
    fireEvent.click(within(panel).getByRole('button', { name: /New project assigned/ }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Bell Co' })).toBeInTheDocument();
    await waitFor(() => expect(api.server.notifications[0].read).toBe(true));
    expect(await screen.findByRole('button', { name: 'Alerts' })).toBeInTheDocument();
  });
});
