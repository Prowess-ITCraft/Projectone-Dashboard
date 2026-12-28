import { useId } from 'react';
import { CheckCircleIcon, CircleIcon } from '@phosphor-icons/react';
import { FormField } from '@/components';
import { passwordRules } from '@/domain/passwordRules';
import { PasswordInput } from './PasswordInput';

/* The new password, typed twice, with the rules underneath: each one is ticked as soon as the password meets it. */
export function NewPasswordFields({ form, set, errors, person }) {
  const id = useId();
  return (
    <>
      <FormField label="New password" error={errors.next}>
        {(f) => (
          <PasswordInput
            control={{ ...f.control, 'aria-describedby': [f.control['aria-describedby'], id].filter(Boolean).join(' ') }}
            value={form.next}
            onChange={set('next')}
            autoComplete="new-password"
          />
        )}
      </FormField>
      <div className="password-rules" id={id}>
        <ul aria-label="Password rules">
          {passwordRules(form.next, person).map((rule) => (
            <li key={rule.key} className={rule.met ? 'is-met' : undefined}>
              {rule.met ? <CheckCircleIcon size={16} weight="fill" aria-hidden="true" /> : <CircleIcon size={16} aria-hidden="true" />}
              {rule.label}
              <span className="sr-only">{rule.met ? ' (met)' : ' (not met yet)'}</span>
            </li>
          ))}
        </ul>
        <p>Common passwords, such as Password@123, are refused.</p>
      </div>
      <FormField label="New password again" error={errors.again}>
        {(f) => <PasswordInput control={f.control} value={form.again} onChange={set('again')} autoComplete="new-password" />}
      </FormField>
    </>
  );
}
