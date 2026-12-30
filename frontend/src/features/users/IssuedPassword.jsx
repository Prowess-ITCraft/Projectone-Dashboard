import { useState } from 'react';
import { Notice } from '@/components';
import { formatTimestamp } from '@/features/projects/labels';

/*
  A temporary password, right after it was made: the only time anyone can see it. `issued` is { user, password, title }.
  Copying takes the email with it, ready to send. If the browser refuses to copy, the password is still there to select.
*/
export function IssuedPassword({ issued, onDone }) {
  const { user, password, title } = issued;
  const [copied, setCopied] = useState('');
  const until = formatTimestamp(user.temporaryPasswordExpiresAt);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(
        [
          'ProjectOne login',
          `Email: ${user.email}`,
          `Temporary password: ${password}`,
          `Sign in before ${until} and choose your own.`,
        ].join('\n'),
      );
      setCopied('Copied. Send it privately.');
    } catch {
      setCopied('The browser did not allow copying. Select the password and copy it by hand.');
    }
  };

  return (
    <Notice
      tone="warning"
      title={title}
      actions={
        <>
          <button type="button" className="btn sm" onClick={copy}>
            Copy login details
          </button>
          <button type="button" className="btn ghost sm" onClick={onDone}>
            Done
          </button>
        </>
      }
    >
      <p>
        {user.email} <code className="temp-password">{password}</code>
      </p>
      <p>
        This password is shown only now. It works until {until}, and {user.name} must choose a new one at first sign-in.
      </p>
      {copied && <p>{copied}</p>}
    </Notice>
  );
}
