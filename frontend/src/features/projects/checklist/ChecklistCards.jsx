import { Link } from 'react-router-dom';
import { CaretRightIcon } from '@phosphor-icons/react';
import { StatusBadge } from '@/components';
import { progressOf } from './constants';

/* A checklist is started once any of its steps has left Pending */
function statusOfChecklist(steps) {
  const { total, done, inProgress } = progressOf(steps);
  if (total && done === total) return { label: 'Done', tone: 'positive' };
  if (done || inProgress) return { label: 'In progress', tone: 'warning' };
  return { label: 'Not started', tone: 'neutral' };
}

/* One card for each published checklist. The whole card is one link, to the checklist's own address. */
export function ChecklistCards({ blocks, base }) {
  return (
    <ul className="ck-cards" aria-label="Checklists">
      {blocks.map(({ checklist, name, steps }) => {
        const { total, done } = progressOf(steps);
        const status = statusOfChecklist(steps);
        return (
          <li key={checklist.id}>
            <Link to={`${base}/${checklist.id}`} className="ck-card">
              <span className="ck-card-main">
                <b>{name}</b>
                <span className="num">{`${done} of ${total} steps done`}</span>
              </span>
              <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
              <CaretRightIcon size={16} aria-hidden="true" />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
