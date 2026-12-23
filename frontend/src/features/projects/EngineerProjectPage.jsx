import { Link, Navigate, Route, Routes, useParams } from 'react-router-dom';
import { useActor } from '@/app/actor';
import { homeFor } from '@/app/navigation';
import { ErrorState, Icon, LoadingState, Notice, PageHead, TabNav } from '@/components';
import { useApiQuery } from '@/data/api';
import ChecklistTab from './ChecklistTab';
import { PathBadges } from './checklist/PathBanner';
import WorkLinesTab from './WorkLinesTab';

const ENDED = { closed: 'completed', cancelled: 'cancelled', on_hold: 'on hold' };

/* The line on top of a past project: why it is view only. A project that has ended says so, whoever is on it. */
function viewOnlyLine(row) {
  const ended = ENDED[row?.status];
  return ended ? `This project is ${ended}. You can view it only.` : 'This project is no longer assigned to you. You can view it only.';
}

/*
  A project as an engineer sees it: the header (project number and customer name) and two tabs, Order lines and
  Checklist, opening on Checklist. The data comes from one server call that carries only these two things, so nothing
  else about the project is on the screen or in the response. A past project (see My work) opens the same way, view only.
*/
export default function EngineerProjectPage() {
  const { id } = useParams();
  const { actor } = useActor();
  // whether the project is active or past for this engineer is told only by the list of their projects
  const { data, error, loading, reload } = useApiQuery((api) => Promise.all([api.getWork(id), api.listMyProjects()]), [id]);

  if (loading) return <LoadingState label="Opening the project" />;
  if (!data) {
    return <ErrorState title="This project could not be opened" message={error?.message} onRetry={reload} />;
  }

  const [{ project, lines, paths }, mine] = data;
  const row = mine.find((p) => p.id === project.id);
  // a past project (handed over, removed, or not in progress) is view only; so is one missing from the list
  const viewOnly = !row || row.past;
  const base = `/projects/${project.id}`;
  const tabs = [
    { to: `${base}/lines`, label: 'Order lines', count: lines.length },
    { to: `${base}/checklist`, label: 'Checklist' },
  ];

  return (
    <>
      <Link to={homeFor(actor)} className="back">
        <Icon name="ArrowLeft" size={14} />
        My work
      </Link>
      <PageHead title={project.customerName || 'Project'} sub={project.number}>
        {paths.some((p) => p.badges.length > 0) && (
          <div className="head-badges">
            <PathBadges paths={paths} />
          </div>
        )}
      </PageHead>
      {viewOnly && <Notice tone="warning">{viewOnlyLine(row)}</Notice>}
      {error && <Notice tone="warning">The latest changes could not be loaded. {error.message}</Notice>}
      <TabNav items={tabs} label="Project sections" />
      <Routes>
        <Route path="lines" element={<WorkLinesTab lines={lines} />} />
        <Route path="checklist/:checklistId?" element={<ChecklistTab projectId={project.id} lines={lines} viewOnly={viewOnly} />} />
        <Route path="*" element={<Navigate to={`${base}/checklist`} replace />} />
      </Routes>
    </>
  );
}
