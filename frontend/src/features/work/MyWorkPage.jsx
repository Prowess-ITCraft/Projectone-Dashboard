import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRightIcon, CaretRightIcon } from '@phosphor-icons/react';
import { useSession } from '@/app/session';
import { Card, EmptyState, ErrorState, LoadingState, PageHead, StatusBadge } from '@/components';
import { useApi, useApiQuery } from '@/data/api';
import { greetingFor } from '@/domain/dashboard';
import { moduleLabel } from '@/domain/modules';
import { workTypeLabel } from '@/domain/projects';
import { formatTimestamp, pastChip } from '@/features/projects/labels';
import { ago } from '@/lib/time';

const progressText = (p) => (p.stepCount ? `${p.stepsDone} of ${p.stepCount} steps complete` : 'No checklist steps yet');
/* "Ravi" for "Ravi Kumar"; a numbered account such as "Engineer 01" keeps its number, which is what tells it apart */
const greetingName = (name = '') => (/^\S+\s+\d+$/.test(name.trim()) ? name.trim() : name.trim().split(/\s+/)[0]);
const percentOf = (p) => (p.stepCount ? Math.round((p.stepsDone / p.stepCount) * 100) : 0);

function Bar({ project, label }) {
  const pct = percentOf(project);
  return (
    <span className="mw-bar" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
      <i style={{ width: `${pct}%` }} />
    </span>
  );
}

/*
  The project to carry on with: the one this engineer last worked on (finished a step, added evidence or a comment),
  else the one assigned most recently. Both come with the project list the page already loads.
*/
export const projectToContinue = (active) =>
  [...active].sort((a, b) => (b.lastWorkedAt ?? 0) - (a.lastWorkedAt ?? 0) || b.assignedAt - a.assignedAt)[0];

/* "Server, Reconfiguration": the modules of the project's checklists and the work type, when they are known */
const workLabel = (p) =>
  [p.moduleTypes.map(moduleLabel).join(' + '), p.workType ? workTypeLabel(p.workType) : ''].filter(Boolean).join(', ');

function nextStepText(p) {
  const step = p.nextStep;
  if (!step) return p.stepCount ? 'Every step is complete.' : 'No checklist steps yet.';
  if (!step.evidenceRequired) return 'No evidence needed.';
  return step.evidenceHint ? `Evidence: ${step.evidenceHint}` : 'Evidence is required.';
}

function Continue({ project }) {
  const label = [project.customerName, workLabel(project)].filter(Boolean).join(' · ');
  return (
    <section className="card mw-continue" aria-label="Continue where you left off">
      <div className="mw-continue-main">
        <p className="mw-eyebrow">Continue where you left off</p>
        <h2 className="mw-number num">{project.number}</h2>
        <p className="mw-sub">{label}</p>
        <Bar project={project} label={`Progress of ${project.number}`} />
        <p className="mw-progress">
          <span>{progressText(project)}</span>
          <span className="num">{percentOf(project)}%</span>
        </p>
      </div>
      <div className="mw-continue-next">
        <p className="mw-sub">Next step</p>
        {project.nextStep && (
          <h3 className="mw-next">
            <span className="num">{project.nextStep.number}</span> · {project.nextStep.title}
          </h3>
        )}
        <p className="mw-sub">{nextStepText(project)}</p>
        <Link to={`/projects/${project.id}`} className="btn">
          {project.nextStep ? 'Continue' : 'Open project'}
          <ArrowRightIcon size={16} weight="bold" aria-hidden="true" />
        </Link>
      </div>
    </section>
  );
}

/* One project as a row. The whole row is one link (it works with Tab and Enter and has nothing clickable inside). */
function ActiveRow({ p }) {
  return (
    <li>
      <Link to={`/projects/${p.id}`} className="mw-row">
        <span className="mw-row-main">
          <b className="num">{p.number}</b>
          <span>{p.customerName}</span>
        </span>
        <span className="mw-row-progress">
          <span>{progressText(p)}</span>
          <Bar project={p} label={`Progress of ${p.number}`} />
        </span>
        <small className="mw-row-when">{`Assigned ${formatTimestamp(p.assignedAt)}`}</small>
        <CaretRightIcon className="mw-go" size={16} aria-hidden="true" />
      </Link>
    </li>
  );
}

function ActiveProjects({ rows, past }) {
  const empty = past
    ? 'Nothing is assigned to you right now. A new project appears here once your Admin assigns it.'
    : 'Nothing is assigned to you yet. Projects appear here once your Admin assigns one.';
  return (
    <Card title="Active projects">
      {rows.length ? (
        <ul className="mw-rows" aria-label="Active projects">
          {rows.map((p) => (
            <ActiveRow key={p.id} p={p} />
          ))}
        </ul>
      ) : (
        <EmptyState>{empty}</EmptyState>
      )}
    </Card>
  );
}

function Alerts({ unread }) {
  const api = useApi();
  return (
    <Card
      title="Alerts"
      actions={
        unread.length > 0 && (
          <button type="button" className="mw-link" onClick={() => api.markAllNotificationsRead()}>
            Mark all as read
          </button>
        )
      }
    >
      {unread.length === 0 ? (
        <EmptyState>No new alerts.</EmptyState>
      ) : (
        <ul className="mw-alerts" aria-label="New alerts">
          {unread.map((n) => {
            // the server sends a title and a message that starts with it; the line under the title is the rest
            const rest = n.title && n.message.startsWith(`${n.title}: `) ? n.message.slice(n.title.length + 2) : n.title ? n.message : '';
            const body = (
              <>
                <b>{n.title || n.message}</b>
                {rest && <span>{rest}</span>}
                <small>{ago(n.createdAt)}</small>
              </>
            );
            return (
              <li key={n.id}>
                <i className="mw-dot" aria-hidden="true" />
                {/* every project an engineer was ever on stays open to them, view only once it is past */}
                {n.projectId ? (
                  <Link to={`/projects/${n.projectId}`} className="mw-alert" onClick={() => api.markNotificationRead(n.id)}>
                    {body}
                  </Link>
                ) : (
                  <span className="mw-alert">{body}</span>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

function PastProjects({ rows }) {
  return (
    <Card title="Past projects">
      <p className="mw-note">You can open these to view, not change.</p>
      <ul className="mw-rows" aria-label="Past projects">
        {rows.map((p) => {
          const chip = pastChip(p);
          return (
            <li key={p.id}>
              <Link to={`/projects/${p.id}`} className="mw-row mw-past">
                <span className="mw-row-main">
                  <b className="num">{p.number}</b>
                  <span>{p.customerName}</span>
                  <StatusBadge tone={chip.tone}>{chip.label}</StatusBadge>
                </span>
                <span className="mw-past-meta">
                  <span>{p.stepCount ? `${p.stepsDone} of ${p.stepCount} steps` : 'No checklist steps'}</span>
                  <small>View only</small>
                </span>
                <CaretRightIcon className="mw-go" size={16} aria-hidden="true" />
              </Link>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

function Overview({ rows, alerts, now }) {
  const { session } = useSession();
  const first = greetingName(session?.name);
  const unread = alerts.items.filter((n) => !n.read);
  const latest = [...unread].sort((a, b) => b.createdAt - a.createdAt)[0];
  const active = rows.filter((p) => !p.past);
  const past = rows.filter((p) => p.past);
  const total = active.reduce((sum, p) => sum + p.stepCount, 0);
  const done = active.reduce((sum, p) => sum + p.stepsDone, 0);
  const next = projectToContinue(active);

  const kpis = [
    { label: 'Active projects', value: active.length, caption: 'Assigned to you' },
    {
      label: 'Steps left',
      value: total - done,
      caption: `${done} of ${total} done on your ${active.length === 1 ? 'project' : 'projects'}`,
    },
    { label: 'New alerts', value: unread.length, caption: latest ? latest.title || latest.message : 'No new alerts', accent: true },
  ];

  return (
    <>
      <PageHead
        title={first ? `${greetingFor(now.getHours())}, ${first}` : greetingFor(now.getHours())}
        sub={now.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}
      />

      <dl className="dash-kpis mw-kpis">
        {kpis.map((k) => (
          <div key={k.label}>
            <dt>{k.label}</dt>
            <dd className={`num${k.accent && k.value ? ' accent' : ''}`}>{k.value}</dd>
            <dd className="mw-cap">{k.caption}</dd>
          </div>
        ))}
      </dl>

      <div className="mw-grid">
        <div className="mw-main">
          {next && <Continue project={next} />}
          <ActiveProjects rows={active} past={past.length > 0} />
        </div>
        <div className="mw-side">
          <Alerts unread={unread} />
          {past.length > 0 && <PastProjects rows={past} />}
        </div>
      </div>
    </>
  );
}

/*
  An engineer's start page. The server returns only their own projects, with nothing but the project, customer, its
  status, checklist progress, when it was assigned, and what the page needs to carry on (when they last worked on it
  and the next step). Active projects are the ones assigned to them now that are in progress, where they work; past
  projects are view only. Unread alerts are shown on the page, so a new assignment is seen at the next sign-in.
*/
export default function MyWorkPage() {
  const { data, error, loading, reload } = useApiQuery((a) => Promise.all([a.listMyProjects(), a.listNotifications()]));
  // the time the page was opened: the greeting and the date are read from it
  const [openedAt] = useState(() => new Date());

  if (loading) return <LoadingState label="Loading your work" />;
  if (error) return <ErrorState title="Your work could not be loaded" message={error.message} onRetry={reload} />;
  return <Overview rows={data[0]} alerts={data[1]} now={openedAt} />;
}
