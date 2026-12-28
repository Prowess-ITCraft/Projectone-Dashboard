import { useState } from 'react';
import { Card, DataTable, Dialog, ErrorState, FormField, LoadingState, Notice, PageHead, StatusBadge } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { ROLES, can } from '@/domain/permissions';
import { formatTimestamp } from '@/features/projects/labels';
import { useAction } from '@/lib/useAction';
import { useMediaQuery } from '@/lib/useMediaQuery';
import { IssuedPassword } from './IssuedPassword';

const COLUMNS = ['Name', 'Email', 'Role', 'Status', 'Last sign-in', ''];
/* The sidebar stays up to 860px, so six columns plus the buttons need the card layout well before the phone one */
const CARDS_QUERY = '(max-width: 1279px)';
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/*
  Accounts, for the Admin only: add an engineer, reset a password, deactivate or reactivate an account. A new or reset
  account gets a random temporary password, which is on screen once, until Done, and works for 48 hours. Nobody can see
  it again, or a password a person chose: a lost one is replaced with another reset.
*/
export default function UsersPage() {
  const api = useApi();
  const { actor } = useActor();
  const { data, error, loading, reload } = useApiQuery((a) => a.listUsers());
  const [form, setForm] = useState({ name: '', email: '' });
  const [touched, setTouched] = useState(false);
  const [issued, setIssued] = useState(null);
  const [deactivating, setDeactivating] = useState(null);
  const [run, action] = useAction();
  const narrow = useMediaQuery(CARDS_QUERY);

  if (!can(actor, 'manage_users')) return <Notice tone="warning">Only an Admin can manage users.</Notice>;
  if (loading) return <LoadingState label="Loading the users" />;
  if (error) return <ErrorState title="The users could not be loaded" message={error.message} onRetry={reload} />;

  const errors = {
    name: !form.name.trim() ? "Enter the engineer's full name." : undefined,
    email: !EMAIL.test(form.email.trim()) ? 'Enter a valid email address.' : undefined,
  };

  const add = async (e) => {
    e.preventDefault();
    setTouched(true);
    if (errors.name || errors.email) return;
    const result = await run(() => api.addEngineer({ name: form.name.trim(), email: form.email.trim() }));
    if (!result) return;
    setIssued({ ...result, title: `Account created for ${result.user.name}` });
    setForm({ name: '', email: '' });
    setTouched(false);
  };

  const reset = async (user) => {
    const result = await run(() => api.resetPassword(user.id));
    if (result) setIssued({ ...result, title: `New temporary password for ${result.user.name}` });
  };

  const deactivate = async () => {
    const done = await run(() => api.setUserActive(deactivating.id, false));
    if (done) setDeactivating(null);
  };

  const statusBadges = (u) => (
    <>
      <StatusBadge tone={u.active ? 'positive' : 'muted'}>{u.active ? 'Active' : 'Deactivated'}</StatusBadge>
      {u.active && u.mustChangePassword && (
        <StatusBadge tone="warning" className="inline">
          New password pending
        </StatusBadge>
      )}
    </>
  );

  const rowActions = (u) =>
    u.id !== actor.id && (
      <div className="action-row user-actions">
        <button
          type="button"
          className="btn ghost sm"
          disabled={action.busy}
          aria-label={`Reset the password of ${u.name}`}
          onClick={() => reset(u)}
        >
          Reset password
        </button>
        {u.active ? (
          <button
            type="button"
            className="btn ghost sm"
            aria-label={`Deactivate ${u.name}`}
            onClick={() => {
              action.clear();
              setDeactivating(u);
            }}
          >
            Deactivate
          </button>
        ) : (
          <button
            type="button"
            className="btn ghost sm"
            disabled={action.busy}
            aria-label={`Reactivate ${u.name}`}
            onClick={() => run(() => api.setUserActive(u.id, true))}
          >
            Reactivate
          </button>
        )}
      </div>
    );

  return (
    <>
      <PageHead title="Users" sub="Everyone who can sign in. Engineers see only the projects assigned to them." />
      <div className="stack">
        {issued && <IssuedPassword key={issued.password} issued={issued} onDone={() => setIssued(null)} />}
        {action.error && !deactivating && <Notice tone="error">{action.error}</Notice>}

        <Card title="Add an engineer">
          <form onSubmit={add} noValidate>
            <div className="form-grid">
              <FormField label="Full name" error={touched ? errors.name : undefined}>
                {(f) => (
                  <input {...f.control} className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                )}
              </FormField>
              <FormField label="Email" error={touched ? errors.email : undefined}>
                {(f) => (
                  <input
                    {...f.control}
                    type="email"
                    className="input"
                    autoComplete="off"
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                  />
                )}
              </FormField>
            </div>
            <button type="submit" className="btn" disabled={action.busy}>
              Add engineer
            </button>
          </form>
        </Card>

        <Card flush title="Accounts" hint={<span className="num">{data.length}</span>}>
          {narrow ? (
            <ul className="row-cards" aria-label="Accounts">
              {data.map((u) => (
                <li key={u.id} className={`row-card${u.active ? '' : ' muted-row'}`}>
                  <div className="row-card-head">
                    <span className="strong">{u.name}</span>
                    {statusBadges(u)}
                  </div>
                  <p className="row-card-sub">{u.email}</p>
                  <dl className="row-card-facts">
                    <dt>Role</dt>
                    <dd>{ROLES[u.role] ?? u.role}</dd>
                    <dt>Last sign-in</dt>
                    <dd>{u.lastLoginAt ? formatTimestamp(u.lastLoginAt) : <span className="muted">Never</span>}</dd>
                  </dl>
                  {rowActions(u)}
                </li>
              ))}
              {!data.length && <li className="row-card empty">No accounts yet.</li>}
            </ul>
          ) : (
            <DataTable columns={COLUMNS} isEmpty={!data.length} empty="No accounts yet." className="users" caption="Accounts">
              {data.map((u) => (
                <tr key={u.id} className={u.active ? '' : 'muted-row'}>
                  <td className="strong">{u.name}</td>
                  <td className="user-email">{u.email}</td>
                  <td>{ROLES[u.role] ?? u.role}</td>
                  <td>{statusBadges(u)}</td>
                  <td>{u.lastLoginAt ? formatTimestamp(u.lastLoginAt) : <span className="muted">Never</span>}</td>
                  <td className="actions-cell">{rowActions(u)}</td>
                </tr>
              ))}
            </DataTable>
          )}
        </Card>
      </div>

      <Dialog
        open={Boolean(deactivating)}
        role="alertdialog"
        onClose={() => setDeactivating(null)}
        title={deactivating ? `Deactivate ${deactivating.name}?` : ''}
        description="They are signed out at once and can no longer sign in. Their history is kept, and you can reactivate the account later."
        actions={
          <>
            <button type="button" className="btn ghost sm" onClick={() => setDeactivating(null)} data-autofocus>
              Cancel
            </button>
            <button type="button" className="btn sm" disabled={action.busy} onClick={deactivate}>
              Deactivate
            </button>
          </>
        }
      >
        {action.error && deactivating && <Notice tone="error">{action.error}</Notice>}
      </Dialog>
    </>
  );
}
