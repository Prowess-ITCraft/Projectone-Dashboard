export const WORK_TYPE_NEW = 'new';
export const WORK_TYPE_EXISTING = 'existing';

/*
  The work type the Generate checklist area starts on. A server module of a Restructuring project starts on Existing
  setup (the server reconfiguration checklist); every other module, and a server in any other project, starts on New
  installation. The Admin can always choose the other one.
*/
export function firstWorkType(module, entryPath) {
  return module?.moduleType === 'server' && entryPath === 'restructuring' ? WORK_TYPE_EXISTING : WORK_TYPE_NEW;
}
