import { Link, Navigate, Route, Routes, useParams } from 'react-router-dom';
import { useActor } from '@/app/actor';
import { homeFor } from '@/app/navigation';
import { ErrorState, Icon, LoadingState, PageHead, StatusBadge, TabNav } from '@/components';
import { useApiQuery } from '@/data/api';
import { PROJECT_STATUS, statusOf, workTypeLabel } from '@/domain/projects';
import { can } from '@/domain/permissions';
import { PrismSuiteBadge } from '@/features/customers/PrismSuiteBadge';
import { ProjectEngineers } from './AssignEngineers';
import { PathBadges } from './checklist/PathBanner';
import { useAutoRefresh } from './checklist/useAutoRefresh';
import AdminChecklists from './AdminChecklists';
import { useEngineers } from './useEngineers';
import { useWorkTypes } from './useWorkTypes';
import { formatDate } from './labels';
import OverviewTab from './OverviewTab';
import { ReassignEngineer } from './ReassignEngineer';
import DocumentsTab from './DocumentsTab';
import LinesTab from './LinesTab';
import EngineerProjectPage from './EngineerProjectPage';

/* An engineer gets their own, much smaller page, and never loads the Admin project data */
export default function ProjectPage() {
  const { actor } = useActor();
  return can(actor, 'view_all_projects') ? <AdminProjectPage /> : <EngineerProjectPage />;
}

/* Format required, Format recommended or Blocked, when a published checklist of the project says so */
function PathStatus({ projectId }) {
  const { data, reload } = useApiQuery(async (api) => (api.listChecklists ? api.listChecklists(projectId) : []), [projectId]);
  useAutoRefresh(reload);
  return <PathBadges paths={(data ?? []).filter((c) => c.status === 'published').map((c) => c.path)} />;
}

function AdminProjectPage() {
  const { id } = useParams();
  const { actor } = useActor();
  const { data, error, loading, reload } = useApiQuery((api) => api.getProject(id), [id]);
  const team = useEngineers();
  const workTypes = useWorkTypes();
  const allProjects = can(actor, 'view_all_projects');

  if (loading) return <LoadingState label="Opening the project" />;
  if (error) {
    return <ErrorState title="This project could not be opened" message={error.message} onRetry={reload} />;
  }

  const { project, customer, documents, lines, audited } = data;
  const status = PROJECT_STATUS[statusOf(project)];
  const base = `/projects/${project.id}`;
  const tabs = [
    { to: base, label: 'Overview', end: true },
    { to: `${base}/documents`, label: 'Documents', count: documents.length },
    { to: `${base}/lines`, label: 'Order lines', count: lines.length },
    { to: `${base}/checklist`, label: 'Checklist' },
  ];

  return (
    <>
      <Link to={allProjects ? '/projects' : homeFor(actor)} className="back">
        <Icon name="ArrowLeft" size={14} />
        {allProjects ? 'All projects' : 'My work'}
      </Link>
      <PageHead
        title={customer?.name ?? 'Project'}
        sub={[
          project.number,
          `Work type: ${workTypeLabel(workTypes[project.id])}`,
          // recorded on projects made before; a PrismSuite report shows its own badge
          ...(project.entryPath === 'post_audit' ? ['Post-audit'] : []),
          `created ${formatDate(new Date(project.createdAt).toISOString())}`,
        ].join(', ')}
      >
        <div className="head-badges">
          <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
          <PathStatus projectId={project.id} />
          {audited && <PrismSuiteBadge />}
        </div>
      </PageHead>
      <div className="project-team">
        <span className="project-team-label">Engineers</span>
        <ProjectEngineers
          project={project}
          customerName={customer?.name}
          assigned={team.byProject.get(project.id) ?? []}
          engineers={team.engineers}
        />
        <ReassignEngineer project={project} assigned={team.byProject.get(project.id) ?? []} engineers={team.engineers} />
      </div>
      <TabNav items={tabs} label="Project sections" />

      <Routes>
        <Route index element={<OverviewTab snapshot={data} />} />
        <Route path="documents" element={<DocumentsTab snapshot={data} />} />
        <Route path="lines" element={<LinesTab snapshot={data} />} />
        <Route path="checklist" element={<AdminChecklists snapshot={data} />} />
        <Route path="*" element={<Navigate to={base} replace />} />
      </Routes>
    </>
  );
}
