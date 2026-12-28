import { describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { demoAccount } from '@/app/session.jsx';
import { SIGNED_IN, makeApi, renderApp } from '@/test/providers.jsx';
import { ProjectSteps, STEPS } from './ProjectSteps.jsx';

const ADMIN_USER = { id: 'u-admin', name: 'Head Admin', email: 'admin@test.com', role: 'admin' };
const ENGINEER_USER = { id: 'u-eng', name: 'Engineer 01', email: 'engineer01@test.com', role: 'engineer' };
const PASSWORDS = { 'admin@test.com': 'admin password', 'engineer01@test.com': 'engineer password' };

const signedOut = (path = '/dashboard', server = {}) => {
  const api = makeApi({ users: [ADMIN_USER, ENGINEER_USER], passwords: PASSWORDS, ...server });
  return renderApp(<App />, { path, api, session: null, actor: null });
};

const signIn = (email, password) => {
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: email } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
};

describe('demo access box', () => {
  it('appears only in development, and only when its account is set in the local env file', () => {
    expect(demoAccount({ DEV: true, VITE_DEMO_EMAIL: 'a@test.com', VITE_DEMO_PASSWORD: 'pw' })).toEqual({
      email: 'a@test.com',
      password: 'pw',
    });
    expect(demoAccount({ DEV: false, VITE_DEMO_EMAIL: 'a@test.com', VITE_DEMO_PASSWORD: 'pw' })).toBeNull();
    expect(demoAccount({ DEV: true })).toBeNull();
  });

  it('is not on the sign-in page without that setting', async () => {
    signedOut();
    await screen.findByRole('heading', { level: 1, name: 'Welcome' });
    expect(screen.queryByText('Demo access')).not.toBeInTheDocument();
  });
});

describe('sign-in gate', () => {
  it('sends a signed-out visit to the sign-in page', async () => {
    signedOut();
    expect(await screen.findByRole('heading', { level: 1, name: 'Welcome' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument();
  });

  it('checks the fields before trying to sign in', async () => {
    const { api } = signedOut();
    fireEvent.click(await screen.findByRole('button', { name: 'Sign in' }));
    expect(screen.getByText('Enter your email.')).toBeInTheDocument();
    expect(screen.getByText('Enter your password.')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'not-an-email' } });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(screen.getByText('Enter a valid email address.')).toBeInTheDocument();
    expect(api.server.calls).toEqual([]);
  });

  it('shows the one answer the server gives for a wrong email or password', async () => {
    signedOut();
    await screen.findByLabelText('Email');
    signIn('engineer01@test.com', 'wrong');
    expect(await screen.findByText('That email and password do not match.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'Welcome' })).toBeInTheDocument();
  });

  it('signs an Admin in to the dashboard', async () => {
    signedOut('/login');
    await screen.findByLabelText('Email');
    signIn('admin@test.com', 'admin password');
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Account menu, Head Admin' })).toBeInTheDocument();
  });

  it('signs an engineer in to My work, even when they were headed for an Admin page', async () => {
    signedOut('/projects');
    await screen.findByLabelText('Email');
    signIn('engineer01@test.com', 'engineer password');
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
  });

  it('signs an engineer with exactly one assigned project in to My work, not into the project', async () => {
    const api = makeApi({ users: [ADMIN_USER, ENGINEER_USER], passwords: PASSWORDS });
    const project = await api.createProject({ customer: { name: 'Site Co' }, actor: { role: 'admin', name: 'Head Admin' } });
    api.assign(project.id, ENGINEER_USER.id);
    // signed out while on that project's page, as after a session ends or a sign-out there
    renderApp(<App />, { path: `/projects/${project.id}/checklist`, api, session: null, actor: null });
    await screen.findByLabelText('Email');
    signIn('engineer01@test.com', 'engineer password');
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: /Site Co/ })).toBeInTheDocument();
  });

  it('asks for a new password after signing in with a temporary one, then opens the app', async () => {
    signedOut('/login', { users: [ADMIN_USER, { ...ENGINEER_USER, mustChangePassword: true }] });
    await screen.findByLabelText('Email');
    signIn('engineer01@test.com', 'engineer password');
    expect(await screen.findByRole('heading', { level: 1, name: 'Choose a new password' })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'engineer password' } });
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'short' } });
    fireEvent.change(screen.getByLabelText('New password again'), { target: { value: 'different' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save and continue' }));
    expect(screen.getByText('The password does not meet every rule below.')).toBeInTheDocument();
    expect(screen.getByText('The two new passwords do not match.')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'Tall-ladder-42' } });
    fireEvent.change(screen.getByLabelText('New password again'), { target: { value: 'Tall-ladder-42' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save and continue' }));
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
  });

  it('ticks each password rule as it is met, and holds the name and email against the new password', async () => {
    renderApp(<App />, { path: '/dashboard', session: { ...SIGNED_IN, name: 'Priya Shah', mustChangePassword: true } });
    const field = await screen.findByLabelText('New password');
    const rules = within(screen.getByRole('list', { name: 'Password rules' }));
    const unmet = () => rules.queryAllByText('(not met yet)').map((e) => e.parentElement.textContent.replace(' (not met yet)', ''));
    const items = () => rules.getAllByRole('listitem');
    const marked = (name) => items().filter((li) => li.classList.contains(name)).length;
    expect(unmet()).toHaveLength(6);
    expect(marked('is-unmet')).toBe(0); // nothing is red before anything is typed
    expect(screen.getByText('Very common passwords are not allowed.')).toBeInTheDocument();
    fireEvent.change(field, { target: { value: 'priya-1' } });
    expect([marked('is-unmet'), marked('is-met')]).toEqual([3, 3]);
    expect(unmet()).toEqual(['At least 10 characters', 'An uppercase letter', 'Does not contain your name or email']);
    fireEvent.change(field, { target: { value: 'Tall-ladder-42' } });
    expect(unmet()).toEqual([]);
    expect([marked('is-unmet'), marked('is-met')]).toEqual([0, 6]);
  });

  it('shows the same rules in the Change password dialog', async () => {
    const { api } = renderApp(<App />, { path: '/dashboard' });
    fireEvent.click(await screen.findByRole('button', { name: 'Account menu, ITCraft' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Change password' }));
    const dialog = within(screen.getByRole('dialog'));
    expect(dialog.getByRole('list', { name: 'Password rules' })).toBeInTheDocument();
    fireEvent.change(dialog.getByLabelText('Current password'), { target: { value: 'anything' } });
    fireEvent.change(dialog.getByLabelText('New password'), { target: { value: 'too weak' } });
    fireEvent.change(dialog.getByLabelText('New password again'), { target: { value: 'too weak' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Change password' }));
    expect(dialog.getByText('The password does not meet every rule below.')).toBeInTheDocument();
    expect(api.server.calls).toEqual([]);
  });

  const TOO_COMMON = 'This password is too common. Choose one that is harder to guess.';
  const refusing = (error) => {
    const view = renderApp(<App />, { path: '/dashboard', session: { ...SIGNED_IN, mustChangePassword: true } });
    view.api.changePassword = vi.fn().mockRejectedValue(error);
    return view;
  };
  const fill = () => {
    fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'the old one' } });
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'Tall-ladder-42' } });
    fireEvent.change(screen.getByLabelText('New password again'), { target: { value: 'Tall-ladder-42' } });
  };

  it('shows the server refusing a new password next to that field, and sends nothing while it is typed', async () => {
    const { api } = refusing(Object.assign(new Error(TOO_COMMON), { code: 'weak_password' }));
    const field = await screen.findByLabelText('New password');
    fill();
    expect(api.changePassword).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Save and continue' }));
    const refusal = await screen.findByText(TOO_COMMON);
    expect(refusal).toHaveClass('field-error');
    expect(field).toHaveAttribute('aria-invalid', 'true');
    expect(field).toHaveAccessibleDescription(expect.stringContaining(TOO_COMMON));
    expect(field).toHaveFocus();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    // still marked while another field is edited, gone once the password itself changes
    fireEvent.change(screen.getByLabelText('New password again'), { target: { value: 'Tall-ladder-4' } });
    expect(screen.getByText(TOO_COMMON)).toBeInTheDocument();
    fireEvent.change(field, { target: { value: 'Tall-ladder-43' } });
    expect(screen.queryByText(TOO_COMMON)).not.toBeInTheDocument();
    expect(api.changePassword).toHaveBeenCalledTimes(1);
  });

  it('keeps any other refusal above the form', async () => {
    refusing(Object.assign(new Error('The current password is not right.'), { code: 'wrong_password' }));
    const field = await screen.findByLabelText('New password');
    fill();
    fireEvent.click(screen.getByRole('button', { name: 'Save and continue' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('The current password is not right.');
    expect(field).not.toHaveAttribute('aria-invalid');
  });

  it('shows the refusal next to New password in the Change password dialog too', async () => {
    const { api } = renderApp(<App />, { path: '/dashboard' });
    api.changePassword = vi.fn().mockRejectedValue(Object.assign(new Error(TOO_COMMON), { code: 'weak_password' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Account menu, ITCraft' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Change password' }));
    const dialog = within(screen.getByRole('dialog'));
    fill();
    fireEvent.click(dialog.getByRole('button', { name: 'Change password' }));
    expect(await dialog.findByText(TOO_COMMON)).toHaveClass('field-error');
    expect(dialog.getByLabelText('New password')).toHaveFocus();
  });

  it('shows and hides the password', async () => {
    signedOut();
    const field = await screen.findByLabelText('Password');
    expect(field).toHaveAttribute('type', 'password');
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }));
    expect(field).toHaveAttribute('type', 'text');
    expect(screen.getByRole('button', { name: 'Hide password' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('signs out from the profile menu and returns to the sign-in page, and the navigation has no sign out button', async () => {
    renderApp(<App />, { path: '/dashboard' });
    const menu = await screen.findByRole('navigation', { name: 'Main' });
    expect(within(menu).queryByRole('button', { name: /Sign out/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Account menu, ITCraft' }));
    fireEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Welcome' })).toBeInTheDocument();
  });

  it('shows the signed-in person in a profile menu for an Admin and for an engineer, closing on Escape and outside click', async () => {
    const view = renderApp(<App />, { path: '/dashboard' });
    const badge = await screen.findByRole('button', { name: 'Account menu, ITCraft' });
    expect(badge).toHaveTextContent('IT');
    expect(badge).toHaveAttribute('aria-expanded', 'false');
    fireEvent.click(badge);
    const menu = screen.getByRole('menu', { name: 'Account' });
    expect(within(menu).getByText('ITCraft')).toBeInTheDocument();
    expect(within(menu).getByText('itcraft@test.com')).toBeInTheDocument();
    expect(within(menu).getByText('Admin')).toBeInTheDocument();
    expect(within(menu).getByRole('menuitem', { name: 'Change password' })).toBeInTheDocument();
    expect(within(menu).getByRole('menuitem', { name: 'Sign out' })).toBeInTheDocument();
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(badge).toHaveFocus();
    fireEvent.click(badge);
    fireEvent.mouseDown(document.body);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    view.unmount();

    const engineer = { id: 'u-eng', email: 'ravi@test.com', name: 'Ravi Kumar', role: 'engineer', mustChangePassword: false };
    renderApp(<App />, { path: '/my-work', session: engineer, actor: undefined });
    const engineerBadge = await screen.findByRole('button', { name: 'Account menu, Ravi Kumar' });
    expect(engineerBadge).toHaveTextContent('RK');
    fireEvent.click(engineerBadge);
    expect(within(screen.getByRole('menu')).getByText('Engineer')).toBeInTheDocument();
  });

  it('returns to the sign-in page and says why when the session ends', async () => {
    const api = makeApi({ users: [ADMIN_USER], me: ADMIN_USER });
    renderApp(<App />, { path: '/dashboard', api, session: undefined, actor: undefined });
    await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ });
    act(() => api.endSession('session_expired'));
    expect(await screen.findByText('Your session ended after a period without activity. Sign in again.')).toBeInTheDocument();
  });

  it('sends a signed-in visit to the sign-in page on to the app', async () => {
    renderApp(<App />, { path: '/login' });
    expect(await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ })).toBeInTheDocument();
  });
});

describe('theme button on the sign-in page', () => {
  const asComputer = (scheme) => {
    const original = window.matchMedia;
    window.matchMedia = (query) => ({
      matches: query.includes('prefers-color-scheme') ? query.includes(scheme) : original(query).matches,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    });
    return () => (window.matchMedia = original);
  };

  it('switches the theme and keeps it in the same stored preference as the top bar button', async () => {
    document.documentElement.dataset.theme = 'dark';
    signedOut();
    fireEvent.click(await screen.findByRole('button', { name: 'Switch to light theme' }));
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(localStorage.getItem('projectone.theme')).toBe('light');
    expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeInTheDocument();
  });

  it('starts from the stored choice, whatever the computer prefers', async () => {
    const restore = asComputer('light');
    localStorage.setItem('projectone.theme', 'dark');
    signedOut();
    expect(await screen.findByRole('button', { name: 'Switch to light theme' })).toBeInTheDocument();
    expect(document.documentElement.dataset.theme).toBe('dark');
    restore();
  });

  it('follows the computer until a theme is chosen, without storing anything', async () => {
    const restore = asComputer('light');
    signedOut();
    expect(await screen.findByRole('button', { name: 'Switch to dark theme' })).toBeInTheDocument();
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(localStorage.getItem('projectone.theme')).toBeNull();
    restore();
  });
});

describe('project steps panel', () => {
  const stateOf = () => screen.getAllByRole('listitem').map((li) => li.dataset.state);

  it('lists the four steps of a project under its heading', () => {
    render(<ProjectSteps />);
    expect(screen.getByRole('heading', { name: 'What happens when you run a project' })).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').map((li) => within(li).getByText(/./, { selector: 'b' }).textContent)).toEqual(
      STEPS.map((s) => s.title),
    );
  });

  it('lights the steps one after another, rests on all done, then starts again', () => {
    vi.useFakeTimers();
    try {
      render(<ProjectSteps intervalMs={1000} />);
      expect(stateOf()).toEqual(['current', 'pending', 'pending', 'pending']);
      act(() => vi.advanceTimersByTime(1000));
      expect(stateOf()).toEqual(['done', 'current', 'pending', 'pending']);
      act(() => vi.advanceTimersByTime(3000));
      expect(stateOf()).toEqual(['done', 'done', 'done', 'done']);
      act(() => vi.advanceTimersByTime(2000));
      expect(stateOf()).toEqual(['current', 'pending', 'pending', 'pending']);
    } finally {
      vi.useRealTimers();
    }
  });

  it('shows every step done and does not move when reduced motion is on', () => {
    const original = window.matchMedia;
    window.matchMedia = (query) => ({ ...original(query), matches: /reduce/.test(query) });
    vi.useFakeTimers();
    try {
      render(<ProjectSteps intervalMs={1000} />);
      expect(stateOf()).toEqual(['done', 'done', 'done', 'done']);
      act(() => vi.advanceTimersByTime(5000));
      expect(stateOf()).toEqual(['done', 'done', 'done', 'done']);
    } finally {
      vi.useRealTimers();
      window.matchMedia = original;
    }
  });
});
