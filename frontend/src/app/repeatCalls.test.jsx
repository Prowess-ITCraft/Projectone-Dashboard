/* Each screen asks the server for a thing once, however many of its parts show it */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen, waitFor } from '@testing-library/react';
import App from '@/app/App.jsx';
import { createFixtures } from '@/data/fixtures';
import { createHttpApi } from '@/data/http/httpApi.js';
import { renderApp } from '@/test/providers.jsx';

const ADMIN = { id: 'u-admin', name: 'Head Admin', email: 'admin@test.com', role: 'admin' };
const ENGINEER = { id: 'u-eng', name: 'Engineer 01', email: 'engineer01@test.com', role: 'engineer' };
const PROJECT = { id: 'p1', number: 'PRJ-1', customerId: 'c1', siteIds: [], status: 'in_progress', createdAt: 0 };

const ANSWERS = {
  '/store/projects/p1': PROJECT,
  '/store/projects': [PROJECT],
  '/store/customers': [{ id: 'c1', number: 'C-1', name: 'Site Co' }],
  '/notifications': { unread_count: 0, items: [] },
  '/projects/p1/checklists': [],
  '/projects/p1/checklist': { limits: { accepted: [] }, steps: [], paths: [] },
  '/projects/p1/work': {
    project: { id: 'p1', number: 'PRJ-1', customer_name: 'Site Co' },
    lines: [],
    limits: { accepted: [] },
    steps: [],
    paths: [],
  },
  '/my/projects': [
    { id: 'p1', number: 'PRJ-1', customer_name: 'Site Co', status: 'in_progress', relation: 'active', step_count: 0, steps_done: 0 },
  ],
  '/projects/p1/lookups/domain': { lookup: null },
};

/* The real HTTP api over a server that answers from the table above and notes each path asked for */
function open(path, session) {
  const asked = [];
  const fetchImpl = async (url) => {
    const at = url.replace(/^\/api/, '');
    asked.push(at);
    const answer = ANSWERS[at] ?? [];
    return { ok: true, status: 200, json: async () => structuredClone(answer) };
  };
  const api = createHttpApi({ fixtures: createFixtures({ allowPrivate: false }), fetchImpl });
  renderApp(<App />, { path, api, session, actor: session });
  const times = (at) => asked.filter((x) => x === at).length;
  return { api, asked, times };
}

// the first page of a run is compiled on demand, which takes a slow machine more than the default second
const SLOW = { timeout: 15_000 };

const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

afterEach(() => vi.useRealTimers());

describe('one request for what a screen shows', { timeout: 60_000 }, () => {
  it('reads the checklists once on the Overview tab', async () => {
    const { times } = open('/projects/p1', ADMIN);
    await screen.findByRole('heading', { level: 1, name: 'Site Co' }, SLOW);
    await settle();
    expect(times('/projects/p1/checklists')).toBe(1);
    expect(times('/notifications')).toBe(1);
  });

  it('reads the checklists once on the Checklist tab', async () => {
    const { times } = open('/projects/p1/checklist', ADMIN);
    await screen.findByRole('heading', { level: 1, name: 'Site Co' }, SLOW);
    await settle();
    expect(times('/projects/p1/checklists')).toBe(1);
    expect(times('/projects/p1/checklist')).toBe(1);
  });

  it('reads them once per refresh, ten seconds apart, after moving between tabs', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { asked, times } = open('/projects/p1', ADMIN);
    await screen.findByRole('heading', { level: 1, name: 'Site Co' }, SLOW);
    await act(() => vi.advanceTimersByTimeAsync(3000));
    fireEvent.click(screen.getByRole('link', { name: 'Checklist' }));
    await waitFor(() => expect(times('/projects/p1/checklist')).toBe(1));
    await act(() => vi.advanceTimersByTimeAsync(100));
    asked.length = 0;
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(times('/projects/p1/checklists')).toBe(1);
    expect(times('/projects/p1/checklist')).toBe(1);
  });

  it("opens an engineer's project with the checklist read once", async () => {
    const { times } = open('/projects/p1/checklist', ENGINEER);
    await screen.findByRole('heading', { level: 1, name: 'Site Co' }, SLOW);
    await settle();
    expect(times('/projects/p1/work')).toBe(1);
    expect(times('/projects/p1/checklist')).toBe(0);
    expect(times('/projects/p1/checklists')).toBe(1);
  });

  it('reads the alerts once for the bell and My work, and again after they change', async () => {
    const { api, times } = open('/my-work', ENGINEER);
    await screen.findByRole('heading', { level: 1, name: /^Good (morning|afternoon|evening)/ }, SLOW);
    await screen.findByRole('link', { name: /Site Co/ });
    await settle();
    expect(times('/notifications')).toBe(1);
    await act(() => api.markAllNotificationsRead());
    await settle();
    expect(times('/notifications')).toBe(2);
  });
});
