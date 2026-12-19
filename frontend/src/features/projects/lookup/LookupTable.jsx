import { DataTable } from '@/components';

/* One view of the lookup sheet, as the server sends it. Long tables scroll inside their box. */
export function LookupTable({ view, label }) {
  return (
    // focusable so that a keyboard can scroll a long table
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
    <div className="lk-scroll" role="region" aria-label={label} tabIndex={0}>
      <DataTable columns={view.columns} caption={label} isEmpty={!view.rows.length} empty={view.empty ?? 'The sheet has nothing for this.'}>
        {view.rows.map((row, i) => (
          <tr key={i}>
            {row.map((cell, c) => (
              <td key={c}>{cell}</td>
            ))}
          </tr>
        ))}
      </DataTable>
    </div>
  );
}
