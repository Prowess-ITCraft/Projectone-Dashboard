import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useSession } from '@/app/session';
import { Card, EmptyState, ErrorState, LoadingState, PageHead, StatusBadge } from '@/components';
import { useApiQuery } from '@/data/api';
import { greetingFor, summarise } from '@/domain/dashboard';
import { moduleLabel } from '@/domain/modules';
import { PROJECT_STATUS } from '@/domain/projects';
import { useEngineers } from '@/features/projects/useEngineers';
import { initialsOf } from '@/lib/initials';
import { ago } from '@/lib/time';

/*
  The Admin's overview. It reads the same records as the Projects page (projects, assignments, accounts) and the
  customer list; every figure is worked out in domain/dashboard.js.
*/
export default function Dashboard() {
  const { data, error, loading, reload } = useApiQuery(async (api) => {
    const [snapshots, customers, waiting] = await Promise.all([api.listProjects(), api.listCustomers(), api.listWaitingReviews()]);
    return { snapshots, customers, waiting };
  });
  const team = useEngineers();
  // the time the page was opened: the greeting, the date and the months are all read from it
  const [openedAt] = useState(() => Date.now());

  if (error) return <ErrorState title="The dashboard could not be loaded" message={error.message} onRetry={reload} />;
  if (loading || team.loading) return <LoadingState label="Loading the dashboard" />;
  return (
    <Overview
      now={new Date(openedAt)}
      waiting={data.waiting}
      data={summarise({ ...data, assignments: team.assignments, engineers: team.engineers, now: openedAt })}
    />
  );
}

function Overview({ data, waiting, now }) {
  const { session } = useSession();
  const first = session?.name?.split(/\s+/)[0];
  const kpis = [
    { label: 'Total projects', value: data.total },
    { label: 'In progress', value: data.inProgress },
    { label: 'Needs attention', value: data.attention.length, warn: true },
    { label: 'Customers', value: data.customers },
  ];

  return (
    <>
      <PageHead
        title={first ? `${greetingFor(now.getHours())}, ${first}` : greetingFor(now.getHours())}
        sub={now.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}
      />

      <dl className="dash-kpis">
        {kpis.map((k) => (
          <div key={k.label}>
            <dt>{k.label}</dt>
            <dd className={`num${k.warn && k.value ? ' warn' : ''}`}>{k.value}</dd>
          </div>
        ))}
      </dl>

      <div className="dash">
        <div className="dash-main">
          <StatusBar statuses={data.statuses} />
          <Months months={data.months} />
          <Recent rows={data.recent} />
        </div>
        <div className="dash-side">
          <Waiting rows={waiting} />
          <Attention rows={data.attention} />
          <Load rows={data.load} />
        </div>
      </div>
    </>
  );
}

function StatusBar({ statuses }) {
  return (
    <Card title="Projects by status">
      <div className="dash-status" role="img" aria-label={statuses.map((s) => `${s.label} ${s.value}`).join(', ')}>
        {statuses
          .filter((s) => s.value > 0)
          .map((s) => (
            <i key={s.key} className={`st-${s.key}`} style={{ flexGrow: s.value }} />
          ))}
      </div>
      <ul className="dash-legend">
        {statuses.map((s) => (
          <li key={s.key}>
            <i className={`st-${s.key}`} aria-hidden="true" />
            {s.label}
            <b className="num">{s.value}</b>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Months({ months }) {
  const most = Math.max(1, ...months.map((m) => m.count));
  return (
    <Card title="Projects created per month">
      <ul className="dash-months">
        {months.map((m) => (
          <li key={m.start} className={m.current ? 'current' : undefined}>
            {/* the number only for months that have projects; an empty month keeps the row's height */}
            <b className="num">{m.count > 0 ? m.count : ''}</b>
            <span className="dash-column" aria-hidden="true">
              <i style={{ height: `${(m.count / most) * 100}%` }} />
            </span>
            <small>{m.label}</small>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Recent({ rows }) {
  return (
    <Card title="Recent projects" className="tbl">
      {rows.length === 0 ? (
        <EmptyState>No projects yet.</EmptyState>
      ) : (
        <div className="scroll">
          <table aria-label="Recent projects">
            <thead>
              <tr>
                <th>Number</th>
                <th>Customer</th>
                <th>Stage</th>
                <th>Status</th>
                <th>Engineer</th>
                <th>Last activity</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="num strong">
                    <Link to={`/projects/${r.id}`}>{r.number}</Link>
                  </td>
                  <td>{r.customer}</td>
                  <td>{r.stage}</td>
                  <td>
                    <StatusBadge tone={PROJECT_STATUS[r.status].tone}>{PROJECT_STATUS[r.status].label}</StatusBadge>
                  </td>
                  <td>
                    {r.engineers.length === 0 ? (
                      <span className="dash-none">None</span>
                    ) : (
                      <span className="dash-people">
                        {r.engineers.map((e) => (
                          <span key={e.engineerId} className="avatar" title={e.name}>
                            <span aria-hidden="true">{initialsOf(e.name)}</span>
                            <span className="sr-only">{e.name}</span>
                          </span>
                        ))}
                      </span>
                    )}
                  </td>
                  <td className="dash-when">{ago(r.lastActivityAt)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

/* The checklists with steps to review, longest waiting first, as the server lists them */
function Waiting({ rows }) {
  return (
    <Card title="Waiting for review">
      {rows.length === 0 ? (
        <EmptyState>Nothing is waiting for review.</EmptyState>
      ) : (
        <ul className="dash-attention" aria-label="Waiting for review">
          {rows.map((r) => (
            <li key={r.checklistId}>
              <Link to={`/projects/${r.projectId}/checklist`}>
                <b className="num">{r.projectNumber}</b>
                <span>{r.customerName}</span>
                <span>{[r.moduleType ? moduleLabel(r.moduleType) : 'Whole project', r.lineTitle].filter(Boolean).join(': ')}</span>
              </Link>
              <span className="dash-reasons">
                <StatusBadge tone="accent">{`${r.stepsWaiting} waiting`}</StatusBadge>
                <StatusBadge tone="neutral">{`${r.stepsDone} of ${r.stepCount} done`}</StatusBadge>
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Attention({ rows }) {
  return (
    <Card title="Needs attention">
      {rows.length === 0 ? (
        <EmptyState>Nothing needs attention.</EmptyState>
      ) : (
        <ul className="dash-attention">
          {rows.map((r) => (
            <li key={r.id}>
              <Link to={`/projects/${r.id}`}>
                <b className="num">{r.number}</b>
                <span>{r.customer}</span>
              </Link>
              <span className="dash-reasons">
                {r.reasons.map((reason) => (
                  <StatusBadge key={reason} tone="danger">
                    {reason}
                  </StatusBadge>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/* The most active engineers; the rest open with "Show all" */
const LOAD_SHOWN = 5;

function Load({ rows }) {
  const [all, setAll] = useState(false);
  const most = Math.max(1, ...rows.flatMap((r) => [r.active, r.done]));
  const shown = all ? rows : rows.slice(0, LOAD_SHOWN);
  return (
    <Card title="Engineer load">
      {rows.length === 0 ? (
        <EmptyState>No engineers yet.</EmptyState>
      ) : (
        <ul className="dash-load">
          {shown.map((r) => (
            <li key={r.id}>
              <span className="dash-name">{r.name}</span>
              {[
                ['Active', r.active, 'st-progress'],
                ['Done', r.done, 'st-done'],
              ].map(([label, value, tone]) => (
                <span key={label} className="dash-bar">
                  <small>{label}</small>
                  <span className="dash-track" aria-hidden="true">
                    <i className={tone} style={{ width: `${(value / most) * 100}%` }} />
                  </span>
                  <b className="num">{value}</b>
                </span>
              ))}
            </li>
          ))}
        </ul>
      )}
      {rows.length > LOAD_SHOWN && (
        <button type="button" className="btn ghost sm dash-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? 'Show fewer' : `Show all ${rows.length}`}
        </button>
      )}
    </Card>
  );
}
