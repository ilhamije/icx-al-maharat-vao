"""Records deleted in the source stay in the mirror, flagged (x_source_deleted_at). The record rules in
security/hide_deleted.xml keep them out of the viewers' lists and forms; this file covers the figures that Odoo computes
WITHOUT record rules (internal searches with bypass_access=True, or plain SQL), so a viewer's totals match what the viewer
can see:
  * the customer / vendor balance on a contact (res.partner credit/debit, and searching on them),
  * the journal cards of the Accounting dashboard: sale/purchase draft / waiting / late figures and bar graph, and the
    bank/cash card's outstanding and direct payments,
  * Invoice Analysis, a database view: there flagged lines are left out for EVERYONE (it is a summary report, like the
    Virtual Office figures, which leave them out too).
Only users in vo_core.group_hide_source_deleted are affected by the first two; the admin and the sync's user are not.
Left as they are (cosmetic or not synced): a journal whose entries are ALL flagged shows real zero figures instead of
Odoo's sample data; a to-do on a flagged entry stays on the cards until the to-do sync removes it; bank statement lines
(not copied by the sync); the cards' warning counts (gaps in numbering, entries not hashed), which still count flagged
entries; for a payment in a foreign currency the bank card's amount comes from Odoo's currency conversion, not proven
by a test (the tests use the company currency only)."""

from odoo import api, models
from odoo.fields import Domain
from odoo.tools import SQL

HIDE_GROUP = "vo_core.group_hide_source_deleted"
CTX_KEY = "vo_hide_source_deleted"  # set only around the computations below, and only for members of HIDE_GROUP


def _hides(env):
    return env.user.has_group(HIDE_GROUP)


def _hiding(records):
    """`records` with the marker that makes account.move / account.move.line searches leave flagged rows out."""
    return records.with_context(**{CTX_KEY: True}) if _hides(records.env) else records


class AccountMove(models.Model):
    _inherit = "account.move"

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, **kwargs):
        if self.env.context.get(CTX_KEY):
            domain = Domain(domain) & Domain("x_source_deleted_at", "=", False)
        return super()._search(domain, offset=offset, limit=limit, order=order, **kwargs)


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    @api.model
    def _search(self, domain, offset=0, limit=None, order=None, **kwargs):
        if self.env.context.get(CTX_KEY):
            # a line goes with its entry: a light run may flag the entry one run before its lines
            domain = (Domain(domain) & Domain("x_source_deleted_at", "=", False)
                      & Domain("move_id.x_source_deleted_at", "=", False))
        return super()._search(domain, offset=offset, limit=limit, order=order, **kwargs)


class ResPartner(models.Model):
    _inherit = "res.partner"

    @api.depends_context("company")  # as in Odoo's own method
    def _credit_debit_get(self):
        if _hides(self.env) and not self.env.context.get(CTX_KEY):
            return super(ResPartner, _hiding(self))._credit_debit_get()
        return super()._credit_debit_get()

    def _asset_difference_search(self, account_type, operator, operand):
        """Searching contacts on Total Receivable / Payable. Odoo 19 does it in plain SQL (account/models/partner.py,
        same method): for a viewer the same query runs with flagged lines and entries left out."""
        if not _hides(self.env):
            return super()._asset_difference_search(account_type, operator, operand)
        if operator not in ("<", "=", ">", ">=", "<="):  # the same guards as Odoo's
            return []
        if not isinstance(operand, (float, int)):
            return []
        sign = -1 if account_type == "liability_payable" else 1
        self.env.cr.execute(f"""
            SELECT aml.partner_id
              FROM res_partner partner
         LEFT JOIN account_move_line aml ON aml.partner_id = partner.id
              JOIN account_move move ON move.id = aml.move_id
              JOIN res_company line_company ON line_company.id = aml.company_id
        RIGHT JOIN account_account acc ON aml.account_id = acc.id
             WHERE acc.account_type = %s
               AND acc.active
               AND SPLIT_PART(line_company.parent_path, '/', 1)::int = %s
               AND move.state = 'posted'
               AND aml.x_source_deleted_at IS NULL
               AND move.x_source_deleted_at IS NULL
          GROUP BY aml.partner_id
            HAVING %s * COALESCE(SUM(aml.amount_residual), 0) {operator} %s""",
            (account_type, self.env.company.root_id.id, sign, operand))
        res = self.env.cr.fetchall()
        if not res:
            return [("id", "=", "0")]
        return [("id", "in", [r[0] for r in res])]


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def _kanban_dashboard(self):
        if _hides(self.env) and not self.env.context.get(CTX_KEY):
            return super(AccountJournal, _hiding(self))._kanban_dashboard()
        return super()._kanban_dashboard()

    @api.depends("current_statement_balance")  # as in Odoo's own method
    def _kanban_dashboard_graph(self):
        if _hides(self.env) and not self.env.context.get(CTX_KEY):
            return super(AccountJournal, _hiding(self))._kanban_dashboard_graph()
        return super()._kanban_dashboard_graph()

    def _get_sale_purchase_graph_data(self):
        """Odoo sums open invoices per due week in plain SQL straight on account_move (no search, no rules). For a viewer,
        the flagged invoices' amounts are taken back out of each bar, with the same filters and week limits."""
        result = super()._get_sale_purchase_graph_data()
        if not _hides(self.env):
            return result
        flagged = self._flagged_open_invoices_by_week()
        for journal in self:
            amounts = flagged.get(journal.id)
            if not amounts or journal.id not in result:
                continue
            bars = result[journal.id][0]
            if bars.get("is_sample_data"):  # no real invoice at all in this journal: nothing of ours is drawn
                continue
            sign = 1 if journal.type == "sale" else -1
            currency = journal.currency_id or journal.company_id.sudo().currency_id
            for bar, amount in zip(bars["values"], amounts):
                bar["value"] = currency.round(bar["value"] - sign * amount)
        return result

    def _flagged_open_invoices_by_week(self):
        # the same week limits as account.journal._get_sale_purchase_graph_data (Odoo 19), recomputed here
        from datetime import timedelta

        from babel.dates import format_datetime  # the same function Odoo's dashboard uses, not odoo.tools.misc's

        from odoo import fields
        from odoo.tools.misc import get_lang

        today = fields.Date.today()
        day_of_week = int(format_datetime(today, "e", locale=get_lang(self.env).code))
        first = today + timedelta(days=-day_of_week + 1)
        starts = [first + timedelta(days=d) for d in (-7, 0, 7, 14, 21)]
        rows = self.env.execute_query(SQL(
            """
            SELECT move.journal_id,
                   COALESCE(SUM(move.amount_residual_signed) FILTER (WHERE invoice_date_due < %(s1)s), 0),
                   COALESCE(SUM(move.amount_residual_signed) FILTER (WHERE invoice_date_due >= %(s1)s AND invoice_date_due < %(s2)s), 0),
                   COALESCE(SUM(move.amount_residual_signed) FILTER (WHERE invoice_date_due >= %(s2)s AND invoice_date_due < %(s3)s), 0),
                   COALESCE(SUM(move.amount_residual_signed) FILTER (WHERE invoice_date_due >= %(s3)s AND invoice_date_due < %(s4)s), 0),
                   COALESCE(SUM(move.amount_residual_signed) FILTER (WHERE invoice_date_due >= %(s4)s AND invoice_date_due < %(s5)s), 0),
                   COALESCE(SUM(move.amount_residual_signed) FILTER (WHERE invoice_date_due >= %(s5)s), 0)
              FROM account_move move
             WHERE move.journal_id = ANY(%(journal_ids)s)
               AND move.x_source_deleted_at IS NOT NULL
               AND move.state = 'posted'
               AND move.payment_state IN ('not_paid', 'partial')
               AND move.move_type IN %(invoice_types)s
               AND move.company_id = ANY(%(company_ids)s)
          GROUP BY move.journal_id
            """,
            invoice_types=tuple(self.env["account.move"].get_invoice_types(True)),
            journal_ids=self.ids,
            company_ids=self.env.companies.ids,
            s1=starts[0], s2=starts[1], s3=starts[2], s4=starts[3], s5=starts[4],
        ))
        return {r[0]: list(r[1:]) for r in rows}


    # Bank and cash cards: Odoo 19 reads the payments in plain SQL (account/models/account_journal_dashboard.py, same
    # methods). For a viewer the same queries run with flagged payments, and payments whose entry is flagged, left out.
    def _get_direct_bank_payments(self):
        if not _hides(self.env):
            return super()._get_direct_bank_payments()
        return self._payments_by_journal(SQL("""
              JOIN account_journal journal ON move.journal_id = journal.id
             WHERE payment.is_matched IS TRUE
               AND payment.outstanding_account_id = journal.default_account_id"""),
            SQL("move.company_id, move.journal_id, move.currency_id"), move_side=True)

    def _get_journal_dashboard_outstanding_payments(self):
        if not _hides(self.env):
            return super()._get_journal_dashboard_outstanding_payments()
        return self._payments_by_journal(SQL("WHERE payment.is_matched IS NOT TRUE"),
                                         SQL("payment.company_id, payment.journal_id, payment.currency_id"), move_side=False)

    def _payments_by_journal(self, where, group_by, move_side):
        side = "move" if move_side else "payment"
        rows = self.env.execute_query_dict(SQL(
            """
            SELECT %(side)s.journal_id AS journal_id,
                   %(side)s.company_id AS company_id,
                   %(side)s.currency_id AS currency,
                   SUM(CASE WHEN payment.payment_type = 'outbound' THEN -payment.amount ELSE payment.amount END) AS amount_total,
                   SUM(amount_company_currency_signed) AS amount_total_company
              FROM account_payment payment
              JOIN account_move move ON move.origin_payment_id = payment.id
            %(where)s
               AND move.state = 'posted'
               AND payment.journal_id = ANY(%(journal_ids)s)
               AND payment.company_id = ANY(%(company_ids)s)
               AND payment.x_source_deleted_at IS NULL
               AND move.x_source_deleted_at IS NULL
          GROUP BY %(group_by)s
            """,
            side=SQL.identifier(side), where=where, group_by=group_by,
            journal_ids=self.ids, company_ids=self.env.companies.ids,
        ))
        by_journal = {}
        for row in rows:
            by_journal.setdefault(row["journal_id"], []).append(row)
        result = {}
        for journal in self:
            # as in Odoo: the user may read the journal but not its company
            currency = (journal.currency_id or journal.company_id.sudo().currency_id).with_env(self.env)
            result[journal.id] = self._count_results_and_sum_amounts(by_journal.get(journal.id, []), currency)
        return result


class AccountInvoiceReport(models.Model):
    _inherit = "account.invoice.report"

    @api.model
    def _where(self):
        return SQL("%s AND line.x_source_deleted_at IS NULL AND move.x_source_deleted_at IS NULL", super()._where())
