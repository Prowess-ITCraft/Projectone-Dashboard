import { Link } from 'react-router-dom';
import { CaretRightIcon } from '@phosphor-icons/react';
import { ErrorState, LoadingState, Notice, PageHead, StatusBadge } from '@/components';
import { useApi, useApiQuery } from '@/data/api';
import { formatTimestamp, pastChip } from '@/features/projects/labels';

const progressText = (p) => (p.stepCount ? `${p.stepsDone} of ${p.stepCount} steps complete` : 'No checklist steps yet');

/*
  One project as a full-width row. The whole row is one link to the project (so it works with Tab and Enter, has no
  buttons or links inside it, and shows hover and focus states). A past project carries a chip saying why it is past.
*/
function WorkRow({ p }) {
  const chip = p.past ? pastChip(p) : null;
  let when = `Assigned ${formatTimestamp(p.assignedAt)}`;
  if (p.past) when = p.handedOver && p.handedOverAt ? `Handed over ${formatTimestamp(p.handedOverAt)}, view only` : 'View only';
  return (
    <li>
      <Link to={`/projects/${p.id}`} className="work-row">
        <span className="work-row-main">
          <span className="strong">{p.number}</span>
          {chip && <StatusBadge tone={chip.tone}>{chip.label}</StatusBadge>}
          <span className="work-row-customer">{p.customerName}</span>
        </span>
        <span className="work-row-meta">
          <span>{progressText(p)}</span>
          <small>{when}</small>
        </span>
        <CaretRightIcon className="work-row-go" size={16} aria-hidden="true" />
      </Link>
    </li>
  );
}

/*
  An engineer's start page, in two sections. Active projects: the ones assigned to them now that are in progress, where
  they work. Past projects: the ones they were on before (handed over, removed, or the project has ended or is on
  hold), view only, each with a chip: Completed, Cancelled, Handed over and so on. Both newest assignment first. The
  server returns only their own projects, with nothing but the project, customer, its status, checklist progress and
  when it was assigned. Unread alerts are shown on top, so a new assignment is seen at the next sign-in.
*/
export default function MyWorkPage() {
  const api = useApi();
  const { data, error, loading, reload } = useApiQuery((a) => Promise.all([a.listMyProjects(), a.listNotifications()]));

  if (loading) return <LoadingState label="Loading your work" />;
  if (error) return <ErrorState title="Your work could not be loaded" message={error.message} onRetry={reload} />;

  const [rows, alerts] = data;
  const unread = alerts.items.filter((n) => !n.read);
  const active = rows.filter((p) => !p.past);
  const past = rows.filter((p) => p.past);
  const empty = past.length
    ? 'No project is assigned to you right now. A new one appears here once your Admin assigns it.'
    : 'No projects are assigned to you yet. They appear here once your Admin assigns one.';

  return (
    <>
      <PageHead title="My work" sub="The projects assigned to you, and the ones you worked on before." />
      {unread.length > 0 && (
        <Notice
          tone="info"
          title={unread.length === 1 ? 'You have 1 new alert' : `You have ${unread.length} new alerts`}
          actions={
            <button type="button" className="btn ghost sm" onClick={() => api.markAllNotificationsRead()}>
              Mark all as read
            </button>
          }
        >
          <ul className="plain-list">
            {unread.map((n) => (
              <li key={n.id}>
                {/* every project an engineer was ever on stays open to them, view only once it is past */}
                {n.projectId ? (
                  <Link to={`/projects/${n.projectId}`} onClick={() => api.markNotificationRead(n.id)}>
                    {n.message}
                  </Link>
                ) : (
                  n.message
                )}
              </li>
            ))}
          </ul>
        </Notice>
      )}

      <h2 className="sec">Active projects</h2>
      {active.length ? (
        <ul className="work-rows" aria-label="Active projects">
          {active.map((p) => (
            <WorkRow key={p.id} p={p} />
          ))}
        </ul>
      ) : (
        <p className="note work-empty">{empty}</p>
      )}

      {past.length > 0 && (
        <>
          <h2 className="sec">Past projects</h2>
          <p className="note">Projects you worked on before. You can open them to view, but not change them.</p>
          <ul className="work-rows" aria-label="Past projects">
            {past.map((p) => (
              <WorkRow key={p.id} p={p} />
            ))}
          </ul>
        </>
      )}
    </>
  );
}
