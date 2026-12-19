import { useState } from 'react';
import { CaretDownIcon, CaretRightIcon } from '@phosphor-icons/react';
import { Dialog, LoadingState, Notice } from '@/components';
import { FIREWALL_POLICY, NOT_UPLOADED, POLICY_NOT_UPLOADED } from './constants';
import { LookupTable } from './LookupTable';

const DOMAIN_TITLE = 'Customer details from the lookup sheet';
const POLICY_TITLE = "Firewall policy from the customer's sheet";

/* Beside a step that needs it: the matching view of the sheet, read only, and the full sheet on request */
export function LookupPanel({ step, source }) {
  const [open, setOpen] = useState(false);
  const [full, setFull] = useState(false);
  const { data, error } = source;
  const policy = step.lookup.table === FIREWALL_POLICY;
  const title = policy ? POLICY_TITLE : DOMAIN_TITLE;
  const lookup = policy ? data?.firewall : data?.lookup;
  const view = lookup?.views[step.lookup.view];
  const Caret = open ? CaretDownIcon : CaretRightIcon;

  return (
    <div className="ck-detail lk-panel">
      <button
        type="button"
        className="btn ghost sm"
        aria-expanded={open}
        aria-label={`${title}: ${step.title}`}
        onClick={() => setOpen(!open)}
      >
        <Caret size={14} aria-hidden="true" />
        {title}
      </button>
      {open && (
        <>
          {error && <Notice tone="warning">The lookup table could not be loaded. {error.message}</Notice>}
          {!data && !error && <LoadingState label="Loading the lookup table" />}
          {data && !lookup && <p className="note">{policy ? POLICY_NOT_UPLOADED : NOT_UPLOADED}</p>}
          {view && (
            <>
              <LookupTable view={view} label={`${title} for ${step.title}`} />
              <div className="action-row">
                <button type="button" className="btn ghost sm" onClick={() => setFull(true)}>
                  View full sheet
                </button>
              </div>
            </>
          )}
        </>
      )}
      {full && lookup && (
        <Dialog open wide onClose={() => setFull(false)} title="Lookup sheet">
          <p className="note">
            Customer: {lookup.customerName || 'not given'}. Location: {lookup.location || 'not given'}.
          </p>
          <LookupTable view={lookup.views.full} label="Full lookup sheet" />
        </Dialog>
      )}
    </div>
  );
}
