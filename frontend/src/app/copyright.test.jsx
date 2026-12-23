import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, within } from '@testing-library/react';
import App from '@/app/App.jsx';
import { Copyright } from '@/components';
import { renderApp } from '@/test/providers.jsx';

const LINE = /^© \d{4} Prowess ITCraft Pvt Ltd\. All rights reserved\.$/;

afterEach(() => {
  vi.useRealTimers();
  delete window.__narrow;
});

describe('the copyright line', () => {
  it('takes the year from the current date', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2031, 5, 15));
    render(<Copyright />);
    expect(screen.getByText('© 2031 Prowess ITCraft Pvt Ltd. All rights reserved.')).toBeInTheDocument();
  });

  it('is on the sign-in page', async () => {
    renderApp(<App />, { path: '/login', session: null, actor: null });
    expect(await screen.findByText(LINE)).toBeInTheDocument();
  });

  it('is in the account menu on a wide screen, and on no page', async () => {
    renderApp(<App />, { path: '/projects' });
    const trigger = await screen.findByRole('button', { name: /^Account menu/ });
    expect(screen.queryByText(LINE)).not.toBeInTheDocument();
    fireEvent.click(trigger);
    expect(within(screen.getByRole('menu', { name: 'Account' })).getByText(LINE)).toBeInTheDocument();
  });

  it('is at the bottom of the drawer on a small screen, and not in the account menu there', async () => {
    window.__narrow = true;
    renderApp(<App />, { path: '/projects' });
    fireEvent.click(await screen.findByRole('button', { name: 'Expand sidebar' }));
    const drawer = document.getElementById('app-sidebar');
    expect(within(drawer).getByText(LINE)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /^Account menu/ }));
    expect(within(screen.getByRole('menu', { name: 'Account' })).queryByText(LINE)).not.toBeInTheDocument();
  });
});
