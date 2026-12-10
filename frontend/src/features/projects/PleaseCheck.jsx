import { StatusBadge } from '@/components';

/* The "Please check" mark on an order line, for a pairing or a reading that was not certain. `reason` is shown beside it. */
export function PleaseCheck({ title, reason }) {
  return (
    <span className="pair-source">
      <StatusBadge tone="warning" title={title ?? reason}>
        Please check
      </StatusBadge>
      {reason && <small className="source">{reason}</small>}
    </span>
  );
}
