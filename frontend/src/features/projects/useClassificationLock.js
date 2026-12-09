import { useApiQuery } from '@/data/api';
import { moduleLabel } from '@/domain/modules';
import { lockedByStatus } from '@/domain/projects';

export const LOCK_MESSAGE =
  'The classification is locked because a checklist was published for this project. To change the order lines, discard the checklist first (Admin), or contact the lead.';

/*
  Whether reopening the classification (or running the rules again) would damage checklists already made for the
  project's modules. A published checklist locks it; draft checklists, which engineers cannot see, are only discarded
  with a warning first. The server enforces the same rules, so this only keeps the buttons honest. A project that is not
  in progress keeps its own message, and an api without checklists (the local one) means there are none.
*/
export function useClassificationLock(project, enabled = true) {
  const { data } = useApiQuery(async (api) => (enabled && api.listChecklists ? api.listChecklists(project.id) : []), [project.id, enabled]);
  const checklists = data ?? [];
  const inProgress = !lockedByStatus(project);
  return {
    locked: inProgress && checklists.some((c) => c.status === 'published'),
    drafts: inProgress
      ? checklists.filter((c) => c.status === 'draft').map((c) => (c.moduleRef ? moduleLabel(c.moduleType) : 'Whole project'))
      : [],
  };
}
