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
  const background = []; // the paths asked for in the background
  const fetchImpl = async (url, init) => {
    const at = url.replace(/^\/api/, '');
    asked.push(at);
    if (init.headers['X-Background']) background.push(at);
    const answer = ANSWERS[at] ?? [];
    return { ok: true, status: 200, json: async () => structuredClone(answer) };
  };
  const api = createHttpApi({ fixtures: createFixtures({ allowPrivate: false }), fetchImpl });
  renderApp(<App />, { path, api, session, actor: session });
  const times = (at) => asked.filter((x) => x === at).length;
  return { api, asked, background, times };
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

  it.each([
    ['the Overview tab', '/projects/p1', ADMIN],
    ["the Admin's Checklist tab", '/projects/p1/checklist', ADMIN],
    ["the engineer's checklist", '/projects/p1/checklist', ENGINEER],
  ])('asks in the background when %s refreshes itself, and not when a person opens it', async (_, path, who) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const { api, asked, background, times } = open(path, who);
    await screen.findByRole('heading', { level: 1, name: 'Site Co' }, SLOW);
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(times('/projects/p1/checklists')).toBe(1);
    expect(background).toEqual([]);

    // a minute untouched: the checklist refreshes and the alerts are read, and nothing counts as activity
    asked.length = 0;
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(times('/projects/p1/checklists')).toBeGreaterThanOrEqual(5);
    expect(background).toEqual(asked);

    // coming back to the tab is not yet doing something in it
    asked.length = 0;
    background.length = 0;
    await act(async () => fireEvent(document, new Event('visibilitychange')));
    expect(times('/projects/p1/checklists')).toBe(1);
    expect(background).toEqual(asked);

    // a change made here reads everything again as the person's own requests
    asked.length = 0;
    background.length = 0;
    await act(() => api.markAllNotificationsRead());
    expect(times('/projects/p1/checklists')).toBe(1);
    expect(background).toEqual([]);
  });

  it('gives a person their own request while a background one is still on its way', async () => {
    const sent = [];
    const fetchImpl = async (url, init) => {
      sent.push(init.headers['X-Background'] ?? null);
      return { ok: true, status: 200, json: async () => [] };
    };
    const api = createHttpApi({ fixtures: createFixtures({ allowPrivate: false }), fetchImpl });
    await Promise.all([api.listChecklists('p1', { background: true }), api.listChecklists('p1'), api.listChecklists('p1')]);
    expect(sent).toEqual(['1', null]);
  });

  it('marks a refresh of the lookup sheets as background', async () => {
    const sent = [];
    const fetchImpl = async (url, init) => {
      sent.push(init.headers['X-Background'] ?? null);
      return { ok: true, status: 200, json: async () => ({ lookup: null }) };
    };
    const api = createHttpApi({ fixtures: createFixtures({ allowPrivate: false }), fetchImpl });
    for (const options of [undefined, { background: true }]) {
      await api.getLookup('p1', options);
      await api.getFirewallPolicy('p1', options);
    }
    expect(sent).toEqual([null, null, '1', '1']);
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
