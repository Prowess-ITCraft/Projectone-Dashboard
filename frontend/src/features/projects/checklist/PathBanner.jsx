import { Notice, StatusBadge } from '@/components';

const BADGES = {
  format_required: { label: 'Format required', tone: 'warning' },
  format_recommended: { label: 'Format recommended', tone: 'neutral' },
  blocked: { label: 'Blocked', tone: 'warning' },
};

/* The badges a checklist's path asks for: Format required, Format recommended, Blocked. Nothing for an ordinary one. */
export function PathBadges({ paths }) {
  const keys = [...new Set((paths ?? []).filter(Boolean).flatMap((p) => p.badges))].filter((k) => BADGES[k]);
  return keys.map((k) => (
    <StatusBadge key={k} tone={BADGES[k].tone}>
      {BADGES[k].label}
    </StatusBadge>
  ));
}

/* What the answers say to do: the badges, the recommended start and why. `hidden` steps are not shown on this path. */
export function PathBanner({ path, hidden = 0 }) {
  if (!path || (!path.recommendedStart && !path.badges.length)) return null;
  const tone = path.severity === 'required' ? 'error' : path.severity === 'recommended' ? 'warning' : 'info';
  return (
    <Notice tone={tone} title={path.recommendedStartLabel ? `Recommended start: ${path.recommendedStartLabel}` : undefined}>
      <span className="ck-path">
        <PathBadges paths={[path]} />
        {path.reason && <span>{path.reason}</span>}
        {path.blockedCount > 0 && (
          <span>{`${path.blockedCount} step${path.blockedCount === 1 ? ' is' : 's are'} blocked. The reason is shown on each step.`}</span>
        )}
        {hidden > 0 && <span>{`${hidden} step${hidden === 1 ? ' is' : 's are'} not needed on this path and not shown.`}</span>}
      </span>
    </Notice>
  );
}
