"""The one door through which the sync worker writes synced records into the mirror.

Rows arrive with every reference already translated to LOCAL ids (the worker owns the id map).
Proven on a local Odoo 19 Community (see tests/test_importer.py and the notes in
plans/sync-design.md in the client folder):
  * account.move + lines are created in draft with context flags that stop Odoo adding or recomputing lines,
  * the original number and posted state are then set with SQL, because the normal posting path generates a
    new sequence number and runs the posting checks,
  * a move that changed in the source is put back to draft by SQL, updated, and re-finalised.
Nothing here is reachable by an ordinary user: the worker's technical user is the only caller.
"""

import logging

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

SYNC_CTX = {
    "check_move_validity": False,  # the source is the truth: do not rebalance or reject
    "skip_invoice_sync": True,  # do not regenerate tax / payment-term lines
    "skip_account_move_synchronization": True,
    "tracking_disable": True,
    "mail_notrack": True,
    "mail_create_nolog": True,
    "mail_auto_subscribe_no_notify": True,
}

# Stored COMPUTED fields that are copied from the source instead of trusting Odoo's own recompute.
# Why: in Odoo 19 amount_residual comes from tax_totals, which needs every product line's price_unit, quantity
# and taxes; and creating a reconciliation makes Odoo recompute residuals. The source is the truth, so the
# importer writes these values with SQL after every import and `restore_stored` can reapply them later.
# Only names in these tuples ever reach the SQL (they are column names, never taken from a row).
STORED_COLUMNS = {
    "account.move": (
        "amount_untaxed", "amount_tax", "amount_total", "amount_residual", "amount_untaxed_signed",
        "amount_tax_signed", "amount_total_signed", "amount_residual_signed", "payment_state",
    ),
    "account.move.line": ("amount_residual", "amount_residual_currency", "reconciled"),
}
_TABLES = {"account.move": "account_move", "account.move.line": "account_move_line"}

# Standard data that exists in the mirror from Odoo's own install (currencies, countries): a record from the source is
# matched on this natural key and ADOPTED (it gets the source id) instead of being created a second time.
NATURAL_KEYS = {"res.currency": "name", "res.country": "code"}

# The columns of account_payment that a payment row may set. Odoo 19 keeps a payment as its own record that points at its entry
# (move_id), and the entry is already in the mirror through the moves pass. Creating a payment through the ORM would try to build
# a second entry (and fails on the mirror's incomplete journal setup), so the row goes in with SQL, like the number and state of a
# move. Only names in this tuple ever reach the SQL; they are never taken from a row.
PAYMENT_COLUMNS = (
    "name", "state", "payment_type", "partner_type", "memo", "payment_reference", "date", "amount", "amount_company_currency_signed",
    "is_reconciled", "is_matched", "is_sent",
    "journal_id", "partner_id", "currency_id", "outstanding_account_id", "destination_account_id", "move_id",
    "paired_internal_transfer_payment_id",
)
PAYMENT_REQUIRED = ("journal_id", "state", "payment_type", "partner_type", "date")

# Keys of a row that the importer handles itself; everything else in "values" is written as a field.
_META = ("x_source_id", "x_source_write_date", "x_sync_batch_id", "x_source_extra", "x_source_deleted_at")


def _second(value):
    """Datetime or string to a datetime without microseconds (the mirror keeps second precision)."""
    if not value:
        return None
    if isinstance(value, str):
        # the source returns "2026-11-26 07:55:37.474108"; Odoo's own parser refuses the fraction
        value = value.strip()[:19]
    dt = fields.Datetime.to_datetime(value)
    return dt.replace(microsecond=0) if dt else None


class VoImporter(models.AbstractModel):
    _name = "vo.importer"
    _description = "Import records from the source into the mirror"

    @api.model
    def ping(self):
        return "vo_core ok"

    # ------------------------------------------------------------------ helpers
    def _find(self, model, source_id):
        recs = self.env[model].with_context(active_test=False).search([("x_source_id", "=", source_id)])
        if len(recs) > 1:
            raise UserError(f"{model}: source id {source_id} exists {len(recs)} times in the mirror")
        return recs

    def _find_row(self, model, row):
        rec = self._find(model, row["source_id"])
        key = NATURAL_KEYS.get(model)
        if not rec and key and row["values"].get(key):
            rec = self.env[model].with_context(active_test=False).search([(key, "=", row["values"][key])], limit=1)
        return rec

    def _same_version(self, rec, row):
        if row.get("force"):  # the worker resends a record whose references were not resolvable the first time
            return False
        if rec and rec.x_source_deleted_at:  # flagged, yet the source still has it: rewrite it so the flag is cleared
            return False
        return bool(rec) and _second(rec.x_source_write_date) == _second(row["source_write_date"])

    def _same_move(self, move, row):
        """A move is unchanged only if its header AND every line have the version the row carries: editing a line does
        not always touch the header's write date in the source."""
        if not self._same_version(move, row):
            return False
        if any(l.x_source_deleted_at for l in move.line_ids):  # a flagged line that the source still has
            return False
        mine = {l.x_source_id: _second(l.x_source_write_date) for l in move.line_ids}
        theirs = {l["source_id"]: _second(l["source_write_date"]) for l in row.get("lines", [])}
        return mine == theirs

    def _typed_values(self, model, values):
        """The row's values with date and datetime strings turned into real dates. Why: the source prints dates as text,
        and Odoo's "will this field change?" test compares the stored date OBJECT with the value written, so the same
        date as text always counts as a change. On a reconciled move line Odoo then breaks the reconciliation
        (account_move_line.write, protected 'reconciliation' fields): every light run that resent a reconciled line
        dropped its reconciliations (2026-12-14, mirror 19135 against 19257 in the source)."""
        Model = self.env[model]
        out = dict(values)
        for key, value in values.items():
            field = Model._fields.get(key)
            if field is None or not isinstance(value, str) or not value:
                continue
            if field.type == "date":
                out[key] = fields.Date.to_date(value.strip()[:10])
            elif field.type == "datetime":
                out[key] = _second(value)
        return out

    def _meta_values(self, row, batch_id):
        return {
            "x_source_id": row["source_id"],
            "x_source_write_date": _second(row["source_write_date"]),
            "x_sync_batch_id": batch_id,
            "x_source_extra": row.get("extra") or False,
            "x_source_deleted_at": False,  # a record that comes back from the source is not deleted
        }

    @staticmethod
    def _check_row(row):
        for key in ("source_id", "source_write_date", "values"):
            if key not in row:
                raise UserError(f"Row without '{key}': {row!r}")
        bad = [k for k in row["values"] if k in _META]
        if bad:
            raise UserError(f"Row values may not set {bad}")

    # ------------------------------------------------------------------ simple models
    @api.model
    def import_records(self, model, rows, batch_id):
        """Upsert plain records (partners, accounts, journals, taxes, reconciliations...).
        Returns [{"source_id", "local_id", "action"}], action = created | updated | skipped."""
        if model in ("account.move", "account.move.line"):
            raise UserError("Moves go through import_moves")
        out = []
        Model = self.env[model].with_context(**SYNC_CTX)
        for row in rows:
            self._check_row(row)
            rec = self._find_row(model, row)
            if self._same_version(rec, row):
                out.append({"source_id": row["source_id"], "local_id": rec.id, "action": "skipped"})
                continue
            vals = dict(row["values"], **self._meta_values(row, batch_id))
            real_code = None
            if model == "account.account" and vals.get("code"):
                clash = Model.with_context(active_test=False).search(
                    [("code", "=", vals["code"]), ("id", "!=", rec.id if rec else 0)], limit=1
                )
                if clash:
                    # The source lets an archived account keep a code that an active one now uses (101002 on
                    # 2026-12-12); Odoo here refuses duplicates. Save under a placeholder, then set the real code by SQL.
                    real_code = vals["code"]
                    vals["code"] = f"SRC{row['source_id']}"
            if rec:
                rec.with_context(**SYNC_CTX).write(vals)
                action = "updated"
            else:
                rec = Model.create(vals)
                action = "created"
            if real_code:
                self.env.flush_all()
                self.env.cr.execute(
                    "UPDATE account_account SET code_store = jsonb_build_object(%s::text, %s::text) WHERE id=%s",
                    (str(self.env.company.id), real_code, rec.id),
                )
                self.env.invalidate_all()
            out.append({"source_id": row["source_id"], "local_id": rec.id, "action": action})
        return out

    # ------------------------------------------------------------------ to-dos
    @api.model
    def import_activities(self, rows, batch_id):
        """Upsert to-dos (mail.activity).

        row = {source_id, source_write_date, values: {summary, note, date_deadline, res_model, res_id},
               user_login, user_name, type_name, ref}
        `res_id` is a LOCAL id for a record the mirror holds. For any other record `ref` = {model, id, name} names the source
        record and the to-do is attached to a reference record (vo.source.record) made for it.
        The assignee is matched by LOGIN to one of the mirror's own users; nobody else is ever created here. A to-do whose assignee
        has no mirror user, whose record or model is missing, or that Odoo refuses (the assignee may not read the record) is
        skipped, not an error: the next full run tries it again. Nothing is sent: no email, no inbox message, no pop-up."""
        out = []
        ctx = dict(SYNC_CTX, mail_activity_quick_update=True, vo_sync_import=True)
        Activity = self.env["mail.activity"].sudo().with_context(**ctx)
        for row in rows:
            self._check_row(row)
            vals = row["values"]
            rec = self._find("mail.activity", row["source_id"])
            if self._same_version(rec, row):
                out.append({"source_id": row["source_id"], "local_id": rec.id, "action": "skipped"})
                continue
            user = self._mirror_user(row.get("user_login"))
            if user and row.get("ref"):
                target = self._source_record(row["ref"])
                model = self.env["ir.model"].sudo().search([("model", "=", "vo.source.record")], limit=1)
            else:
                model = self.env["ir.model"].sudo().search([("model", "=", vals.get("res_model"))], limit=1)
                target = self.env[vals["res_model"]].sudo().browse(vals["res_id"]).exists() if model and vals.get("res_id") else None
            if not user or not model or not target:
                if rec:
                    rec.with_context(**ctx).unlink()  # the assignee or the record is no longer there: do not leave an old to-do behind
                    self._prune_source_records()
                out.append({"source_id": row["source_id"], "local_id": None, "action": "skipped"})
                continue
            write = {
                "summary": vals.get("summary") or False,
                "note": vals.get("note") or False,
                "date_deadline": vals.get("date_deadline") or fields.Date.today(),
                "user_id": user.id,
                "activity_type_id": self._activity_type(row.get("type_name")).id,
                **self._meta_values(row, batch_id),
            }
            try:
                with self.env.cr.savepoint():
                    if rec:
                        rec.with_context(**ctx).write(write)
                        action = "updated"
                    else:
                        rec = Activity.create(dict(write, res_model_id=model.id, res_id=target.id))
                        action = "created"
            except (UserError, AccessError) as exc:
                _logger.info("to-do %s not copied: %s", row["source_id"], exc)
                out.append({"source_id": row["source_id"], "local_id": None, "action": "skipped"})
                continue
            out.append({"source_id": row["source_id"], "local_id": rec.id, "action": action})
        return out

    @api.model
    def _source_record(self, ref):
        """The reference record for a source record the mirror does not hold; made on first use, renamed when the name changes."""
        Ref = self.env["vo.source.record"].sudo()
        found = Ref.search([("source_model", "=", ref["model"]), ("source_res_id", "=", int(ref["id"]))], limit=1)
        name = (ref.get("name") or f"{ref['model']},{ref['id']}")[:250]
        if not found:
            return Ref.create({"name": name, "source_model": ref["model"], "source_res_id": int(ref["id"])})
        if found.name != name:
            found.name = name
        return found

    @api.model
    def _prune_source_records(self):
        """Reference records nobody has a to-do on any more."""
        Ref = self.env["vo.source.record"].sudo()
        Ref.search([]).filtered(lambda r: not r.activity_ids).unlink()

    @api.model
    def _mirror_user(self, login):
        """The internal, active mirror user with this login (case does not matter), or an empty recordset."""
        login = (login or "").strip()
        if not login:
            return self.env["res.users"]
        pattern = login.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return self.env["res.users"].sudo().search([("login", "=ilike", pattern), ("share", "=", False)], limit=1)

    @api.model
    def _activity_type(self, name):
        """The activity type with this name, else the standard To-Do (the summary carries the meaning)."""
        Type = self.env["mail.activity.type"].sudo().with_context(active_test=False)
        found = Type.search([("name", "=", name)], limit=1) if name else Type
        return found or self.env.ref("mail.mail_activity_data_todo")

    # ------------------------------------------------------------------ moves
    @api.model
    def import_moves(self, rows, batch_id):
        """Upsert account.move with its complete set of lines.

        row = {source_id, source_write_date, extra, values: {header fields},
               name, state, sequence_prefix, sequence_number,
               lines: [{source_id, source_write_date, extra, values: {line fields}}]}
        The line list is the complete set: a line that is in the mirror but not in the row was removed in the source."""
        out = []
        for row in rows:
            self._check_row(row)
            if row.get("state") not in ("draft", "posted", "cancel"):
                raise UserError(f"Move {row['source_id']}: unknown state {row.get('state')!r}")
            for line in row.get("lines", []):
                self._check_row(line)
            move = self._find("account.move", row["source_id"])
            if self._same_move(move, row):
                out.append(
                    {
                        "source_id": row["source_id"],
                        "local_id": move.id,
                        "action": "skipped",
                        "lines": [{"source_id": l.x_source_id, "local_id": l.id} for l in move.line_ids],
                    }
                )
                continue
            action = "updated" if move else "created"
            if move:
                self._unlock(move)
                move = self._update_move(move, row, batch_id)
            else:
                move = self._create_move(row, batch_id)
            self._finalise(move, row)
            out.append(
                {
                    "source_id": row["source_id"],
                    "local_id": move.id,
                    "action": action,
                    "lines": [{"source_id": l.x_source_id, "local_id": l.id} for l in move.line_ids],
                }
            )
        return out

    @api.model
    def import_payments(self, rows, batch_id):
        """Upsert account.payment records that point at entries already imported. row = {source_id, source_write_date, extra,
        values: {PAYMENT_COLUMNS...}}; references are LOCAL ids. The entry of the payment is not touched except for its link back
        to the payment (account_move.origin_payment_id)."""
        out = []
        cr = self.env.cr
        for row in rows:
            self._check_row(row)
            values = row.get("values") or {}
            unknown = [k for k in values if k not in PAYMENT_COLUMNS]
            if unknown:
                raise UserError(f"account.payment {row['source_id']}: columns not allowed: {unknown}")
            rec = self._find("account.payment", row["source_id"])
            if self._same_version(rec, row):
                out.append({"source_id": row["source_id"], "local_id": rec.id, "action": "skipped"})
                continue
            missing = [c for c in PAYMENT_REQUIRED if values.get(c) in (None, False, "")]
            if missing:
                raise UserError(f"account.payment {row['source_id']}: missing {missing}")
            self.env.flush_all()
            cols = [c for c in PAYMENT_COLUMNS if c in values]
            vals = [values[c] if values[c] is not False else None for c in cols]  # the source prints an empty reference as false
            if rec:
                cr.execute(
                    "UPDATE account_payment SET " + ", ".join(f"{c}=%s" for c in cols) + ", write_uid=%s, write_date=now() AT TIME ZONE 'UTC' WHERE id=%s",
                    vals + [self.env.uid, rec.id],
                )
                pid, action = rec.id, "updated"
            else:
                cr.execute(
                    "INSERT INTO account_payment (company_id, create_uid, write_uid, create_date, write_date, "
                    + ", ".join(cols) + ") VALUES (%s, %s, %s, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC', " + ", ".join(["%s"] * len(cols)) + ") RETURNING id",
                    [self.env.company.id, self.env.uid, self.env.uid] + vals,
                )
                pid, action = cr.fetchone()[0], "created"
            self.env.invalidate_all()
            self.env["account.payment"].browse(pid).with_context(**SYNC_CTX).write(self._meta_values(row, batch_id))
            if values.get("move_id"):
                cr.execute("UPDATE account_move SET origin_payment_id=%s WHERE id=%s", [pid, values["move_id"]])
                self.env.invalidate_all()
            out.append({"source_id": row["source_id"], "local_id": pid, "action": action})
        return out

    def _create_move(self, row, batch_id):
        vals = dict(self._typed_values("account.move", row["values"]), **self._meta_values(row, batch_id))
        vals["line_ids"] = [(0, 0, self._line_vals(l, batch_id)) for l in row.get("lines", [])]
        return self.env["account.move"].with_context(**SYNC_CTX).create(vals)

    def _line_vals(self, line, batch_id):
        return dict(self._typed_values("account.move.line", line["values"]), **self._meta_values(line, batch_id))

    def _update_move(self, move, row, batch_id):
        new_journal = row["values"].get("journal_id")
        if new_journal and new_journal != move.journal_id.id and move.posted_before:
            # Odoo refuses a journal change on a move that was posted once, unless its name is "/". The source did
            # exactly that (a journal edited after posting); _finalise puts the source's name and flag back by SQL.
            self.env.flush_all()
            self.env.cr.execute("UPDATE account_move SET name='/', posted_before=false WHERE id=%s", (move.id,))
            move.invalidate_recordset(["name", "posted_before"])
        ctx_move = move.with_context(**SYNC_CTX)
        ctx_move.write(dict(self._typed_values("account.move", row["values"]), **self._meta_values(row, batch_id)))
        existing = {l.x_source_id: l for l in move.line_ids}
        wanted = {l["source_id"]: l for l in row.get("lines", [])}
        commands = []
        for sid, line in existing.items():
            if sid not in wanted:
                commands.append((2, line.id, 0))
        for sid, line in wanted.items():
            if sid in existing:
                if not self._same_version(existing[sid], line):
                    commands.append((1, existing[sid].id, self._line_vals(line, batch_id)))
            else:
                commands.append((0, 0, self._line_vals(line, batch_id)))
        if commands:
            ctx_move.write({"line_ids": commands})
        return move

    def _unlock(self, move):
        """Back to draft with SQL so the ORM accepts the update (a posted entry is otherwise immutable)."""
        if move.state != "draft":
            self.env.flush_all()  # pending ORM writes must reach the database before our SQL, not after it
            self.env.cr.execute("UPDATE account_move SET state='draft' WHERE id=%s", (move.id,))
            self.env.cr.execute("UPDATE account_move_line SET parent_state='draft' WHERE move_id=%s", (move.id,))
            move.invalidate_recordset(["state"])
            move.line_ids.invalidate_recordset(["parent_state"])

    def _finalise(self, move, row):
        """Original state and number. SQL on purpose: action_post() would take a new sequence number."""
        state = row["state"]
        self.env.flush_all()  # pending ORM writes (computed parent_state...) first, or they overwrite the SQL below
        self.env.cr.execute(
            "UPDATE account_move SET state=%s, name=%s, sequence_prefix=%s, sequence_number=%s, "
            "posted_before=%s WHERE id=%s",
            (
                state,
                row.get("name") or "/",
                row.get("sequence_prefix"),
                row.get("sequence_number") or 0,
                state == "posted" or bool(row.get("posted_before")),
                move.id,
            ),
        )
        self.env.cr.execute("UPDATE account_move_line SET parent_state=%s WHERE move_id=%s", (state, move.id))
        self._write_stored("account.move", move.id, row.get("stored"))
        by_source = {l.x_source_id: l.id for l in move.line_ids}
        for line in row.get("lines", []):
            self._write_stored("account.move.line", by_source.get(line["source_id"]), line.get("stored"))
        self.env.invalidate_all()

    def _write_stored(self, model, local_id, stored):
        """Copy source-computed values straight into the columns (see STORED_COLUMNS)."""
        if not stored or not local_id:
            return
        allowed = STORED_COLUMNS[model]
        unknown = [k for k in stored if k not in allowed]
        if unknown:
            raise UserError(f"{model}: stored fields not allowed: {unknown}")
        cols = list(stored)
        self.env.cr.execute(
            f"UPDATE {_TABLES[model]} SET " + ", ".join(f"{c}=%s" for c in cols) + " WHERE id=%s",
            [stored[c] for c in cols] + [local_id],
        )

    @api.model
    def restore_stored(self, items):
        """Reapply source values after something made Odoo recompute them (for example a reconciliation import).
        items = [{"model": "account.move" | "account.move.line", "source_id": int, "stored": {...}}].
        Returns how many records were found."""
        found = 0
        self.env.flush_all()
        for item in items:
            if item["model"] not in STORED_COLUMNS:
                raise UserError(f"restore_stored: model {item['model']!r} not allowed")
            rec = self._find(item["model"], item["source_id"])
            if rec:
                self._write_stored(item["model"], rec.id, item["stored"])
                found += 1
        self.env.invalidate_all()
        return found

    # ------------------------------------------------------------------ deletions
    @api.model
    def mark_deleted(self, model, source_ids, when=None):
        """Soft delete: the record stays (audit trail), it is only flagged. Returns how many were flagged."""
        if model == "mail.activity":
            # a done or cancelled to-do must vanish: flagged but still open it would stay on people's lists
            todos = self.env[model].sudo().search([("x_source_id", "in", list(source_ids))])
            count = len(todos)
            todos.with_context(vo_sync_import=True).unlink()
            self._prune_source_records()
            return count
        when = _second(when) or fields.Datetime.now()
        recs = self.env[model].with_context(active_test=False).search(
            [("x_source_id", "in", list(source_ids)), ("x_source_deleted_at", "=", False)]
        )
        recs.write({"x_source_deleted_at": when})
        return len(recs)

    @api.model
    def versions(self, model, after_id, limit):
        """What the mirror holds per source id, for the nightly deletion and drift pass (worker side: app/sync/runner.py).
        Ordered by source id. `parent` is the source id of the move for a line. Read-only."""
        from .sync_mixin import PHASE1

        if model not in PHASE1 and model != "mail.activity":
            raise UserError(f"versions: model {model!r} is not a synced model")
        limit = max(1, min(int(limit), 20000))
        recs = self.env[model].with_context(active_test=False).search(
            [("x_source_id", ">", after_id)], order="x_source_id asc", limit=limit)
        parents = {}
        if model == "account.move.line":
            parents = {l.id: l.move_id.x_source_id or None for l in recs}
        return [
            {"source_id": r.x_source_id,
             "write_date": fields.Datetime.to_string(r.x_source_write_date) if r.x_source_write_date else "",
             "deleted": bool(r.x_source_deleted_at), "parent": parents.get(r.id)}
            for r in recs
        ]

    # ------------------------------------------------------------------ the proof (worker side: app/sync/proof.py)
    @api.model
    def proof_snapshot(self, level, models):
        """The same numbers the worker reads from the source, taken from the mirror: counts of synced, not soft-deleted
        records, and debit/credit of POSTED lines per source account (per month at level "full"), keyed by the SOURCE id
        of the account so the two sides compare without an id map. Read-only; plain SQL, no ledger line leaves Odoo."""
        if level not in ("light", "full"):
            raise UserError(f"proof_snapshot: unknown level {level!r}")
        from .sync_mixin import PHASE1

        counts = {}
        for model in models:
            if model not in PHASE1:
                raise UserError(f"proof_snapshot: model {model!r} is not a synced model")
            counts[model] = self.env[model].with_context(active_test=False).search_count(
                [("x_source_id", "!=", False), ("x_source_deleted_at", "=", False)])
        self.env.flush_all()
        cr = self.env.cr
        by_month = level == "full"
        month = ", to_char(l.date, 'YYYY-MM')" if by_month else ""
        cr.execute(
            f"""SELECT a.x_source_id{month}, COALESCE(SUM(l.debit), 0), COALESCE(SUM(l.credit), 0)
                  FROM account_move_line l
                  JOIN account_move m ON m.id = l.move_id
                  JOIN account_account a ON a.id = l.account_id
                 WHERE m.state = 'posted' AND m.x_source_id IS NOT NULL AND m.x_source_deleted_at IS NULL
                 GROUP BY a.x_source_id{month}"""  # noqa: S608 - `month` is a constant fragment chosen above
        )
        tb = {}
        for row in cr.fetchall():
            key = f"{row[0]}|{row[1] or 'none'}" if by_month else str(row[0])
            debit, credit = row[-2], row[-1]
            tb[key] = [float(debit), float(credit)]
        cr.execute(
            """SELECT payment_type, COALESCE(SUM(amount), 0) FROM account_payment
                WHERE state IN ('in_process', 'paid') AND x_source_id IS NOT NULL AND x_source_deleted_at IS NULL
                GROUP BY payment_type"""
        )
        payments = {row[0]: float(row[1]) for row in cr.fetchall()}
        residual = {}
        if by_month:
            cr.execute(
                """SELECT a.account_type, COALESCE(SUM(l.amount_residual), 0)
                     FROM account_move_line l
                     JOIN account_move m ON m.id = l.move_id
                     JOIN account_account a ON a.id = l.account_id
                    WHERE m.state = 'posted' AND m.x_source_id IS NOT NULL AND m.x_source_deleted_at IS NULL
                      AND a.account_type IN ('asset_receivable', 'liability_payable') AND NOT l.reconciled
                    GROUP BY a.account_type"""
            )
            residual = {row[0]: float(row[1]) for row in cr.fetchall()}
        return {"counts": counts, "tb": tb, "residual": residual, "payments": payments}
