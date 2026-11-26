"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import { ROLES, adminErrorMessage, type AdminUser, type RoleKey } from "@/lib/admin";
import { useI18n } from "@/lib/i18n/provider";

type Props = {
  mode: "create" | "edit";
  user?: AdminUser;
  isSelf?: boolean;
  onClose: () => void;
  onSaved: (u: AdminUser) => void;
};

export function UserDialog({ mode, user, isSelf, onClose, onSaved }: Props) {
  const { t } = useI18n();
  const ref = useRef<HTMLDialogElement>(null);
  const [email, setEmail] = useState(user?.email ?? "");
  const [name, setName] = useState(user?.full_name ?? "");
  const [role, setRole] = useState<RoleKey>(user?.role ?? "management");
  const [language, setLanguage] = useState<"ar" | "en">(user?.language ?? "ar");
  const [active, setActive] = useState(user?.is_active ?? true);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    ref.current?.showModal(); // gives focus handling, Escape to close and a backdrop for free
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const create = mode === "create";
      const body = create
        ? { email: email.trim(), full_name: name.trim(), password, role, language }
        : {
            full_name: name.trim(),
            language,
            ...(isSelf ? {} : { role, is_active: active }),
            ...(password ? { new_password: password } : {}),
          };
      const res = await apiFetch(create ? "/admin/users" : `/admin/users/${user!.id}`, {
        method: create ? "POST" : "PATCH",
        body: JSON.stringify(body),
      });
      if (res.ok) {
        onSaved((await res.json()) as AdminUser);
        return;
      }
      const detail = (await res.json().catch(() => ({}))).detail;
      setError(adminErrorMessage(res.status, detail, t.admin.errors));
    } catch {
      setError(t.admin.errors.generic);
    }
    setBusy(false);
  }

  return (
    <dialog ref={ref} className="dialog" onClose={onClose} aria-labelledby="user-dialog-title">
      <form onSubmit={submit}>
        <h2 id="user-dialog-title">{mode === "create" ? t.admin.addTitle : t.admin.editTitle}</h2>

        <label className="field">
          <span>{t.admin.email}</span>
          <input type="email" required readOnly={mode === "edit"} value={email} onChange={(e) => setEmail(e.target.value)} dir="ltr" autoComplete="off" />
        </label>
        <label className="field">
          <span>{t.admin.name}</span>
          <input required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span>{t.admin.role}</span>
          <select value={role} disabled={isSelf} onChange={(e) => setRole(e.target.value as RoleKey)}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {t.roles[r]}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>{t.admin.language}</span>
          <select value={language} onChange={(e) => setLanguage(e.target.value as "ar" | "en")}>
            <option value="ar">{t.languageName.ar}</option>
            <option value="en">{t.languageName.en}</option>
          </select>
        </label>
        {mode === "edit" && (
          <label className="check">
            <input type="checkbox" checked={active} disabled={isSelf} onChange={(e) => setActive(e.target.checked)} />
            <span>{t.admin.activeLabel}</span>
          </label>
        )}
        {isSelf && <p className="muted">{t.admin.selfNote}</p>}
        <label className="field">
          <span>{mode === "create" ? t.admin.password : t.admin.newPassword}</span>
          <input
            type="password"
            autoComplete="new-password"
            required={mode === "create"}
            minLength={password ? 12 : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            dir="ltr"
          />
        </label>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="dialog-actions">
          <button className="btn" type="submit" disabled={busy}>
            {busy ? t.admin.saving : t.admin.save}
          </button>
          <button className="btn-quiet" type="button" onClick={() => ref.current?.close()}>
            {t.admin.cancel}
          </button>
        </div>
      </form>
    </dialog>
  );
}
