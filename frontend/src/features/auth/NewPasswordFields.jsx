import { useEffect, useId, useRef } from 'react';
import { CheckCircleIcon, CircleIcon, XCircleIcon } from '@phosphor-icons/react';
import { FormField } from '@/components';
import { passwordRules } from '@/domain/passwordRules';
import { PasswordInput } from './PasswordInput';

/*
  The new password, typed twice, with the rules underneath. Once something is typed, each rule is ticked when the
  password meets it and red when it does not. `refusal` is the server's reason for refusing the new password.
*/
export function NewPasswordFields({ form, set, errors, refusal, person }) {
  const id = useId();
  const input = useRef(null);
  const typed = form.next !== '';
  // back to the field that was refused, where a screen reader reads out why
  useEffect(() => {
    if (refusal) input.current.focus();
  }, [refusal]);
  return (
    <>
      <FormField label="New password" error={refusal || errors.next}>
        {(f) => (
          <PasswordInput
            control={{ ...f.control, ref: input, 'aria-describedby': [f.control['aria-describedby'], id].filter(Boolean).join(' ') }}
            value={form.next}
            onChange={set('next')}
            autoComplete="new-password"
          />
        )}
      </FormField>
      <div className="password-rules" id={id}>
        <ul aria-label="Password rules">
          {passwordRules(form.next, person).map((rule) => {
            const state = rule.met ? 'is-met' : typed ? 'is-unmet' : undefined;
            const Icon = rule.met ? CheckCircleIcon : typed ? XCircleIcon : CircleIcon;
            return (
              <li key={rule.key} className={state}>
                <Icon size={16} weight={rule.met ? 'fill' : 'regular'} aria-hidden="true" />
                {rule.label}
                <span className="sr-only">{rule.met ? ' (met)' : ' (not met yet)'}</span>
              </li>
            );
          })}
        </ul>
        <p>Very common passwords are not allowed.</p>
      </div>
      <FormField label="New password again" error={errors.again}>
        {(f) => <PasswordInput control={f.control} value={form.again} onChange={set('again')} autoComplete="new-password" />}
      </FormField>
    </>
  );
}
