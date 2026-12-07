import { useRef, useState } from 'react';
import { CameraIcon, UploadSimpleIcon } from '@phosphor-icons/react';
import { Notice } from '@/components';
import { ACCEPT, evidenceProblem, megabytes } from './evidenceRules';

/* The upload buttons of one step, with the limits and how many files are there. Every file is checked before any is
   sent. */
export function EvidenceUpload({ step, slot, limits, busy, onAdd }) {
  const target = slot ? `${slot.label}, ${step.title}` : step.title;
  // each evidence field has its own allowance; files with no field use up none of it
  const have = slot ? step.evidence.filter((e) => e.slot === slot.key).length : step.evidence.length;
  const camera = useRef(null);
  const device = useRef(null);
  const [problem, setProblem] = useState('');

  const pick = (e) => {
    const files = [...(e.target.files ?? [])];
    e.target.value = '';
    const why = files.map((file, i) => evidenceProblem(file, limits, have, i, slot ? 'Each field' : 'A step')).find(Boolean);
    setProblem(why ?? '');
    if (!why && files.length) onAdd(files, slot?.key);
  };

  return (
    <div className="ev-add">
      {problem && <Notice tone="error">{problem}</Notice>}
      <div className="action-row">
        <button type="button" className="btn ghost sm" disabled={busy} onClick={() => camera.current?.click()}>
          <CameraIcon size={16} aria-hidden="true" />
          Take photo
        </button>
        <button type="button" className="btn ghost sm" disabled={busy} onClick={() => device.current?.click()}>
          <UploadSimpleIcon size={16} aria-hidden="true" />
          Upload files
        </button>
      </div>
      {/* "capture" opens the camera on a phone; on a computer it is an ordinary file picker */}
      <input
        ref={camera}
        data-testid="evidence-camera"
        type="file"
        accept="image/*"
        capture="environment"
        className="sr-only"
        tabIndex={-1}
        aria-label={`Take a photo for ${target}`}
        onChange={pick}
      />
      <input
        ref={device}
        data-testid="evidence-device"
        type="file"
        accept={ACCEPT}
        multiple
        className="sr-only"
        tabIndex={-1}
        aria-label={`Upload evidence for ${target}`}
        onChange={pick}
      />
      <small>
        {have} of {limits.maxFiles} files{slot ? ' in this field' : ''}. {limits.acceptedText}, up to {megabytes(limits.maxBytes)} each.
        HEIC photos are saved as JPG.
      </small>
    </div>
  );
}
