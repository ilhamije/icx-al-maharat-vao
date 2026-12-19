"use client";

import { useEffect, useState } from "react";
import { NoAccess } from "@/components/ErrorPage";
import { MessengerSwitch } from "@/components/MessengerSwitch";
import { UserDialog } from "@/components/UserDialog";
import { apiFetch } from "@/lib/api";
import type { AdminUser } from "@/lib/admin";
import { useAuth } from "@/lib/auth";
import { useI18n } from "@/lib/i18n/provider";

export default function AdminPage() {
  const { t } = useI18n();
  const { me } = useAuth();
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [dialog, setDialog] = useState<{ mode: "create" } | { mode: "edit"; user: AdminUser } | null>(null);
  const allowed = me?.capabilities.includes("manage_users");

  useEffect(() => {
    if (!allowed) return;
    apiFetch("/admin/users")
      .then(async (r) => (r.ok ? setUsers((await r.json()) as AdminUser[]) : setFailed(true)))
      .catch(() => setFailed(true));
  }, [allowed]);

  function saved(u: AdminUser) {
    setUsers((list) => {
      const rest = (list ?? []).filter((x) => x.id !== u.id);
      return [...rest, u].sort((a, b) => a.email.localeCompare(b.email));
    });
    setDialog(null);
  }

  if (!allowed) return <NoAccess />;
  return (
    <>
      <div className="page-head">
        <h1>{t.admin.title}</h1>
        <button className="btn" type="button" onClick={() => setDialog({ mode: "create" })}>
          {t.admin.add}
        </button>
      </div>
      {failed && <p className="error">{t.admin.failed}</p>}
      {users && users.length === 0 && <p className="muted">{t.admin.empty}</p>}
      {users && users.length > 0 && (
        <div className="card table-wrap">
          <table className="ad-users">
            <thead>
              <tr>
                <th>{t.admin.name}</th>
                <th>{t.admin.email}</th>
                <th>{t.admin.role}</th>
                <th>{t.admin.status}</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>
                    {u.full_name}
                    {u.id === me?.id && <span className="badge">{t.admin.you}</span>}
                  </td>
                  <td dir="ltr" style={{ textAlign: "start" }}>
                    {u.email}
                  </td>
                  <td>{t.roles[u.role]}</td>
                  <td>{u.is_active ? t.admin.active : <span className="error">{t.admin.inactive}</span>}</td>
                  <td>
                    <button className="btn-quiet" type="button" onClick={() => setDialog({ mode: "edit", user: u })}>
                      {t.admin.edit}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {me?.capabilities.includes("switch_messenger") && <MessengerSwitch />}
      {dialog && (
        <UserDialog
          key={dialog.mode === "edit" ? dialog.user.id : "new"}
          mode={dialog.mode}
          user={dialog.mode === "edit" ? dialog.user : undefined}
          isSelf={dialog.mode === "edit" && dialog.user.id === me?.id}
          onClose={() => setDialog(null)}
          onSaved={saved}
        />
      )}
    </>
  );
}
