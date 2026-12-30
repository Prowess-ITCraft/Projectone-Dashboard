import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FormField, Notice } from '@/components';
import { useSession } from '@/app/session';
import { homeFor } from '@/app/navigation';
import { LOGO } from '@/lib/logo';
import { newPasswordErrors } from '@/domain/passwordRules';
import { NewPasswordFields } from './NewPasswordFields';
import { PasswordInput } from './PasswordInput';
import { ProjectSteps } from './ProjectSteps';

/*
  Shown after signing in with a temporary password (a new or reset account), or with an old one that does not meet the
  password rules. Nothing else opens until it is done.
*/
export default function ChangePasswordPage() {
  const { session, changePassword, signOut } = useSession();
  const nav = useNavigate();
  const [form, setForm] = useState({ current: '', next: '', again: '' });
  const [touched, setTouched] = useState(false);
  const [failure, setFailure] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => {
    setForm({ ...form, [key]: e.target.value });
    // a refused new password stays marked until it is changed
    if (key === 'next' || failure?.code !== 'weak_password') setFailure(null);
  };
  const refusal = failure?.code === 'weak_password' ? failure.message : undefined;

  const errors = {
    current: !form.current ? 'Enter the password you signed in with.' : undefined,
    ...newPasswordErrors(form, session),
  };

  const submit = async (e) => {
    e.preventDefault();
    setTouched(true);
    if (Object.values(errors).some(Boolean)) return;
    setFailure(null); // so the same refusal a second time is shown and read out again
    setBusy(true);
    try {
      const me = await changePassword(form.current, form.next);
      nav(homeFor(me), { replace: true });
    } catch (error) {
      setFailure(error);
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <main className="login-main">
        <div className="login-form-wrap">
          <div className="login-brand">
            <img src={LOGO} alt="" />
            <span>ProjectOne</span>
          </div>
          <h1 className="login-title">Choose a new password</h1>
          <p className="login-sub">The password you signed in with is temporary or does not meet the rules. Choose your own to continue.</p>

          <form onSubmit={submit} noValidate className="login-form">
            {failure && !refusal && <Notice tone="error">{failure.message}</Notice>}
            <FormField label="Current password" error={touched ? errors.current : undefined}>
              {(f) => <PasswordInput control={f.control} value={form.current} onChange={set('current')} />}
            </FormField>
            <NewPasswordFields form={form} set={set} errors={touched ? errors : {}} refusal={refusal} person={session} />
            <button type="submit" className="btn login-submit" disabled={busy}>
              {busy ? 'Saving' : 'Save and continue'}
            </button>
          </form>
          <p className="login-foot">
            <button type="button" className="btn ghost sm" onClick={signOut}>
              Sign out
            </button>
          </p>
        </div>
      </main>
      <aside className="login-aside">
        <ProjectSteps />
      </aside>
    </div>
  );
}
