import { useState } from 'react';
import { Card, DataTable, Dialog, ErrorState, FormField, LoadingState, Notice, PageHead, StatusBadge } from '@/components';
import { useActor } from '@/app/actor';
import { useApi, useApiQuery } from '@/data/api';
import { accountStatus, usableAdmins } from '@/domain/accounts';
import { ROLES, can } from '@/domain/permissions';
import { formatTimestamp } from '@/features/projects/labels';
import { useAction } from '@/lib/useAction';
import { useMediaQuery } from '@/lib/useMediaQuery';
import { EditEngineer } from './EditEngineer';
import { engineerErrors } from './engineerErrors';
import { IssuedPassword } from './IssuedPassword';

const COLUMNS = ['Name', 'Email', 'Role', 'Status', 'Last sign-in', ''];
/* The sidebar stays up to 860px, so six columns plus the buttons need the card layout well before the phone one */
const CARDS_QUERY = '(max-width: 1279px)';

const CONFIRM = {
  reset: {
    title: (name) => `Reset the password of ${name}?`,
    text: 'They are signed out at once and their current password stops working. The new temporary password is shown on this page once, so be ready to send it to them.',
    button: 'Reset password',
  },
  deactivate: {
    title: (name) => `Deactivate ${name}?`,
    text: 'They are signed out at once and can no longer sign in. Their history is kept, and you can reactivate the account later.',
    button: 'Deactivate',
  },
};

/*
  Accounts, for the Admin only: add or edit an engineer, reset a password, deactivate or reactivate an account. A new or reset
  account gets a random temporary password, which is on screen once, until Done, and works for 48 hours. Nobody can see
  it again, or a password a person chose: a lost one is replaced with another reset. An Admin account is created and
  reset only with a command on the server, so its row has no edit or reset button.
*/
export default function UsersPage() {
  const api = useApi();
  const { actor } = useActor();
  const { data, error, loading, reload } = useApiQuery((a) => a.listUsers());
  const [form, setForm] = useState({ name: '', email: '' });
  const [touched, setTouched] = useState(false);
  const [issued, setIssued] = useState(null);
  const [asking, setAsking] = useState(null); // { what: 'reset' or 'deactivate', user }, waiting for the confirmation
  const [editing, setEditing] = useState(null);
  const [run, action] = useAction();
  const narrow = useMediaQuery(CARDS_QUERY);

  if (!can(actor, 'manage_users')) return <Notice tone="warning">Only an Admin can manage users.</Notice>;
  if (loading) return <LoadingState label="Loading the users" />;
  if (error) return <ErrorState title="The users could not be loaded" message={error.message} onRetry={reload} />;

  const errors = engineerErrors(form);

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

  const saveEdit = async (values) => {
    const result = await api.editEngineer(editing.id, values);
    if (result.password) setIssued({ ...result, title: `New email and temporary password for ${result.user.name}` });
    return result;
  };

  const ask = (what, user) => {
    action.clear();
    setAsking({ what, user });
  };

  // a refusal keeps the dialog open with the reason; nothing was changed then
  const confirm = async () => {
    const { what, user } = asking;
    const result = await run(() => (what === 'reset' ? api.resetPassword(user.id) : api.setUserActive(user.id, false)));
    if (!result) return;
    if (what === 'reset') setIssued({ ...result, title: `New temporary password for ${result.user.name}` });
    setAsking(null);
  };

  const status = (u) => {
    const { label, tone, until } = accountStatus(u);
    return (
      <>
        <StatusBadge tone={tone}>{label}</StatusBadge>
        {until && <small className="user-until">until {formatTimestamp(until)}</small>}
      </>
    );
  };

  const rowActions = (u) =>
    u.id !== actor.id && (
      <div className="action-row user-actions">
        {u.role !== 'admin' && (
          <button type="button" className="btn ghost sm" aria-label={`Edit ${u.name}`} onClick={() => setEditing(u)}>
            Edit
          </button>
        )}
        {u.role !== 'admin' && (
          <button
            type="button"
            className="btn ghost sm"
            disabled={action.busy}
            aria-label={`Reset the password of ${u.name}`}
            onClick={() => ask('reset', u)}
          >
            Reset password
          </button>
        )}
        {u.active ? (
          <button type="button" className="btn ghost sm" aria-label={`Deactivate ${u.name}`} onClick={() => ask('deactivate', u)}>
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
      <PageHead
        title="Users"
        sub="Everyone who can sign in. Engineers see only the projects assigned to them. Admin accounts are created and reset on the server."
      />
      <div className="stack">
        {issued && <IssuedPassword key={issued.password} issued={issued} onDone={() => setIssued(null)} />}
        {usableAdmins(data).length === 1 && (
          <Notice tone="warning" title="Only one Admin can sign in">
            If that person is away or loses their password, nobody can manage users and projects. A second Admin is created with a command
            on the server.
          </Notice>
        )}
        {action.error && !asking && <Notice tone="error">{action.error}</Notice>}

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
                    {status(u)}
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
                  <td>{status(u)}</td>
                  <td>{u.lastLoginAt ? formatTimestamp(u.lastLoginAt) : <span className="muted">Never</span>}</td>
                  <td className="actions-cell">{rowActions(u)}</td>
                </tr>
              ))}
            </DataTable>
          )}
        </Card>
      </div>

      {editing && <EditEngineer user={editing} save={saveEdit} onClose={() => setEditing(null)} />}

      <Dialog
        open={Boolean(asking)}
        role="alertdialog"
        onClose={() => setAsking(null)}
        title={asking ? CONFIRM[asking.what].title(asking.user.name) : ''}
        description={asking ? CONFIRM[asking.what].text : ''}
        actions={
          <>
            <button type="button" className="btn ghost sm" onClick={() => setAsking(null)} data-autofocus>
              Cancel
            </button>
            <button type="button" className="btn sm" disabled={action.busy} onClick={confirm}>
              {asking ? CONFIRM[asking.what].button : ''}
            </button>
          </>
        }
      >
        {action.error && asking && <Notice tone="error">{action.error}</Notice>}
      </Dialog>
    </>
  );
}
