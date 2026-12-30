import { createLocalApi } from '@/data/local/localApi';
import { ApiError, createClient } from './client';
import { createRemoteStorage } from './remoteStorage';
import { createSharedReads } from './sharedReads';

/* The API's snake_case records as the camelCase the screens use */
const toSession = (me) =>
  me && {
    id: me.id,
    email: me.email,
    name: me.full_name,
    role: me.role,
    actions: me.actions,
    mustChangePassword: me.must_change_password,
  };
const toUser = (u) => ({
  id: u.id,
  email: u.email,
  name: u.full_name,
  role: u.role,
  active: u.is_active,
  mustChangePassword: u.must_change_password,
  temporaryPasswordExpiresAt: u.temporary_password_expires_at ? Date.parse(u.temporary_password_expires_at) : null,
  createdAt: Date.parse(u.created_at),
  lastLoginAt: u.last_login_at ? Date.parse(u.last_login_at) : null,
});
const toAssignment = (a) => ({
  projectId: a.project_id,
  engineerId: a.engineer_id,
  name: a.full_name,
  email: a.email,
  assignedAt: Date.parse(a.assigned_at),
});
const toNotification = (n) => ({
  id: n.id,
  type: n.type,
  title: n.title,
  message: n.message,
  projectId: n.project_id,
  read: n.is_read,
  createdAt: Date.parse(n.created_at),
});
const toEvidence = (e) => ({
  id: e.id,
  name: e.name,
  mediaType: e.media_type,
  size: e.size,
  uploadedByName: e.uploaded_by_name,
  uploadedAt: Date.parse(e.uploaded_at),
  canRemove: e.can_remove,
  slot: e.slot ?? null,
  attempt: e.attempt ?? 1,
});
/* One decision of an Admin on a step, with the work it was about */
const toReview = (r) => ({
  id: r.id,
  attempt: r.attempt,
  decision: r.decision,
  reason: r.reason,
  decidedByName: r.decided_by_name,
  decidedAt: Date.parse(r.decided_at),
  submittedByName: r.submitted_by_name ?? null,
  submittedAt: r.submitted_at ? Date.parse(r.submitted_at) : null,
  skipReason: r.skip_reason ?? null,
  serverName: r.server_name ?? null,
  answers: r.answers ?? {},
});
const toComment = (c) => ({ id: c.id, body: c.body, authorName: c.author_name, createdAt: Date.parse(c.created_at) });
const toStep = (s) => ({
  id: s.id,
  phase: s.phase,
  position: s.position,
  title: s.title,
  state: s.state,
  done: s.done,
  locked: s.locked,
  lockedReason: s.locked_reason,
  startDate: s.start_date,
  endDate: s.end_date,
  progress: s.progress,
  instructions: s.instructions ?? '',
  checklistId: s.checklist_id,
  evidenceRequired: s.evidence_required,
  addedById: s.added_by_id ?? null,
  evidenceHint: s.evidence_hint ?? '',
  sopVersionId: s.sop_version_id ?? null,
  sopStepId: s.sop_step_id ?? null,
  lookup: s.lookup ?? null,
  settings: s.settings
    ? {
        optional: s.settings.optional,
        canSkip: s.settings.can_skip,
        asksServerName: s.settings.asks_server_name,
        serverNameSuggestion: s.settings.server_name_suggestion,
        evidenceSlots: s.settings.evidence_slots,
        subPoints: s.settings.sub_points,
        fields: (s.settings.fields ?? []).map((f) => ({
          key: f.key,
          type: f.type,
          label: f.label,
          required: f.required,
          requiredIf: f.required_if ?? null,
        })),
      }
    : null,
  serverName: s.server_name ?? null,
  skippedByName: s.skipped_by_name ?? null,
  skippedAt: s.skipped_at ? Date.parse(s.skipped_at) : null,
  skipReason: s.skip_reason ?? null,
  answers: s.answers ?? {},
  applies: s.applies !== false,
  blockedReason: s.blocked_reason ?? null,
  stepKey: s.step_key ?? null,
  pathGroup: s.path_group ?? null,
  addedByName: s.added_by_name ?? null,
  addedAt: s.added_at ? Date.parse(s.added_at) : null,
  addReason: s.add_reason ?? null,
  completedByName: s.completed_by_name ?? null,
  completedAt: s.completed_at ? Date.parse(s.completed_at) : null,
  evidence: s.evidence.map(toEvidence),
  comments: s.comments.map(toComment),
  // the review: `evidence` holds the files of this attempt, `earlierEvidence` those of the ones that were sent back
  reviewStatus: s.review_status ?? null,
  attempt: s.attempt ?? 1,
  reviews: (s.reviews ?? []).map(toReview),
  earlierEvidence: (s.earlier_evidence ?? []).map(toEvidence),
});
const toLimits = (l) => ({ maxBytes: l.max_bytes, maxFiles: l.max_files, accepted: l.accepted, acceptedText: l.accepted_text });
/* What the answers say to do on a server reconfiguration checklist: where to start, why, and the badges */
const toPath = (p) =>
  p && {
    checklistId: p.checklist_id,
    recommendedStart: p.recommended_start,
    recommendedStartLabel: p.recommended_start_label,
    severity: p.severity,
    reason: p.reason,
    badges: p.badges,
    blockedCount: p.blocked_count,
  };
const toChecklist = (c) => ({ limits: toLimits(c.limits), steps: c.steps.map(toStep), paths: (c.paths ?? []).map(toPath) });

const toSummary = (c) => ({
  id: c.id,
  moduleRef: c.module_ref,
  moduleType: c.module_type,
  workType: c.work_type,
  status: c.status,
  options: c.options ?? {},
  optionLabels: c.option_labels ?? {},
  stepCount: c.step_count,
  stepsDone: c.steps_done,
  stepsWaiting: c.steps_waiting ?? 0,
  stepsApproved: c.steps_approved ?? 0,
  stepsSentBack: c.steps_sent_back ?? 0,
  approved: Boolean(c.approved),
  path: toPath(c.path ?? null),
  modulePosition: c.module_position,
  lineTitle: c.line_title ?? null,
  publishedAt: c.published_at ? Date.parse(c.published_at) : null,
});

const toLookupTable = (t) => ({
  customerName: t.customer_name,
  location: t.location,
  counts: t.counts,
  warnings: t.warnings,
  views: t.views,
});
const toLookup = (l) =>
  l && {
    ...toLookupTable(l),
    version: l.version,
    fileName: l.file_name,
    uploadedByName: l.uploaded_by_name,
    uploadedAt: Date.parse(l.uploaded_at),
  };

/* The firewall policy sheet: the same shape, with the facts kept apart in `details` and a plain `empty` text per view */
const toFirewallPolicyTable = (t) => ({ ...toLookupTable(t), details: t.details });
const toFirewallPolicy = (l) => l && { ...toLookup(l), details: l.details };

async function fileToBase64(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

/*
  ProjectOneApi on the Project One API. The intake rules still run in the shared data layer (localApi), now saving to
  the server through the remote storage; accounts, assignments, alerts and checklist steps are server calls. Screens
  see one object with the same methods as before plus these.
*/
export function createHttpApi({ fixtures, baseUrl = '/api', fetchImpl } = {}) {
  const authListeners = new Set();
  const shared = createSharedReads();
  const client = createClient({
    baseUrl,
    fetchImpl,
    onAuthProblem: (error) => {
      shared.clear();
      authListeners.forEach((l) => l(error));
    },
  });
  const storage = createRemoteStorage(client);
  const api = createLocalApi({ storage, fixtures });
  // subscribed before any screen, so after a change the screens' next reads are new requests
  api.subscribe(shared.clear);

  // a server-side change: tell every open screen to read again
  const changed = async (promise) => {
    const result = await promise;
    storage.forget();
    api.changed();
    return result;
  };

  const checklistsPath = (projectId) => `/projects/${projectId}/checklists`;
  // the account changes: nothing read for the one before may answer the next
  const asAccount = async (request) => {
    shared.clear();
    const me = toSession(await request());
    shared.clear();
    return me;
  };
  const stepPath = (projectId, stepId) => `/projects/${projectId}/checklist/steps/${stepId}`;
  const lookupPath = (projectId) => `/projects/${projectId}/lookups/domain`;
  const firewallPolicyPath = (projectId) => `/projects/${projectId}/lookups/firewall_policy`;
  const lookupBody = async (file) => ({ name: file.name, content: await fileToBase64(file) });

  return Object.assign(api, {
    /* Reads everything again, after the server refused a change because the screen was out of date */
    refresh() {
      storage.forget();
      api.changed();
    },

    /* The Admin's checklist controls (one checklist per module) */
    // a person's own read never joins a background one, which would not count as activity
    listChecklists: (projectId, { background = false } = {}) =>
      shared.read(`checklists:${projectId}:${background}`, async () =>
        (await client.get(checklistsPath(projectId), { background })).map(toSummary),
      ),
    /*
      What to ask before generating: the work type this module's PI lines suggest, whether there are steps for the chosen
      (else the suggested) work type, and the choices its SOP depends on. Leave `workType` out for the suggested one.
    */
    getDraftOptions: async (projectId, { moduleRef, moduleType, workType }) => {
      const query = new URLSearchParams({ module_ref: moduleRef, module_type: moduleType });
      if (workType) query.set('work_type', workType);
      const r = await client.get(`${checklistsPath(projectId)}/draft-options?${query}`);
      const { work_type: suggested, source, more } = r.suggestion;
      return {
        workType: r.work_type,
        available: r.available,
        unavailable: r.unavailable ?? null,
        suggestion: { workType: suggested, source, more },
        options: r.options,
      };
    },
    /* One work type per project: { projectId: 'new' | 'existing' | 'mixed' | null }. Admin only. */
    listWorkTypes: async () => Object.fromEntries((await client.get('/work-types')).map((r) => [r.project_id, r.work_type])),
    generateChecklist: (projectId, { moduleRef, moduleType, workType, options }) =>
      changed(client.post(checklistsPath(projectId), { module_ref: moduleRef, module_type: moduleType, work_type: workType, options })),
    publishChecklist: (projectId, checklistId) => changed(client.post(`${checklistsPath(projectId)}/${checklistId}/publish`)),
    discardChecklist: (projectId, checklistId) => changed(client.delete(`${checklistsPath(projectId)}/${checklistId}`)),
    // the add route takes no instructions, so they are saved with a second call
    addChecklistStep: async (projectId, checklistId, { phase, title, instructions }) => {
      const made = await changed(client.post(`${checklistsPath(projectId)}/${checklistId}/steps`, { phase, title }));
      if (!instructions) return;
      try {
        await changed(client.patch(stepPath(projectId, made.id), { instructions }));
      } catch {
        // the step exists now, so the form must close: trying again from it would add the step twice
        throw new ApiError('The step was added, but its instructions were not saved. Edit the step to add them.', {
          status: 409,
          code: 'instructions_not_saved',
        });
      }
    },
    updateStep: (projectId, stepId, changes) => changed(client.patch(stepPath(projectId, stepId), changes)),
    deleteStep: (projectId, stepId) => changed(client.delete(stepPath(projectId, stepId))),
    reorderSteps: (projectId, checklistId, stepIds) =>
      changed(client.put(`${checklistsPath(projectId)}/${checklistId}/order`, { step_ids: stepIds })),
    resetStep: (projectId, stepId) => changed(client.post(`${stepPath(projectId, stepId)}/reset`)),

    /* The review of finished steps, Admin only. `attempt` is the one on screen: newer work is never decided unseen. */
    approveStep: (projectId, stepId, attempt) => changed(client.post(`${stepPath(projectId, stepId)}/approve`, { attempt })),
    rejectStep: (projectId, stepId, attempt, reason) => changed(client.post(`${stepPath(projectId, stepId)}/reject`, { attempt, reason })),
    undoApproval: (projectId, stepId, attempt, reason) =>
      changed(client.post(`${stepPath(projectId, stepId)}/undo-approval`, { attempt, reason })),
    approveAll: (projectId, checklistId, steps) =>
      changed(
        client.post(`${checklistsPath(projectId)}/${checklistId}/approve-all`, {
          steps: steps.map((s) => ({ step_id: s.id, attempt: s.attempt })),
        }),
      ),
    listWaitingReviews: async () =>
      (await client.get('/reviews/waiting')).map((r) => ({
        projectId: r.project_id,
        projectNumber: r.project_number,
        customerName: r.customer_name,
        checklistId: r.checklist_id,
        moduleType: r.module_type,
        lineTitle: r.line_title ?? null,
        stepCount: r.step_count,
        stepsDone: r.steps_done,
        stepsWaiting: r.steps_waiting,
        stepsApproved: r.steps_approved,
        waitingSince: r.waiting_since ? Date.parse(r.waiting_since) : null,
      })),
    reassignProject: (projectId, fromId, toId) => changed(client.post(`/projects/${projectId}/reassign`, { from: fromId, to: toId })),
    getEvidenceViewBlob: async (projectId, evidenceId) =>
      (await client.raw(`/projects/${projectId}/checklist/evidence/${evidenceId}/view`)).blob(),

    /* The customer lookup sheet of a project. A preview stores nothing. */
    getLookup: async (projectId, { background = false } = {}) => toLookup((await client.get(lookupPath(projectId), { background })).lookup),
    previewLookup: async (projectId, file) => toLookupTable(await client.post(`${lookupPath(projectId)}/preview`, await lookupBody(file))),
    saveLookup: async (projectId, file) => changed(client.post(lookupPath(projectId), await lookupBody(file))),
    /* The customer's firewall policy sheet, beside the lookup sheet and with the same rules. */
    getFirewallPolicy: async (projectId, { background = false } = {}) =>
      toFirewallPolicy((await client.get(firewallPolicyPath(projectId), { background })).lookup),
    previewFirewallPolicy: async (projectId, file) =>
      toFirewallPolicyTable(await client.post(`${firewallPolicyPath(projectId)}/preview`, await lookupBody(file))),
    saveFirewallPolicy: async (projectId, file) => changed(client.post(firewallPolicyPath(projectId), await lookupBody(file))),

    /* An engineer's own extra steps; deleting one uses deleteStep above */
    addOwnStep: (projectId, checklistId, { title, instructions, reason, afterStepId }) =>
      changed(
        client.post(`${checklistsPath(projectId)}/${checklistId}/added-steps`, {
          title,
          instructions,
          reason,
          after_step_id: afterStepId,
        }),
      ),
    moveStep: (projectId, stepId, afterStepId) =>
      changed(client.put(`${stepPath(projectId, stepId)}/position`, { after_step_id: afterStepId })),

    onAuthProblem(listener) {
      authListeners.add(listener);
      return () => authListeners.delete(listener);
    },

    async getMe() {
      try {
        return toSession(await client.get('/me'));
      } catch (error) {
        if (error.status === 401) return null;
        throw error;
      }
    },
    signIn: (email, password) => asAccount(() => client.post('/auth/login', { email, password })),
    signOut: async () => {
      storage.forget();
      shared.clear();
      await client.post('/auth/logout');
    },
    changePassword: async (currentPassword, newPassword) =>
      toSession(await client.post('/auth/change-password', { current_password: currentPassword, new_password: newPassword })),

    listUsers: async () => (await client.get('/users')).map(toUser),
    addEngineer: ({ name, email }) =>
      changed(client.post('/users', { full_name: name, email }).then((r) => ({ user: toUser(r.user), password: r.temporary_password }))),
    editEngineer: (userId, { name, email }) =>
      changed(
        client
          .patch(`/users/${userId}`, { full_name: name, email })
          .then((r) => ({ user: toUser(r.user), password: r.temporary_password })),
      ),
    resetPassword: (userId) =>
      changed(client.post(`/users/${userId}/reset-password`).then((r) => ({ user: toUser(r.user), password: r.temporary_password }))),
    setUserActive: (userId, active) => changed(client.post(`/users/${userId}/${active ? 'activate' : 'deactivate'}`).then(toUser)),

    listAssignments: async () => (await client.get('/assignments')).map(toAssignment),
    setProjectEngineers: (projectId, engineerIds) =>
      changed(client.put(`/projects/${projectId}/assignments`, { engineer_ids: engineerIds }).then((rows) => rows.map(toAssignment))),
    removeProjectEngineer: (projectId, engineerId) => changed(client.delete(`/projects/${projectId}/assignments/${engineerId}`)),

    // the bell and My work show the same alerts, and ask within moments of each other; the bell's poll is far apart
    listNotifications: ({ background = false } = {}) =>
      shared.read(
        'alerts',
        async () => {
          const { unread_count: unread, items } = await client.get('/notifications', { background });
          return { unread, items: items.map(toNotification) };
        },
        { keepMs: 5000 },
      ),
    markNotificationRead: (id) => changed(client.post(`/notifications/${id}/read`).then(toNotification)),
    markAllNotificationsRead: () => changed(client.post('/notifications/read-all')),

    /* An engineer's side of the work: their projects, and inside one the order lines and checklist, nothing else */
    listMyProjects: async () =>
      (await client.get('/my/projects')).map((p) => ({
        id: p.id,
        number: p.number,
        customerName: p.customer_name,
        assignedAt: Date.parse(p.assigned_at),
        // the project's real status, and whether the engineer works on it (active) or may only view it (past)
        status: p.status,
        past: p.relation === 'past',
        handedOver: Boolean(p.handed_over),
        handedOverAt: p.handed_over_at ? Date.parse(p.handed_over_at) : null,
        stepCount: p.step_count,
        stepsDone: p.steps_done,
        stepsWaiting: p.steps_waiting ?? 0,
        stepsApproved: p.steps_approved ?? 0,
        sentBack: (p.sent_back ?? []).map((s) => ({
          stepId: s.step_id,
          checklistId: s.checklist_id,
          number: s.number,
          title: s.title,
          moduleType: s.module_type ?? null,
          reason: s.reason,
          sentBackByName: s.sent_back_by_name,
          sentBackAt: Date.parse(s.sent_back_at),
        })),
        // for the start page: when this engineer last worked on it, its work type and modules, and what to do next
        lastWorkedAt: p.last_worked_at ? Date.parse(p.last_worked_at) : null,
        workType: p.work_type ?? null,
        moduleTypes: p.module_types ?? [],
        nextStep: p.next_step
          ? {
              number: p.next_step.number,
              title: p.next_step.title,
              moduleType: p.next_step.module_type ?? null,
              evidenceRequired: p.next_step.evidence_required !== false,
              evidenceHint: p.next_step.evidence_hint ?? '',
            }
          : null,
      })),
    getWork: async (projectId) => {
      const answer = client.get(`/projects/${projectId}/work`);
      // it holds the whole checklist, which the checklist tab asks for next: that read is answered from here
      shared.handOver(`checklist:${projectId}`, answer);
      const w = await answer;
      return {
        project: { id: w.project.id, number: w.project.number, customerName: w.project.customer_name },
        lines: w.lines,
        ...toChecklist(w),
      };
    },

    getChecklist: async (projectId, { background = false } = {}) =>
      toChecklist(await (shared.take(`checklist:${projectId}`) ?? client.get(`/projects/${projectId}/checklist`, { background }))),
    completeStep: (projectId, stepId) => changed(client.post(`/projects/${projectId}/checklist/steps/${stepId}/complete`)),
    untickStep: (projectId, stepId) => changed(client.post(`/projects/${projectId}/checklist/steps/${stepId}/untick`)),
    addEvidence: async (projectId, stepId, file, slot) =>
      changed(
        client.post(`/projects/${projectId}/checklist/steps/${stepId}/evidence`, {
          name: file.name,
          content: await fileToBase64(file),
          slot,
        }),
      ),
    saveAnswers: (projectId, stepId, answers) => changed(client.put(`${stepPath(projectId, stepId)}/answers`, { answers })),
    saveServerName: (projectId, stepId, name) => changed(client.put(`${stepPath(projectId, stepId)}/server-name`, { name })),
    skipStep: (projectId, stepId, reason) => changed(client.post(`${stepPath(projectId, stepId)}/skip`, { reason })),
    removeEvidence: (projectId, stepId, evidenceId) =>
      changed(client.delete(`/projects/${projectId}/checklist/steps/${stepId}/evidence/${evidenceId}`)),
    addStepComment: (projectId, stepId, body) =>
      changed(client.post(`/projects/${projectId}/checklist/steps/${stepId}/comments`, { body })),
    getEvidenceBlob: async (projectId, evidenceId) =>
      (await client.raw(`/projects/${projectId}/checklist/evidence/${evidenceId}/content`)).blob(),
  });
}
