/*
  The account, assignment, alert and checklist calls of the Project One API, in memory, added to a local api for
  component tests. The real rules (who may see what, who is notified) are enforced and tested on the server; this
  fake only answers the way the server does so the screens can be exercised.
*/
let seq = 0;
const id = (prefix) => `${prefix}-${++seq}`;

export function withServer(
  api,
  {
    users = [],
    me = null,
    notifications = [],
    steps = {},
    lines = {},
    passwords = {},
    sops = {},
    draftOptions = {},
    suggestions = {}, // moduleType -> { source, more }: its PI lines suggest an existing setup
    existingFor = null, // module types with existing setup steps; null means all of them when sops.existing is given
    noBrand = [], // module ids (firewalls) whose brand has no checklist: a new installation has nothing to generate
    workTypes = {}, // projectId -> the work type the server reports
    paths = {},
  } = {},
) {
  const state = {
    users: users.map((u) => ({
      active: true,
      mustChangePassword: false,
      temporaryPasswordExpiresAt: null,
      lastLoginAt: null,
      createdAt: 0,
      ...u,
    })),
    assignments: [],
    notifications: notifications.map((n) => ({ read: false, createdAt: 0, ...n })),
    steps,
    lines,
    workTypes,
    paths, // projectId -> what the answers say to do (the server works it out; the fake is told)
    sops,
    checklists: {},
    waitingReviews: [], // what waits for the Admin, as the server lists it
    passwords: { ...passwords },
    me,
    handedOver: new Set(),
    removed: new Set(), // projects this engineer was taken off without a handover: view only, like a handover
    statuses: {}, // projectId -> a status the server reports, to stand in for a project closed or cancelled
    lookups: {}, // projectId -> the saved versions, oldest first
    firewallPolicies: {}, // the same for the firewall policy sheet
    lookupWarnings: [{ code: 'error_value', message: 'Designation shows an Excel error such as #N/A on row 24.' }],
    calls: [],
  };
  const authListeners = new Set();
  const lookupTable = () => {
    const view = (name) => ({ columns: [`${name} column`, 'Department'], rows: [[`${name} row`, 'Accounts']] });
    return {
      customerName: 'Site Co',
      location: 'Vashi',
      counts: { users: 2, departments: 1, locations: 1 },
      warnings: state.lookupWarnings,
      views: Object.fromEntries(['departments', 'users', 'groups', 'folders', 'rights', 'policies', 'full'].map((v) => [v, view(v)])),
    };
  };
  const policyTable = () => {
    const view = (name) => ({ columns: [`${name} column`, 'Users'], rows: [[`${name} row`, '3']], empty: null });
    return {
      customerName: 'XXXXXX',
      location: 'Vashi',
      counts: { users: 3, departments: 2, locations: 1 },
      warnings: [{ code: 'to_be_confirmed', message: '2 cells hold something other than Yes or No, so they are left to be confirmed.' }],
      views: Object.fromEntries(['summary', 'policy_groups', 'vpn', 'full'].map((v) => [v, view(v)])),
      details: {},
    };
  };
  const changed = (value) => {
    api.changed();
    return value;
  };
  /* A new temporary password: a different one each time, as from the server */
  const issue = (user) => {
    const password = `Temp-pass-${++seq}`;
    Object.assign(user, { mustChangePassword: true, temporaryPasswordExpiresAt: Date.now() + 48 * 3600 * 1000 });
    state.passwords[user.email] = password;
    return changed({ user: { ...user }, password });
  };
  const fail = (message, code = 'invalid_request', status = 400) => {
    const error = new Error(message);
    error.code = code;
    error.status = status;
    throw error;
  };
  const session = (u) =>
    u && { id: u.id, email: u.email, name: u.name, role: u.role, actions: [], mustChangePassword: u.mustChangePassword };
  // a finished step waits for review unless the test says otherwise, as on the server
  const reviewStatusOf = (s) => s.reviewStatus ?? (s.state === 'complete' ? 'waiting' : null);
  const isPassed = (s) => s.state === 'complete' || s.reviewStatus === 'sent_back';
  const decide = (projectId, stepId, attempt, wanted, decision, reason = null) => {
    const step = find(projectId, stepId);
    if (reviewStatusOf(step) !== wanted || (step.attempt ?? 1) !== attempt)
      fail('This step was done again since you opened it. Look at the new work first.', 'review_changed', 409);
    (step.reviews ??= []).push({
      id: id('rv'),
      attempt,
      decision,
      reason,
      decidedByName: 'Asha',
      decidedAt: Date.now(),
      submittedByName: step.completedByName ?? step.skippedByName ?? null,
      submittedAt: step.completedAt ?? step.skippedAt ?? null,
      skipReason: step.skipReason ?? null,
      serverName: step.serverName ?? null,
      answers: step.answers ?? {},
    });
    return step;
  };
  const find = (projectId, stepId) => (state.steps[projectId] ?? []).find((x) => x.id === stepId);
  const LIMITS = {
    maxBytes: 10 * 1024 * 1024,
    maxFiles: 5,
    accepted: ['jpg', 'jpeg', 'png', 'heic', 'heif', 'pdf'],
    acceptedText: 'JPG, PNG, HEIC or PDF',
  };
  const checklistOf = (projectId) => {
    const order = [...(state.steps[projectId] ?? [])].sort(
      (a, b) =>
        ['installation', 'configuration'].indexOf(a.phase) - ['installation', 'configuration'].indexOf(b.phase) || a.position - b.position,
    );
    return {
      limits: LIMITS,
      steps: order.map((s) => {
        // the lock chain runs inside one checklist
        const own = order.filter((x) => x.checklistId === s.checklistId);
        const i = own.indexOf(s);
        const locked = i > 0 && !isPassed(own[i - 1]) && !isPassed(s);
        const blocked = s.blockedReason ?? null;
        return {
          ...s,
          answers: s.answers ?? {},
          applies: s.applies !== false,
          reviewStatus: reviewStatusOf(s),
          attempt: s.attempt ?? 1,
          reviews: s.reviews ?? [],
          earlierEvidence: s.earlierEvidence ?? [],
          blockedReason: blocked,
          done: s.state === 'complete',
          locked: locked || Boolean(blocked),
          lockedReason: blocked ?? (locked ? `Complete step ${i} first` : null),
        };
      }),
      paths: state.paths[projectId] ?? [],
    };
  };
  const record = (...call) => {
    state.calls.push(call);
    if (state.failNext) {
      const { message, code, status } = state.failNext;
      state.failNext = null;
      fail(message, code, status);
    }
  };
  /* Puts a step after another one of its checklist (null: the very start), joining that step's phase */
  const place = (projectId, step, afterStepId) => {
    const order = checklistOf(projectId).steps.filter((s) => s.checklistId === step.checklistId && s.id !== step.id);
    const index = afterStepId ? order.findIndex((s) => s.id === afterStepId) + 1 : 0;
    step.phase = afterStepId ? order[index - 1].phase : 'installation';
    const ids = order.map((s) => s.id);
    ids.splice(index, 0, step.id);
    ids.forEach((stepId, i) => {
      find(projectId, stepId).position = i + 1;
    });
  };
  const nameOf = (userId) => state.users.find((u) => u.id === userId)?.name ?? '';

  Object.assign(api, {
    server: state,
    onAuthProblem(listener) {
      authListeners.add(listener);
      return () => authListeners.delete(listener);
    },
    endSession: (code = 'session_expired') => authListeners.forEach((l) => l({ code })),
    getMe: async () => session(state.me),
    async signIn(email, password) {
      state.calls.push(['signIn', email]);
      const user = state.users.find((u) => u.email === email.toLowerCase());
      if (!user || !user.active || state.passwords[user.email] !== password) {
        fail('That email and password do not match.', 'invalid_credentials', 401);
      }
      state.me = user;
      return session(user);
    },
    signOut: async () => {
      state.me = null;
    },
    async changePassword(current, next) {
      if (state.passwords[state.me.email] !== current) fail('The current password is not right.', 'wrong_password');
      state.passwords[state.me.email] = next;
      Object.assign(state.me, { mustChangePassword: false, temporaryPasswordExpiresAt: null });
      return session(state.me);
    },

    listUsers: async () => state.users.map((u) => ({ ...u })),
    addEngineer: async ({ name, email }) => {
      if (state.users.some((u) => u.email === email.toLowerCase())) fail('An account with this email already exists.', 'email_taken', 409);
      const user = {
        id: id('u'),
        name,
        email: email.toLowerCase(),
        role: 'engineer',
        active: true,
      };
      state.users.push(user);
      return issue(user);
    },
    editEngineer: async (userId, { name, email }) => {
      record('editEngineer', userId, { name, email });
      const user = state.users.find((u) => u.id === userId);
      const address = email.toLowerCase();
      if (state.users.some((u) => u !== user && u.email === address))
        fail('An account with this email already exists.', 'email_taken', 409);
      const moved = address !== user.email;
      Object.assign(user, { name, email: address });
      return moved ? issue(user) : changed({ user: { ...user }, password: null });
    },
    resetPassword: async (userId) => {
      const user = state.users.find((u) => u.id === userId);
      record('resetPassword', userId);
      if (user.role === 'admin') fail('Only with a command on the server.', 'admin_reset_on_server', 409);
      return issue(user);
    },
    setUserActive: async (userId, active) => {
      const user = state.users.find((u) => u.id === userId);
      user.active = active;
      return changed({ ...user });
    },

    listAssignments: async () =>
      state.assignments.filter((a) => !state.me || state.me.role === 'admin' || a.engineerId === state.me.id).map((a) => ({ ...a })),
    async setProjectEngineers(projectId, engineerIds) {
      state.calls.push(['setProjectEngineers', projectId, [...engineerIds]]);
      const before = state.assignments.filter((a) => a.projectId === projectId).map((a) => a.engineerId);
      state.assignments = state.assignments.filter((a) => a.projectId !== projectId || engineerIds.includes(a.engineerId));
      engineerIds
        .filter((e) => !before.includes(e))
        .forEach((engineerId) =>
          state.assignments.push({ projectId, engineerId, name: nameOf(engineerId), email: '', assignedAt: Date.now() }),
        );
      return changed(state.assignments.filter((a) => a.projectId === projectId));
    },
    async removeProjectEngineer(projectId, engineerId) {
      state.calls.push(['removeProjectEngineer', projectId, engineerId]);
      state.assignments = state.assignments.filter((a) => !(a.projectId === projectId && a.engineerId === engineerId));
      return changed(null);
    },
    assign(projectId, engineerId, assignedAt = Date.now()) {
      state.assignments.push({ projectId, engineerId, name: nameOf(engineerId), email: '', assignedAt });
    },

    async listNotifications() {
      const mine = state.notifications.filter((n) => !state.me || !n.userId || n.userId === state.me.id);
      return { unread: mine.filter((n) => !n.read).length, items: [...mine].sort((a, b) => b.createdAt - a.createdAt) };
    },
    async markNotificationRead(notificationId) {
      const n = state.notifications.find((x) => x.id === notificationId);
      n.read = true;
      return changed({ ...n });
    },
    async markAllNotificationsRead() {
      state.notifications.forEach((n) => {
        n.read = true;
      });
      return changed(null);
    },

    /* An engineer's view and the checklist, answering as the server does (its rules are tested on the server) */
    async listMyProjects() {
      const mine = state.assignments.filter((a) => state.me && a.engineerId === state.me.id).sort((a, b) => b.assignedAt - a.assignedAt);
      for (const projectId of [...state.handedOver, ...state.removed]) {
        if (!mine.some((a) => a.projectId === projectId)) mine.push({ projectId, assignedAt: 0 });
      }
      return Promise.all(
        mine.map(async (a) => {
          const { project, customer } = await api.getProject(a.projectId);
          const steps = state.steps[a.projectId] ?? [];
          // the step numbers run through the steps that apply, installation first, as the checklist shows them
          const shown = ['installation', 'configuration'].flatMap((phase) => steps.filter((x) => x.applies !== false && x.phase === phase));
          const upcoming = shown.findIndex((x) => x.state !== 'complete');
          const worked = steps.map((x) => x.workedAt ?? 0).filter(Boolean);
          const gone = state.handedOver.has(project.id) || state.removed.has(project.id);
          const status = state.statuses[project.id] ?? project.status;
          return {
            id: project.id,
            number: project.number,
            customerName: customer?.name ?? '',
            assignedAt: a.assignedAt,
            status,
            past: gone || status !== 'in_progress',
            handedOver: state.handedOver.has(project.id),
            stepCount: steps.filter((x) => x.applies !== false).length,
            stepsDone: steps.filter((x) => x.applies !== false && x.state === 'complete').length,
            stepsWaiting: steps.filter((x) => x.applies !== false && reviewStatusOf(x) === 'waiting').length,
            stepsApproved: steps.filter((x) => x.applies !== false && x.reviewStatus === 'approved').length,
            sentBack: gone
              ? []
              : shown
                  .map((x, i) => ({ x, number: i + 1 }))
                  .filter(({ x }) => x.reviewStatus === 'sent_back')
                  .map(({ x, number }) => ({
                    stepId: x.id,
                    checklistId: x.checklistId,
                    number,
                    title: x.title,
                    moduleType: x.moduleType ?? null,
                    reason: x.reviews.at(-1).reason,
                    sentBackByName: x.reviews.at(-1).decidedByName,
                    sentBackAt: x.reviews.at(-1).decidedAt,
                  })),
            lastWorkedAt: worked.length ? Math.max(...worked) : null,
            workType: steps.find((x) => x.workType)?.workType ?? null,
            moduleTypes: [...new Set(steps.map((x) => x.moduleType).filter(Boolean))],
            nextStep:
              upcoming < 0
                ? null
                : {
                    number: upcoming + 1,
                    title: shown[upcoming].title,
                    moduleType: shown[upcoming].moduleType ?? null,
                    evidenceRequired: shown[upcoming].evidenceRequired !== false,
                    evidenceHint: shown[upcoming].evidenceHint ?? '',
                  },
          };
        }),
      );
    },
    async getWork(projectId) {
      state.calls.push(['getWork', projectId]);
      const { project, customer } = await api.getProject(projectId);
      return {
        project: { id: project.id, number: project.number, customerName: customer?.name ?? '' },
        lines: state.lines[projectId] ?? [],
        ...checklistOf(projectId),
      };
    },
    getChecklist: async (projectId) => checklistOf(projectId),
    addStep(projectId, step) {
      const list = (state.steps[projectId] ??= []);
      list.push({
        id: id('s'),
        phase: 'installation',
        position: list.length + 1,
        title: `Step ${list.length + 1}`,
        state: 'pending',
        progress: 0,
        startDate: null,
        endDate: null,
        evidence: [],
        comments: [],
        ...step,
      });
      return list.at(-1);
    },
    async completeStep(projectId, stepId) {
      record('completeStep', projectId, stepId);
      const step = find(projectId, stepId);
      if (checklistOf(projectId).steps.find((x) => x.id === stepId).locked) fail('This step is locked.', 'step_locked', 409);
      if (step.state === 'pending') step.state = 'awaiting_evidence';
      else if (step.state === 'awaiting_evidence') {
        if (step.settings?.asksServerName && !step.serverName) {
          if (!step.settings.serverNameSuggestion)
            fail('This project has no customer name. Type a server name and save it.', 'server_name_required', 409);
          step.serverName = step.settings.serverNameSuggestion;
        }
        if ((step.settings?.evidenceSlots ?? []).some((slot) => !step.evidence.some((e) => e.slot === slot.key)))
          fail('Add a file for every evidence field.', 'evidence_required', 409);
        if (step.evidenceRequired !== false && !step.evidence.length)
          fail('Upload at least one evidence file to complete this step.', 'evidence_required', 409);
        step.state = 'complete';
        step.reviewStatus = 'waiting';
        step.progress = 100;
      }
      step.workedAt = Date.now();
      return changed(null);
    },
    async untickStep(projectId, stepId) {
      record('untickStep', projectId, stepId);
      const step = find(projectId, stepId);
      if (step.state === 'complete') fail('A complete step cannot be undone.', 'forbidden', 403);
      step.state = 'pending';
      step.evidence = [];
      return changed(null);
    },
    async saveAnswers(projectId, stepId, answers) {
      record('saveAnswers', projectId, stepId, answers);
      find(projectId, stepId).answers = { ...answers };
      return changed(null);
    },
    async saveServerName(projectId, stepId, name) {
      record('saveServerName', projectId, stepId, name);
      find(projectId, stepId).serverName = name;
      return changed(null);
    },
    async skipStep(projectId, stepId, reason) {
      record('skipStep', projectId, stepId, reason);
      Object.assign(find(projectId, stepId), {
        state: 'complete',
        reviewStatus: 'waiting',
        progress: 100,
        skipReason: reason,
        skippedAt: Date.now(),
        skippedByName: state.me?.name ?? '',
      });
      return changed(null);
    },
    async addEvidence(projectId, stepId, file, slot) {
      record('addEvidence', projectId, stepId, file.name, slot);
      const step = find(projectId, stepId);
      step.evidence.push({
        id: id('ev'),
        name: file.name,
        mediaType: file.type || 'image/png',
        size: file.size,
        uploadedByName: state.me?.name ?? '',
        uploadedAt: Date.now(),
        canRemove: true,
        slot: slot ?? null,
      });
      return changed(null);
    },
    async removeEvidence(projectId, stepId, evidenceId) {
      state.calls.push(['removeEvidence', projectId, stepId, evidenceId]);
      const step = find(projectId, stepId);
      step.evidence = step.evidence.filter((e) => e.id !== evidenceId);
      return changed(null);
    },
    async addStepComment(projectId, stepId, body) {
      record('addStepComment', projectId, stepId, body);
      find(projectId, stepId).comments.push({ id: id('c'), body, authorName: state.me?.name ?? '', createdAt: Date.now() });
      return changed(null);
    },
    /* The lookup sheet. The fake "reads" every file as the same small table. */
    async getLookup(projectId) {
      state.calls.push(['getLookup', projectId]);
      return state.lookups[projectId]?.at(-1) ?? null;
    },
    async previewLookup(projectId, file) {
      record('previewLookup', projectId, file.name);
      return lookupTable();
    },
    async saveLookup(projectId, file) {
      record('saveLookup', projectId, file.name);
      const versions = (state.lookups[projectId] ??= []);
      versions.push({
        ...lookupTable(),
        version: versions.length + 1,
        fileName: file.name,
        uploadedByName: 'Asha',
        uploadedAt: 0,
      });
      return changed(versions.at(-1));
    },
    /* The firewall policy sheet. The fake "reads" every file as the same small table. */
    async getFirewallPolicy(projectId) {
      state.calls.push(['getFirewallPolicy', projectId]);
      return state.firewallPolicies[projectId]?.at(-1) ?? null;
    },
    async previewFirewallPolicy(projectId, file) {
      record('previewFirewallPolicy', projectId, file.name);
      return policyTable();
    },
    async saveFirewallPolicy(projectId, file) {
      record('saveFirewallPolicy', projectId, file.name);
      const versions = (state.firewallPolicies[projectId] ??= []);
      versions.push({ ...policyTable(), version: versions.length + 1, fileName: file.name, uploadedByName: 'Asha', uploadedAt: 0 });
      return changed(versions.at(-1));
    },
    getEvidenceBlob: async () => new Blob(['x'], { type: 'image/png' }),
    getEvidenceViewBlob: async (projectId, evidenceId) => {
      state.calls.push(['getEvidenceViewBlob', projectId, evidenceId]);
      return new Blob(['x'], { type: 'image/png' });
    },

    /* The Admin's checklist controls. `sops` maps a work type to its steps; `server.failNext` refuses the next write. */
    refresh: () => {
      state.calls.push(['refresh']);
      api.changed();
    },
    listChecklists: async (projectId) => (state.checklists[projectId] ?? []).map((c) => ({ ...c })),
    addChecklist(projectId, checklist) {
      const made = { id: id('cl'), moduleRef: null, moduleType: null, workType: 'new', status: 'draft', ...checklist };
      (state.checklists[projectId] ??= []).push(made);
      return made;
    },
    getDraftOptions: async (projectId, { moduleRef, moduleType, workType }) => {
      const suggested = suggestions[moduleType];
      const used = workType ?? (suggested ? 'existing' : 'new');
      const existingOk = used !== 'existing' || (Boolean(state.sops.existing) && (existingFor?.includes(moduleType) ?? true));
      const brandless = used === 'new' && noBrand.includes(moduleRef);
      const available = existingOk && !brandless;
      return {
        workType: used,
        available,
        unavailable: available ? null : brandless ? 'brand' : 'reconfiguration',
        suggestion: { workType: suggested ? 'existing' : 'new', source: suggested?.source ?? null, more: suggested?.more ?? 0 },
        options: (used === 'new' && draftOptions[moduleType]) || [],
      };
    },
    listWorkTypes: async () => ({ ...state.workTypes }),
    async generateChecklist(projectId, { moduleRef, moduleType, workType, options }) {
      record('generateChecklist', projectId, moduleRef, workType, ...(options ? [options] : []));
      if (!state.sops[workType]) fail('No published SOP matches this module and work type.', 'sop_not_found', 404);
      // the server sends the question of each option that has one, for the draft to show what was chosen
      const optionLabels = Object.fromEntries((draftOptions[moduleType] ?? []).filter((o) => o.label).map((o) => [o.key, o.label]));
      const made = api.addChecklist(projectId, { moduleRef, moduleType, workType, options: options ?? {}, optionLabels });
      state.sops[workType].forEach((s) => api.addStep(projectId, { checklistId: made.id, ...s }));
      return changed(null);
    },
    async publishChecklist(projectId, checklistId) {
      record('publishChecklist', projectId, checklistId);
      state.checklists[projectId].find((c) => c.id === checklistId).status = 'published';
      return changed(null);
    },
    async discardChecklist(projectId, checklistId) {
      record('discardChecklist', projectId, checklistId);
      state.checklists[projectId] = state.checklists[projectId].filter((c) => c.id !== checklistId);
      state.steps[projectId] = (state.steps[projectId] ?? []).filter((s) => s.checklistId !== checklistId);
      return changed(null);
    },
    async addChecklistStep(projectId, checklistId, step) {
      record('addChecklistStep', projectId, checklistId, step);
      api.addStep(projectId, { checklistId, ...step });
      return changed(null);
    },
    async updateStep(projectId, stepId, changes) {
      record('updateStep', projectId, stepId, changes);
      Object.assign(find(projectId, stepId), changes);
      return changed(null);
    },
    async deleteStep(projectId, stepId) {
      record('deleteStep', projectId, stepId);
      state.steps[projectId] = state.steps[projectId].filter((s) => s.id !== stepId);
      return changed(null);
    },
    async addOwnStep(projectId, checklistId, { title, instructions, reason, afterStepId }) {
      record('addOwnStep', projectId, checklistId, { title, instructions, reason, afterStepId });
      const made = api.addStep(projectId, {
        checklistId,
        title,
        instructions,
        addReason: reason,
        addedById: state.me?.id,
        addedByName: state.me?.name ?? '',
        addedAt: Date.now(),
      });
      place(projectId, made, afterStepId);
      return changed(null);
    },
    async moveStep(projectId, stepId, afterStepId) {
      record('moveStep', projectId, stepId, afterStepId);
      place(projectId, find(projectId, stepId), afterStepId);
      return changed(null);
    },
    async reorderSteps(projectId, checklistId, stepIds) {
      record('reorderSteps', projectId, checklistId, stepIds);
      stepIds.forEach((stepId, i) => {
        find(projectId, stepId).position = i + 1;
      });
      return changed(null);
    },
    async resetStep(projectId, stepId) {
      record('resetStep', projectId, stepId);
      Object.assign(find(projectId, stepId), { state: 'pending', progress: 0, evidence: [] });
      return changed(null);
    },
    async approveStep(projectId, stepId, attempt) {
      record('approveStep', projectId, stepId, attempt);
      decide(projectId, stepId, attempt, 'waiting', 'approved').reviewStatus = 'approved';
      return changed(null);
    },
    async rejectStep(projectId, stepId, attempt, reason) {
      record('rejectStep', projectId, stepId, attempt, reason);
      const step = decide(projectId, stepId, attempt, 'waiting', 'sent_back', reason);
      Object.assign(step, {
        reviewStatus: 'sent_back',
        attempt: attempt + 1,
        state: 'pending',
        progress: 0,
        earlierEvidence: [...(step.earlierEvidence ?? []), ...step.evidence.map((e) => ({ ...e, attempt, canRemove: false }))],
        evidence: [],
        completedByName: null,
        completedAt: null,
        skippedByName: null,
        skippedAt: null,
        skipReason: null,
      });
      return changed(null);
    },
    async undoApproval(projectId, stepId, attempt, reason) {
      record('undoApproval', projectId, stepId, attempt, reason);
      decide(projectId, stepId, attempt, 'approved', 'approval_undone', reason).reviewStatus = 'waiting';
      return changed(null);
    },
    async approveAll(projectId, checklistId, steps) {
      record(
        'approveAll',
        projectId,
        checklistId,
        steps.map((s) => s.id),
      );
      steps.forEach((s) => {
        decide(projectId, s.id, s.attempt, 'waiting', 'approved').reviewStatus = 'approved';
      });
      return changed(null);
    },
    listWaitingReviews: async () => state.waitingReviews,
    async reassignProject(projectId, fromId, toId) {
      record('reassignProject', projectId, fromId, toId);
      state.assignments = state.assignments.filter((a) => !(a.projectId === projectId && a.engineerId === fromId));
      api.assign(projectId, toId);
      return changed(null);
    },
  });

  /* Reopening answers as the server does: 409 with a published checklist, otherwise the project's drafts go with it */
  for (const name of ['reopenIntake', 'reopenClassification']) {
    const reopen = api[name];
    api[name] = async (projectId, ...rest) => {
      const lists = state.checklists[projectId] ?? [];
      if (lists.some((c) => c.status === 'published'))
        fail('The classification is locked because a checklist was published for this project.', 'classification_locked', 409);
      const result = await reopen(projectId, ...rest);
      state.checklists[projectId] = lists.filter((c) => c.status !== 'draft');
      state.steps[projectId] = (state.steps[projectId] ?? []).filter((s) =>
        state.checklists[projectId].some((c) => c.id === s.checklistId),
      );
      state.calls.push(['draftsDiscardedByReopen', projectId, lists.length - state.checklists[projectId].length]);
      return result;
    };
  }
  return api;
}
