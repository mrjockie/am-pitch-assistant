"use client";

import { useEffect, useState } from "react";
import { RoleGate, useAuth } from "@/components/auth";
import { Badge, Button, Card, ErrorNote, Input, Label, Modal, PageHeader, Select } from "@/components/ui";
import { api, formatDate, type Role, type User } from "@/lib/api";

const ROLE_LABEL: Record<Role, string> = { admin: "Admin / Product team", am: "Account Manager", manager: "Manager / Viewer" };

export default function UsersPage() {
  return (
    <RoleGate roles={["admin"]}>
      <Users />
    </RoleGate>
  );
}

function Users() {
  const { user: me } = useAuth();
  const [users, setUsers] = useState<User[]>([]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const load = () => api.users().then(setUsers).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  async function update(u: User, body: Parameters<typeof api.updateUser>[1]) {
    setError(null);
    try {
      await api.updateUser(u.id, body);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Update failed");
    }
  }

  return (
    <>
      <PageHeader title="Users" subtitle="Accounts are created by an admin. Roles control access: admins manage toolkits; AMs build pitches; managers view pipelines." action={<Button onClick={() => setOpen(true)}>Add user</Button>} />
      <ErrorNote error={error} />
      <Card className="overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase tracking-wider text-slate-500">
            <tr>
              <th className="px-4 py-2.5">Name</th>
              <th className="px-4 py-2.5">Email</th>
              <th className="px-4 py-2.5">Role</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5">Created</th>
              <th className="px-4 py-2.5" />
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.map((u) => (
              <tr key={u.id}>
                <td className="px-4 py-2.5 font-medium">{u.name}</td>
                <td className="px-4 py-2.5 text-slate-600">{u.email}</td>
                <td className="px-4 py-2.5">
                  <Select value={u.role} disabled={u.id === me.id} onChange={(e) => update(u, { role: e.target.value as Role })} className="py-1">
                    {(Object.keys(ROLE_LABEL) as Role[]).map((r) => (
                      <option key={r} value={r}>
                        {ROLE_LABEL[r]}
                      </option>
                    ))}
                  </Select>
                </td>
                <td className="px-4 py-2.5">{u.active ? <Badge tone="green">Active</Badge> : <Badge>Inactive</Badge>}</td>
                <td className="px-4 py-2.5 text-slate-600">{formatDate(u.created_at)}</td>
                <td className="space-x-1 whitespace-nowrap px-4 py-2.5 text-right">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      const pw = prompt(`New password for ${u.email} (min. 8 characters):`);
                      if (pw) update(u, { password: pw });
                    }}
                  >
                    Reset password
                  </Button>
                  {u.id !== me.id && (
                    <Button size="sm" variant="ghost" onClick={() => update(u, { active: !u.active })}>
                      {u.active ? "Deactivate" : "Activate"}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <NewUserModal open={open} onClose={() => setOpen(false)} onDone={() => { setOpen(false); load(); }} />
    </>
  );
}

function NewUserModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [form, setForm] = useState({ email: "", name: "", password: "", role: "am" as Role });
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  return (
    <Modal open={open} onClose={onClose} title="Add user">
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setLoading(true);
          setError(null);
          try {
            await api.createUser(form);
            setForm({ email: "", name: "", password: "", role: "am" });
            onDone();
          } catch (err) {
            setError(err instanceof Error ? err.message : "Could not create user");
          } finally {
            setLoading(false);
          }
        }}
      >
        <div>
          <Label>Name</Label>
          <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
        </div>
        <div>
          <Label>Email</Label>
          <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
        </div>
        <div>
          <Label hint="(min. 8 characters)">Initial password</Label>
          <Input type="text" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} minLength={8} required />
        </div>
        <div>
          <Label>Role</Label>
          <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })} className="w-full">
            {(Object.keys(ROLE_LABEL) as Role[]).map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </Select>
        </div>
        <ErrorNote error={error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={loading}>
            Create user
          </Button>
        </div>
      </form>
    </Modal>
  );
}
