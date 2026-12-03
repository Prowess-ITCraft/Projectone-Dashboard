import { useState } from 'react';
import { Card, Notice } from '@/components';
import { useApi } from '@/data/api';
import { AddStepDialog } from './AddStepDialog';
import { ConfirmDialog } from './ConfirmDialog';
import { CHECKLIST_PHASES, progressOf } from './constants';
import { EngineerStep } from './EngineerStep';
import { useWrite } from './useWrite';

const untouched = (s) => s.state === 'pending' && !s.progress && !s.evidence.length && !s.comments.length;

const QUESTIONS = {
  delete: { title: 'Delete this step?', text: (s) => `"${s.title}" will be removed from the checklist.`, label: 'Delete step' },
  undo: {
    title: 'Set this step back to not started?',
    text: (s) => `The evidence of "${s.title}" is deleted. Comments are kept.`,
    label: 'Set back',
  },
};

/*
  One published checklist for an engineer: progress, the steps by phase and the engineer's actions. `steps` are in the
  order they are done in. With `viewOnly` there is no write control at all. A refusal (403 or 409) is shown here, so it
  stays on screen after the refresh has taken away the control that caused it.
*/
export function EngineerBlock({ projectId, name, checklist, steps, limits, actorId, allowed, viewOnly }) {
  const api = useApi();
  const [write, state] = useWrite();
  const [adding, setAdding] = useState(false);
  const [confirm, setConfirm] = useState(null); // { kind: 'delete' | 'undo', step }
  const [dragged, setDragged] = useState(null);
  const { total, done, pct } = progressOf(steps);
  const current = steps.find((s) => s.state !== 'complete');
  const may = Object.fromEntries(Object.entries(allowed).map(([action, yes]) => [action, yes && !viewOnly]));

  const ask = (kind, step) => {
    state.clear();
    setConfirm({ kind, step });
  };

  // puts the step after another one, or at the very start with null
  const move = (id, afterId) => write(() => api.moveStep(projectId, id, afterId));
  const dropOn = (targetId) => {
    const from = steps.findIndex((s) => s.id === dragged);
    const to = steps.findIndex((s) => s.id === targetId);
    setDragged(null);
    if (from < 0 || to < 0 || from === to || state.busy) return;
    move(dragged, from < to ? targetId : (steps[to - 1]?.id ?? null));
  };

  // only a step the engineer added, and only while it is not complete
  const ownControls = (step, i) => {
    if (!may.add || !step.addedById || step.addedById !== actorId || step.state === 'complete') return undefined;
    const before = steps[i - 1];
    const next = steps[i + 1];
    return {
      up: before && before.state !== 'complete' ? () => move(step.id, steps[i - 2]?.id ?? null) : null,
      down: next ? () => move(step.id, next.id) : null,
      remove: untouched(step) ? () => ask('delete', step) : null,
    };
  };

  // any step is a place to drop on, but only the engineer's own unfinished steps can be dragged
  const dragFor = (step, own) =>
    may.add
      ? {
          dragging: dragged === step.id,
          props: {
            draggable: Boolean(own) && !state.busy,
            onDragStart: (e) => {
              e.dataTransfer?.setData('text/plain', step.id);
              setDragged(step.id);
            },
            onDragEnd: () => setDragged(null),
            onDragOver: (e) => dragged && e.preventDefault(),
            onDrop: (e) => {
              e.preventDefault();
              if (dragged) dropOn(step.id);
            },
          },
        }
      : undefined;

  const actionsFor = (step) => ({
    // the server takes evidence only for a step marked done, so the first upload marks it
    addEvidence: (files) =>
      write(async () => {
        if (step.state === 'pending') await api.completeStep(projectId, step.id);
        for (const file of files) await api.addEvidence(projectId, step.id, file);
      }),
    removeEvidence: (item) => write(() => api.removeEvidence(projectId, step.id, item.id)),
    addComment: async (body) => (await write(() => api.addStepComment(projectId, step.id, body))) === 'ok',
    complete: () =>
      write(async () => {
        // a step that needs no evidence may still be pending: mark it done, then finish it
        if (step.state === 'pending') await api.completeStep(projectId, step.id);
        await api.completeStep(projectId, step.id);
      }),
    undo: () => ask('undo', step),
  });

  const save = async (step) => {
    if ((await write(() => api.addOwnStep(projectId, checklist.id, step))) === 'ok') setAdding(false);
  };
  const answer = async () => {
    const { kind, step } = confirm;
    await write(() => (kind === 'delete' ? api.deleteStep(projectId, step.id) : api.untickStep(projectId, step.id)));
    setConfirm(null);
  };

  return (
    <section aria-label={name}>
      <Card title={name} hint={<span className="num">{`${done} of ${total} steps done`}</span>}>
        <div className="stack">
          <progress className="ck-bar" max={100} value={pct} aria-label={`Progress of ${name}`} />
          {state.error && !adding && (
            <Notice
              tone="error"
              actions={
                <button type="button" className="btn ghost sm" onClick={state.clear}>
                  Dismiss
                </button>
              }
            >
              {state.error}
            </Notice>
          )}
          {CHECKLIST_PHASES.map(([phase, label]) => {
            const rows = steps.filter((s) => s.phase === phase);
            if (!rows.length) return null;
            return (
              <section key={phase} aria-label={`${label} steps for ${name}`}>
                <h3 className="ck-phase">{label}</h3>
                <ol className="ck-list">
                  {rows.map((step) => {
                    // numbered through the whole checklist, so "Finish step N first" names one step
                    const i = steps.indexOf(step);
                    const own = ownControls(step, i);
                    return (
                      <EngineerStep
                        key={step.id}
                        projectId={projectId}
                        step={step}
                        number={i + 1}
                        current={step.id === current?.id}
                        lockedText={`Finish step ${i} first`}
                        limits={limits}
                        may={may}
                        own={own}
                        busy={state.busy}
                        actions={actionsFor(step)}
                        drag={dragFor(step, own)}
                      />
                    );
                  })}
                </ol>
              </section>
            );
          })}
          {may.add && (
            <div className="action-row">
              <button
                type="button"
                className="btn ghost sm"
                disabled={state.busy}
                onClick={() => {
                  state.clear();
                  setAdding(true);
                }}
              >
                Add a step
              </button>
            </div>
          )}
        </div>
      </Card>
      {adding && may.add && (
        <AddStepDialog steps={steps} busy={state.busy} error={state.error} onSave={save} onClose={() => setAdding(false)} />
      )}
      {confirm && !viewOnly && (
        <ConfirmDialog
          open
          title={QUESTIONS[confirm.kind].title}
          description={QUESTIONS[confirm.kind].text(confirm.step)}
          confirmLabel={QUESTIONS[confirm.kind].label}
          busy={state.busy}
          onConfirm={answer}
          onClose={() => setConfirm(null)}
        />
      )}
    </section>
  );
}
