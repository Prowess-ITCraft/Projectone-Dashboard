import { useState } from 'react';
import { Card, Notice } from '@/components';
import { useApi } from '@/data/api';
import { ConfirmDialog } from './ConfirmDialog';
import { CHECKLIST_PHASES, progressOf } from './constants';
import { EngineerStep } from './EngineerStep';
import { PathBanner } from './PathBanner';
import { isPassed, reviewText } from './review';
import { SkipDialog } from './SkipDialog';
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
export function EngineerBlock({ projectId, name, steps, path, hidden, limits, actorId, allowed, viewOnly, lookup }) {
  const api = useApi();
  const [write, state] = useWrite();
  const [confirm, setConfirm] = useState(null); // { kind: 'delete' | 'undo', step }
  const [dragged, setDragged] = useState(null);
  const [skipping, setSkipping] = useState(null); // the step being skipped
  const { total, done, pct } = progressOf(steps);
  // a step that was sent back is marked on its own, and holds up nothing
  const first = steps.find((s) => !isPassed(s));
  const current = first?.locked ? undefined : first; // nobody can work on a locked step, so it is not the current one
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

  // only a step the engineer added, and only until it is finished for the first time
  const ownControls = (step, i) => {
    if (!may.add || !step.addedById || step.addedById !== actorId || isPassed(step)) return undefined;
    const before = steps[i - 1];
    const next = steps[i + 1];
    return {
      up: before && !isPassed(before) ? () => move(step.id, steps[i - 2]?.id ?? null) : null,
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
    addEvidence: (files, slot) =>
      write(async () => {
        if (step.state === 'pending') await api.completeStep(projectId, step.id);
        for (const file of files) await api.addEvidence(projectId, step.id, file, slot);
      }),
    saveAnswers: async (answers) => (await write(() => api.saveAnswers(projectId, step.id, answers))) === 'ok',
    saveName: async (name) => (await write(() => api.saveServerName(projectId, step.id, name))) === 'ok',
    skip: () => {
      state.clear();
      setSkipping(step);
    },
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

  const skip = async (reason) => {
    // a refusal (403, 409) closes the form and shows in the block; anything else keeps it open to try again
    if ((await write(() => api.skipStep(projectId, skipping.id, reason))) !== 'failed') setSkipping(null);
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
          <p className="note num">{reviewText(steps)}</p>
          <PathBanner path={path} hidden={hidden} />
          {state.error && !skipping && (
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
                        lookup={lookup}
                      />
                    );
                  })}
                </ol>
              </section>
            );
          })}
        </div>
      </Card>
      {skipping && !viewOnly && (
        <SkipDialog step={skipping} busy={state.busy} error={state.error} onSkip={skip} onClose={() => setSkipping(null)} />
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
