import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowRightIcon, MoonIcon, SunIcon } from '@phosphor-icons/react';
import { Copyright, FormField, Notice } from '@/components';
import { demoAccount, useSession } from '@/app/session';
import { homeFor } from '@/app/navigation';
import { LOGO } from '@/lib/logo';
import { useTheme } from '@/lib/theme';
import { PasswordInput } from './PasswordInput';
import { ProjectSteps } from './ProjectSteps';

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function LoginPage() {
  const { signIn, ended } = useSession();
  const nav = useNavigate();
  const { dark, toggle } = useTheme();
  // decided when the app is built: a production build leaves the box out entirely
  const demo = import.meta.env.DEV ? demoAccount() : null;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [touched, setTouched] = useState(false);
  const [failure, setFailure] = useState('');
  const [busy, setBusy] = useState(false);

  const errors = {
    email: !email.trim() ? 'Enter your email.' : !EMAIL.test(email.trim()) ? 'Enter a valid email address.' : undefined,
    password: !password ? 'Enter your password.' : undefined,
  };

  const submit = async (e) => {
    e.preventDefault();
    setTouched(true);
    setFailure('');
    if (errors.email || errors.password) return;
    setBusy(true);
    try {
      const me = await signIn(email, password);
      nav(homeFor(me), { replace: true });
    } catch (error) {
      setFailure(error.message);
      setBusy(false);
    }
  };

  const fillDemo = () => {
    setEmail(demo.email);
    setPassword(demo.password);
    setFailure('');
  };

  return (
    <div className="login">
      <button
        type="button"
        className="icon-btn login-theme"
        aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}
        title={dark ? 'Switch to light theme' : 'Switch to dark theme'}
        onClick={toggle}
      >
        {dark ? <SunIcon size={18} aria-hidden="true" /> : <MoonIcon size={18} aria-hidden="true" />}
      </button>
      <main className="login-main">
        <div className="login-form-wrap">
          <div className="login-brand">
            <img src={LOGO} alt="" />
            <span>ProjectOne</span>
          </div>
          <h1 className="login-title">Welcome</h1>

          <form onSubmit={submit} noValidate className="login-form">
            {failure ? <Notice tone="error">{failure}</Notice> : ended && <Notice tone="info">{ended}</Notice>}
            <FormField label="Email" error={touched ? errors.email : undefined}>
              {(f) => (
                <input
                  {...f.control}
                  type="email"
                  className="input"
                  autoComplete="username"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setFailure('');
                  }}
                />
              )}
            </FormField>
            <FormField label="Password" error={touched ? errors.password : undefined}>
              {(f) => (
                <PasswordInput
                  control={f.control}
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value);
                    setFailure('');
                  }}
                />
              )}
            </FormField>
            <button type="submit" className="btn login-submit" disabled={busy}>
              {busy ? 'Signing in' : 'Sign in'}
              <ArrowRightIcon size={16} weight="bold" aria-hidden="true" />
            </button>
          </form>

          {demo && (
            <div className="login-demo">
              <div>
                <b>Demo access</b>
                <span className="num">
                  {demo.email} / {demo.password}
                </span>
              </div>
              <button type="button" className="btn ghost sm" onClick={fillDemo}>
                Fill in
              </button>
            </div>
          )}
          <p className="login-foot">No account? Ask your Admin.</p>
          <Copyright className="login-copyright" />
        </div>
      </main>
      <aside className="login-aside">
        <ProjectSteps />
      </aside>
    </div>
  );
}
