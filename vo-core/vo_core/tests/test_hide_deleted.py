"""Viewers in the group "hide records deleted in the source" must not see flagged records in the mirror's Odoo screens.
Everyone else (the sync user, the admin) still sees them: the sync's deletion and drift passes depend on that.

Exception, decided 2026-12-17: Invoice Analysis is a summary report and leaves flagged lines and the lines of flagged entries
out for EVERYONE (viewer, plain Auditor, admin)."""
import json
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

WD1 = "2026-11-01 10:00:00.123456"
WD2 = "2026-11-02 10:00:00.000000"
HIDE = "vo_core.group_hide_source_deleted"


@tagged("post_install", "-at_install")
class TestHideDeleted(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        for i in range(5):  # filler records so local ids differ from the source ids used in the rows
            env["res.partner"].create({"name": f"filler {i}"})
        cls.imp = env["vo.importer"]
        cls.partner = env["res.partner"].create({"name": "Customer", "x_source_id": 6})
        A = env["account.account"]
        # a receivable account is reconcilable (Odoo 19 account.account._compute_reconcile); said here so the tests that
        # match lines do not depend on that default
        cls.recv = A.create({"code": "T12100", "name": "Receivable", "account_type": "asset_receivable", "reconcile": True})
        cls.income = A.create({"code": "T40000", "name": "Sales", "account_type": "income"})
        cls.bank = A.create({"code": "T10100", "name": "Bank", "account_type": "asset_cash"})
        J = env["account.journal"]
        cls.sale_j = J.create({"name": "Sales T", "code": "TSL", "type": "sale", "default_account_id": cls.income.id})
        cls.bank_j = J.create({"name": "Bank T", "code": "TBK", "type": "bank", "default_account_id": cls.bank.id})
        # vendor side (bills): used by the tests of sections B-D below
        cls.payable = A.create({"code": "T21100", "name": "Payable", "account_type": "liability_payable", "reconcile": True})
        cls.expense = A.create({"code": "T50000", "name": "Purchases", "account_type": "expense"})
        cls.purchase_j = J.create({"name": "Purchases T", "code": "TPU", "type": "purchase",
                                   "default_account_id": cls.expense.id})
        cls.vendor = env["res.partner"].create({"name": "Vendor", "x_source_id": 7})

        group_field = "group_ids" if "group_ids" in env["res.users"]._fields else "groups_id"  # renamed in Odoo 19
        auditor = env.ref("base.group_user") | env.ref("account.group_account_readonly")  # what make_viewer.py gives
        Users = env["res.users"].with_context(no_reset_password=True)
        cls.viewer = Users.create({"name": "Viewer", "login": "viewer@example.invalid",
                                   group_field: [(6, 0, (auditor | env.ref(HIDE)).ids)]})
        cls.plain_auditor = Users.create({"name": "Auditor", "login": "auditor@example.invalid",
                                          group_field: [(6, 0, auditor.ids)]})
        cls.admin = env.ref("base.user_admin")

    # ------------------------------------------------------------------ rows as the worker sends them
    def _invoice_row(self, source_id=1, name="INV/2026/00001", number=1, wd=WD1, lines=None):
        """A posted customer invoice of 230 (product lines 200 + 30, receivable 230), due today, open."""
        lines = lines or [
            (101, "product", 0.0, 200.0, self.income),
            (102, "payment_term", 230.0, 0.0, self.recv),
            (103, "product", 0.0, 30.0, self.income),
        ]
        total = sum(d for _sid, _dt, d, _c, _acc in lines)
        today = fields.Date.to_string(fields.Date.today())
        return {
            "source_id": source_id, "source_write_date": wd, "name": name, "state": "posted",
            "sequence_prefix": "INV/2026/", "sequence_number": number,
            "values": {"move_type": "out_invoice", "journal_id": self.sale_j.id, "partner_id": self.partner.id,
                       "date": "2026-11-01", "invoice_date": "2026-11-01", "invoice_date_due": today},
            # source-computed values, as the worker sends them (STORED_COLUMNS): open and unpaid
            "stored": {"amount_untaxed": total, "amount_total": total, "amount_residual": total,
                       "amount_untaxed_signed": total, "amount_total_signed": total, "amount_residual_signed": total,
                       "payment_state": "not_paid"},
            "lines": [
                dict({"source_id": sid, "source_write_date": WD1,
                      "values": dict({"name": f"line {sid}", "account_id": acc.id, "debit": d, "credit": c,
                                      "display_type": dt, "partner_id": self.partner.id},
                                     **({"date_maturity": today} if dt == "payment_term" else {}))},
                     **({"stored": {"amount_residual": d, "amount_residual_currency": d, "reconciled": False}}
                        if dt == "payment_term" else {}))
                for sid, dt, d, c, acc in lines
            ],
        }

    def _payment_entry_row(self, source_id=2, amount=230.0):
        """The bank entry of a customer payment (lines 201 bank, 202 receivable)."""
        return {
            "source_id": source_id, "source_write_date": WD1, "name": f"BNK1/2026/{source_id:05d}", "state": "posted",
            "sequence_prefix": "BNK1/2026/", "sequence_number": source_id,
            "values": {"move_type": "entry", "journal_id": self.bank_j.id, "date": "2026-11-05"},
            "lines": [
                {"source_id": source_id * 100 + 1, "source_write_date": WD1,
                 "values": {"name": "bank in", "account_id": self.bank.id, "debit": amount, "credit": 0.0}},
                {"source_id": source_id * 100 + 2, "source_write_date": WD1,
                 "values": {"name": "pay", "account_id": self.recv.id, "debit": 0.0, "credit": amount,
                            "partner_id": self.partner.id}},
            ],
        }

    def _payment_row(self, source_id, move_id, amount=230.0):
        return {"source_id": source_id, "source_write_date": WD1, "values": {
            "name": f"PBNK/2026/{source_id:04d}", "state": "paid", "payment_type": "inbound", "partner_type": "customer",
            "date": "2026-11-01", "amount": amount, "amount_company_currency_signed": amount, "memo": False,
            "payment_reference": False, "is_reconciled": False, "is_matched": False, "is_sent": False,
            "journal_id": self.bank_j.id, "partner_id": self.partner.id, "outstanding_account_id": self.bank.id,
            "destination_account_id": self.recv.id, "move_id": move_id}}

    def _books(self):
        """A posted invoice (source id 1, three lines) and its payment (source id 90), as the worker sends them."""
        move = self.env["account.move"].browse(self.imp.import_moves([self._invoice_row()], batch_id=1)[0]["local_id"])
        self.imp.import_payments([self._payment_row(90, move.id)], batch_id=1)
        return move

    # ------------------------------------------------------------------ what a user finds
    def _seen(self, user):
        """What `user` finds of the test invoice, its payment and its customer, screen by screen."""
        self.env.flush_all()
        env = self.env(user=user)
        return {
            "move": env["account.move"].search_count([("x_source_id", "=", 1)]),
            "lines": env["account.move.line"].search_count([("move_id.x_source_id", "=", 1)]),
            "payment": env["account.payment"].search_count([("x_source_id", "=", 90)]),
            "invoice_analysis": env["account.invoice.report"].search_count([("move_id.x_source_id", "=", 1)]),
            "partner": env["res.partner"].search_count([("x_source_id", "=", 6)]),
        }

    def _count(self, user, model, domain):
        self.env.flush_all()
        return self.env(user=user)[model].with_context(active_test=False).search_count(domain)

    def _lines_by_own_id(self, user):
        """Journal items of the invoice found by their OWN source ids: no path through move_id in the search."""
        return self._count(user, "account.move.line", [("x_source_id", "in", [101, 102, 103])])

    def _report_rows(self, user):
        """Invoice Analysis rows of the customer, searched on the report's own partner field (not through move_id)."""
        self.env.flush_all()
        return self.env(user=user)["account.invoice.report"].search_read(
            [("partner_id", "=", self.partner.id)], ["price_subtotal"])

    def _credit(self, user):
        """The customer's Total Receivable (res.partner.credit) as `user` reads it. Not stored: computed per read."""
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env(user=user)["res.partner"].browse(self.partner.id).credit

    def _sales_graph_total(self, user):
        """Sum of the bars of the Sales journal's dashboard graph (account.journal.kanban_dashboard_graph) as `user`
        reads it. The bars split open invoices by due date into buckets that together cover every date, so the sum is
        the total of open invoices whatever today's date is."""
        self.env.flush_all()
        self.env.invalidate_all()
        graph = json.loads(self.env(user=user)["account.journal"].browse(self.sale_j.id).kanban_dashboard_graph)
        self.assertFalse(graph[0]["is_sample_data"], "the graph showed sample data: no open invoice was found at all")
        return sum(bar["value"] for bar in graph[0]["values"])

    def _delete_in_source(self):
        # what a light run does; the lines can be flagged a run later, so they are left unflagged here on purpose
        self.imp.mark_deleted("account.move", [1])
        self.imp.mark_deleted("account.payment", [90])
        self.imp.mark_deleted("res.partner", [6])

    def _assert_hidden_from_the_viewer_only(self, model, source_id):
        """Before the flag both the viewer and the plain Auditor find the record; after it only the Auditor does."""
        domain = [("x_source_id", "=", source_id)]
        self.assertEqual(self._count(self.viewer, model, domain), 1, f"{model}: viewer should see it before the flag")
        self.assertEqual(self._count(self.plain_auditor, model, domain), 1, f"{model}: auditor should see it before the flag")
        self.assertEqual(self.imp.mark_deleted(model, [source_id]), 1)
        self.assertEqual(self._count(self.viewer, model, domain), 0,
                         f"{model}: the viewer still sees a record deleted in the source")
        self.assertEqual(self._count(self.plain_auditor, model, domain), 1,
                         f"{model}: the plain Auditor (outside the group) lost a flagged record")

    def _reconciled(self):
        """The invoice's receivable line matched in full with a payment entry, by Odoo's own reconcile(). The
        resulting matching (partial 900) and full matching (901) get source ids, as synced records carry."""
        move = self._books()
        self.imp.import_moves([self._payment_entry_row()], batch_id=1)
        Line = self.env["account.move.line"]
        lines = Line.search([("x_source_id", "=", 102)]) | Line.search([("x_source_id", "=", 202)])
        lines.reconcile()
        inv_line = move.line_ids.filtered(lambda l: l.x_source_id == 102)
        partial, full = inv_line.matched_credit_ids, inv_line.full_reconcile_id
        self.assertEqual((len(partial), len(full)), (1, 1), "the two lines were not fully matched")
        partial.x_source_id = 900
        full.x_source_id = 901

    # ------------------------------------------------------------------ the main screens
    def test_a_viewer_sees_the_books_until_the_source_deletes_them(self):
        self._books()
        before = self._seen(self.viewer)
        self.assertEqual(before, {"move": 1, "lines": 3, "payment": 1, "invoice_analysis": 2, "partner": 1})
        self._delete_in_source()
        self.assertEqual(self._seen(self.viewer),
                         {"move": 0, "lines": 0, "payment": 0, "invoice_analysis": 0, "partner": 0})

    def test_a_viewer_cannot_open_a_flagged_entry_by_its_id(self):
        move = self._books()
        self.imp.mark_deleted("account.move", [1])
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            move.with_user(self.viewer).read(["name"])

    def test_a_flagged_partner_still_shows_by_name_on_an_entry_that_is_not_deleted(self):
        move = self._books()
        self.imp.mark_deleted("res.partner", [6])
        self.env.invalidate_all()
        row = move.with_user(self.viewer).web_read({"name": {}, "partner_id": {"fields": {"display_name": {}}}})[0]
        self.assertEqual(row["name"], "INV/2026/00001")
        self.assertEqual(row["partner_id"]["display_name"], "Customer")

    def test_an_auditor_outside_the_group_and_the_admin_still_see_flagged_records(self):
        """Entries, journal items, payments and contacts stay visible to people outside the group. Invoice Analysis is
        left out of this comparison: it hides flagged entries from everyone (see the Invoice Analysis tests)."""
        self._books()
        before = self._seen(self.plain_auditor)
        self.assertEqual(before, {"move": 1, "lines": 3, "payment": 1, "invoice_analysis": 2, "partner": 1})
        self.assertEqual(self._seen(self.admin), before)
        self._delete_in_source()
        expected = {"move": 1, "lines": 3, "payment": 1, "partner": 1}
        for user in (self.plain_auditor, self.admin):
            seen = self._seen(user)
            seen.pop("invoice_analysis")
            self.assertEqual(seen, expected, f"{user.login} lost flagged records")

    def test_the_sync_calls_still_see_flagged_records_when_made_by_the_admin(self):
        """versions() (the nightly deletion and drift pass) called as the admin lists flagged entries with deleted True."""
        self._books()
        imp = self.imp.with_user(self.admin)
        self.assertEqual(imp.mark_deleted("account.move", [1]), 1)
        self.assertTrue(imp.versions("account.move", 0, 10)[0]["deleted"])
        self.assertEqual(imp.mark_deleted("account.move", [1]), 0, "already flagged: found, not flagged twice")

    # ------------------------------------------------------------------ 1. the other flagged models
    def test_a_flagged_partial_matching_is_hidden_from_the_viewer_only(self):
        self._reconciled()
        self._assert_hidden_from_the_viewer_only("account.partial.reconcile", 900)

    def test_a_flagged_full_matching_is_hidden_from_the_viewer_only(self):
        self._reconciled()
        self._assert_hidden_from_the_viewer_only("account.full.reconcile", 901)

    def test_a_flagged_bank_account_is_hidden_from_the_viewer_only(self):
        self.env["res.partner.bank"].create({"partner_id": self.partner.id, "acc_number": "TEST-BANK-0001", "x_source_id": 504})
        self._assert_hidden_from_the_viewer_only("res.partner.bank", 504)

    def test_a_flagged_account_is_hidden_from_the_viewer_only(self):
        self.env["account.account"].create({"code": "T99900", "name": "Old account", "account_type": "expense",
                                            "x_source_id": 501})
        self._assert_hidden_from_the_viewer_only("account.account", 501)

    def test_a_flagged_journal_is_hidden_from_the_viewer_only(self):
        self.env["account.journal"].create({"name": "Old journal", "code": "TOLD", "type": "general", "x_source_id": 503})
        self._assert_hidden_from_the_viewer_only("account.journal", 503)

    def test_a_flagged_tax_is_hidden_from_the_viewer_only(self):
        self.env["account.tax"].create({"name": "Old VAT T", "amount": 15, "amount_type": "percent",
                                        "type_tax_use": "sale", "x_source_id": 502})
        self._assert_hidden_from_the_viewer_only("account.tax", 502)

    # ------------------------------------------------------------------ 2. journal items searched by their own ids
    def test_journal_items_of_a_flagged_entry_are_hidden_when_searched_by_their_own_ids(self):
        """A light run flags the entry one run before its lines: the lines must already be hidden from the viewer."""
        self._books()
        self.assertEqual(self._lines_by_own_id(self.viewer), 3)
        self.assertEqual(self._lines_by_own_id(self.plain_auditor), 3)
        self.imp.mark_deleted("account.move", [1])
        self.assertEqual(self._lines_by_own_id(self.viewer), 0, "viewer sees journal items of a flagged entry")
        self.assertEqual(self._lines_by_own_id(self.plain_auditor), 3)

    def test_one_flagged_journal_item_is_hidden_and_its_siblings_stay(self):
        """A line deleted in the source while its entry stays (the entry was edited): only that line goes."""
        self._books()
        self.assertEqual(self._lines_by_own_id(self.viewer), 3)
        self.assertEqual(self.imp.mark_deleted("account.move.line", [103]), 1)
        self.assertEqual(self._lines_by_own_id(self.viewer), 2, "viewer should see the two lines that are not flagged")
        self.assertEqual(self._count(self.viewer, "account.move.line", [("x_source_id", "=", 103)]), 0)
        self.assertEqual(self._lines_by_own_id(self.plain_auditor), 3)

    # ------------------------------------------------------------------ 3. Invoice Analysis: hidden for everyone
    def test_invoice_analysis_leaves_out_a_flagged_entry_for_everyone(self):
        """DECIDED: Invoice Analysis is a summary report; a flagged entry is left out for the viewer, the plain Auditor
        and the admin alike, also when the report is searched by its own fields (partner), not through move_id."""
        self._books()
        for user in (self.viewer, self.plain_auditor, self.admin):
            self.assertEqual(len(self._report_rows(user)), 2, f"{user.login}: two product lines before the flag")
        self.imp.mark_deleted("account.move", [1])
        for user in (self.viewer, self.plain_auditor, self.admin):
            self.assertEqual(len(self._report_rows(user)), 0,
                             f"{user.login}: Invoice Analysis still shows lines of an entry deleted in the source")

    def test_invoice_analysis_leaves_out_a_flagged_line_for_everyone(self):
        """Only product line 101 (credit 200) is flagged, the entry is not: the report keeps line 103 only (30).
        Odoo 19 account.invoice.report._select: price_subtotal = -line.balance * rate, so a customer invoice's
        product line (credit) counts positive."""
        self._books()
        for user in (self.viewer, self.plain_auditor, self.admin):
            self.assertAlmostEqual(sum(r["price_subtotal"] for r in self._report_rows(user)), 230.0,
                                   msg=f"{user.login}: 200 + 30 before the flag")
        self.imp.mark_deleted("account.move.line", [101])
        for user in (self.viewer, self.plain_auditor, self.admin):
            rows = self._report_rows(user)
            self.assertAlmostEqual(sum(r["price_subtotal"] for r in rows), 30.0,
                                   msg=f"{user.login}: Invoice Analysis still counts a line deleted in the source")
            self.assertEqual(len(rows), 1, f"{user.login}: only line 103 should be left")

    # ------------------------------------------------------------------ 4. partner balance (raw SQL in Odoo)
    def test_customer_balance_leaves_out_a_flagged_invoice_for_the_viewer(self):
        """res.partner.credit (Total Receivable) is summed by raw SQL in Odoo (_credit_debit_get, bypass_access): the
        viewer must not see the receivable of an invoice deleted in the source; the Auditor and the admin still do."""
        self._books()
        for user in (self.viewer, self.plain_auditor, self.admin):
            self.assertAlmostEqual(self._credit(user), 230.0, msg=f"{user.login}: balance before the flag")
        self.imp.mark_deleted("account.move", [1])
        self.imp.mark_deleted("account.move.line", [101, 102, 103])
        self.assertAlmostEqual(self._credit(self.viewer), 0.0,
                               msg="viewer's customer balance still counts an invoice deleted in the source")
        self.assertAlmostEqual(self._credit(self.plain_auditor), 230.0)
        self.assertAlmostEqual(self._credit(self.admin), 230.0)

    def test_customer_balance_leaves_out_a_flagged_entry_whose_lines_are_not_flagged_yet(self):
        """A light run flags the entry one run before its lines: the balance must already leave it out for the viewer."""
        self._books()
        self.assertAlmostEqual(self._credit(self.viewer), 230.0)
        self.imp.mark_deleted("account.move", [1])
        self.assertAlmostEqual(self._credit(self.viewer), 0.0,
                               msg="viewer's customer balance still counts the lines of a flagged entry")
        self.assertAlmostEqual(self._credit(self.plain_auditor), 230.0)

    # ------------------------------------------------------------------ 5. Sales journal dashboard graph (raw SQL)
    def test_sales_dashboard_graph_leaves_out_a_flagged_invoice_for_the_viewer(self):
        """The bar graph of a sale journal (account.journal._get_sale_purchase_graph_data) sums
        account_move.amount_residual_signed with raw SQL. A second, unflagged invoice of 50 keeps real data in the graph
        for the viewer (with no invoice at all Odoo draws random sample bars)."""
        self._books()
        self.imp.import_moves([self._invoice_row(source_id=3, name="INV/2026/00003", number=3, lines=[
            (301, "product", 0.0, 50.0, self.income),
            (302, "payment_term", 50.0, 0.0, self.recv),
        ])], batch_id=1)
        self.assertAlmostEqual(self._sales_graph_total(self.viewer), 280.0)
        self.assertAlmostEqual(self._sales_graph_total(self.plain_auditor), 280.0)
        self.imp.mark_deleted("account.move", [1])
        self.assertAlmostEqual(self._sales_graph_total(self.viewer), 50.0,
                               msg="viewer's Sales dashboard graph still counts an invoice deleted in the source")
        self.assertAlmostEqual(self._sales_graph_total(self.plain_auditor), 280.0)

    # ------------------------------------------------------------------ 6. payment of a flagged entry
    def test_a_payment_whose_own_entry_is_flagged_is_hidden_from_the_viewer(self):
        """The light run may flag the payment's entry before the payment itself: the payment must already be hidden."""
        self._books()
        entry = self.imp.import_moves([self._payment_entry_row(source_id=2)], batch_id=1)[0]["local_id"]
        self.imp.import_payments([self._payment_row(91, entry)], batch_id=1)
        domain = [("x_source_id", "=", 91)]
        self.assertEqual(self._count(self.viewer, "account.payment", domain), 1)
        self.assertEqual(self._count(self.plain_auditor, "account.payment", domain), 1)
        self.assertEqual(self.imp.mark_deleted("account.move", [2]), 1)
        self.assertEqual(self._count(self.viewer, "account.payment", domain), 0,
                         "viewer sees a payment whose entry was deleted in the source")
        self.assertEqual(self._count(self.plain_auditor, "account.payment", domain), 1)

    # ------------------------------------------------------------------ 7. a record that comes back
    def test_an_entry_that_comes_back_is_shown_again(self):
        """Only the entry was flagged; the same row arrives again with a newer version: flag cleared, viewer sees it."""
        self._books()
        self.imp.mark_deleted("account.move", [1])
        self.assertEqual(self._seen(self.viewer)["move"], 0)
        res = self.imp.with_user(self.admin).import_moves([self._invoice_row(wd=WD2)], batch_id=2)[0]
        self.assertEqual(res["action"], "updated")
        move = self.env["account.move"].search([("x_source_id", "=", 1)])
        self.assertFalse(move.x_source_deleted_at)
        self.assertEqual(self._seen(self.viewer)["move"], 1)
        self.assertEqual(self._lines_by_own_id(self.viewer), 3)

    def test_an_entry_that_comes_back_brings_its_flagged_lines_back(self):
        """Entry AND lines were flagged; the row comes again with a newer header version (the lines' own versions did not
        change). The row's line list is the complete set of the entry in the source, so its lines are not deleted either."""
        self._books()
        self.imp.mark_deleted("account.move", [1])
        self.imp.mark_deleted("account.move.line", [101, 102, 103])
        self.assertEqual(self._lines_by_own_id(self.viewer), 0)
        self.imp.with_user(self.admin).import_moves([self._invoice_row(wd=WD2)], batch_id=2)
        lines = self.env["account.move.line"].search([("x_source_id", "in", [101, 102, 103])])
        self.assertEqual(lines.mapped("x_source_deleted_at"), [False] * 3, "lines of an entry that came back stay flagged")
        self.assertEqual(self._seen(self.viewer)["move"], 1)
        self.assertEqual(self._lines_by_own_id(self.viewer), 3)

    # ================================================================== round 2: helpers
    def _document_row(self, source_id, amount, kind="out_invoice", due=None, state="posted", wd=WD1):
        """A customer invoice (out_invoice, Sales T) or vendor bill (in_invoice, Purchases T) of `amount`, open and unpaid,
        due on `due` (default today). Two lines: product (source_id*100+1) and receivable/payable (source_id*100+2).
        Odoo 19 signs (account.move._compute_amount): a bill has amount_total > 0 but amount_*_signed < 0, and its payable
        line has amount_residual < 0."""
        sale = kind == "out_invoice"
        sign = 1 if sale else -1
        due = fields.Date.to_string(due or fields.Date.today())
        journal, partner = (self.sale_j, self.partner) if sale else (self.purchase_j, self.vendor)
        product_acc, term_acc = (self.income, self.recv) if sale else (self.expense, self.payable)
        # (source id, display type, debit, credit, account); the customer is charged on the debit side, a vendor on the credit
        product = (source_id * 100 + 1, "product", 0.0 if sale else amount, amount if sale else 0.0, product_acc)
        term = (source_id * 100 + 2, "payment_term", amount if sale else 0.0, 0.0 if sale else amount, term_acc)
        prefix = "INV/2026/" if sale else "BILL/2026/"
        signed = sign * amount
        return {
            "source_id": source_id, "source_write_date": wd, "name": f"{prefix}{source_id:05d}", "state": state,
            "sequence_prefix": prefix, "sequence_number": source_id,
            "values": {"move_type": kind, "journal_id": journal.id, "partner_id": partner.id,
                       "date": "2026-11-01", "invoice_date": "2026-11-01", "invoice_date_due": due},
            "stored": {"amount_untaxed": amount, "amount_total": amount, "amount_residual": amount,
                       "amount_untaxed_signed": signed, "amount_total_signed": signed, "amount_residual_signed": signed,
                       "payment_state": "not_paid"},
            "lines": [
                dict({"source_id": sid, "source_write_date": WD1,
                      "values": dict({"name": f"line {sid}", "account_id": acc.id, "debit": d, "credit": c,
                                      "display_type": dt, "partner_id": partner.id},
                                     **({"date_maturity": due} if dt == "payment_term" else {}))},
                     **({"stored": {"amount_residual": signed, "amount_residual_currency": signed, "reconciled": False}}
                        if dt == "payment_term" else {}))
                for sid, dt, d, c, acc in (product, term)
            ],
        }

    def _import_document(self, source_id, amount, **kw):
        return self.imp.import_moves([self._document_row(source_id, amount, **kw)], batch_id=1)[0]["local_id"]

    def _flag_document(self, source_id):
        """What a full run ends with: the entry and both its lines flagged."""
        self.assertEqual(self.imp.mark_deleted("account.move", [source_id]), 1)
        self.assertEqual(self.imp.mark_deleted("account.move.line", [source_id * 100 + 1, source_id * 100 + 2]), 2)

    def _money(self, amount):
        """A card figure as Odoo 19 formats it (currency.format of the company currency: the test journals have none)."""
        return self.env.company.currency_id.format(amount)

    def _card(self, user, journal):
        """The journal's Accounting dashboard card (account.journal.kanban_dashboard, a JSON text) as `user` reads it."""
        self.env.flush_all()
        self.env.invalidate_all()
        return json.loads(self.env(user=user)["account.journal"].browse(journal.id).kanban_dashboard)

    def _graph_values(self, user, journal):
        """The six bar values of a sale/purchase journal's graph: Due, last week, this week, +1, +2 weeks, Not Due."""
        self.env.flush_all()
        self.env.invalidate_all()
        graph = json.loads(self.env(user=user)["account.journal"].browse(journal.id).kanban_dashboard_graph)
        self.assertFalse(graph[0]["is_sample_data"], f"{user.login}: the graph showed random sample data")
        return [bar["value"] for bar in graph[0]["values"]]

    def _debit(self, user, partner):
        """The vendor's Total Payable (res.partner.debit) as `user` reads it; cached per company only, so invalidated."""
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env(user=user)["res.partner"].browse(partner.id).debit

    def _found_by_balance(self, user, partner, field):
        """1 if `user` finds `partner` by searching `field` (credit or debit) > 0, else 0. The search goes through
        res.partner._credit_search / _debit_search, not through the computed value."""
        self.env.flush_all()
        self.env.invalidate_all()
        return self.env(user=user)["res.partner"].search_count([("id", "=", partner.id), (field, ">", 0)])

    def _bank_payment(self, source_id, amount, matched=False):
        """A customer payment of `amount` on Bank T with its own posted entry (source_id + 1000, lines *100+1/+2). Its
        outstanding account is the journal's default account, as for a payment straight on the bank."""
        entry_sid = source_id + 1000
        entry = self.imp.import_moves([self._payment_entry_row(source_id=entry_sid, amount=amount)], batch_id=1)[0]
        row = self._payment_row(source_id, entry["local_id"], amount=amount)
        row["values"]["is_matched"] = matched
        self.imp.import_payments([row], batch_id=1)
        return entry_sid

    def _assert_resent_unchanged_is_skipped(self, result):
        self.assertEqual(result["action"], "skipped", "a second resend of an unflagged record must not rewrite it again")

    # ================================================================== A. a flagged record resent at the SAME version
    def test_a1_a_flagged_entry_resent_at_the_same_version_is_unflagged_and_shown(self):
        """The sync resends entry 1 with the same version while it is flagged: rewritten, flag cleared, viewer sees it."""
        self._books()
        self.imp.mark_deleted("account.move", [1])
        res = self.imp.import_moves([self._invoice_row()], batch_id=2)[0]
        self.assertEqual(res["action"], "updated", "a flagged entry resent at the same version was skipped")
        self.assertFalse(self.env["account.move"].search([("x_source_id", "=", 1)]).x_source_deleted_at)
        self.assertEqual(self._seen(self.viewer)["move"], 1)
        self._assert_resent_unchanged_is_skipped(self.imp.import_moves([self._invoice_row()], batch_id=3)[0])

    def test_a2_a_flagged_line_resent_at_the_same_version_is_unflagged_and_shown(self):
        """Only line 103 is flagged; the entry's row comes again unchanged: rewritten, line 103 unflagged, 3 lines shown."""
        self._books()
        self.imp.mark_deleted("account.move.line", [103])
        self.assertEqual(self._lines_by_own_id(self.viewer), 2)
        res = self.imp.import_moves([self._invoice_row()], batch_id=2)[0]
        self.assertEqual(res["action"], "updated", "an entry with a flagged line resent at the same version was skipped")
        line = self.env["account.move.line"].search([("x_source_id", "=", 103)])
        self.assertFalse(line.x_source_deleted_at, "line 103 stays flagged although the source still has it")
        self.assertEqual(self._lines_by_own_id(self.viewer), 3)
        self._assert_resent_unchanged_is_skipped(self.imp.import_moves([self._invoice_row()], batch_id=3)[0])

    def test_a3_a_flagged_payment_resent_at_the_same_version_is_unflagged_and_shown(self):
        """Payment 90 is flagged; import_payments gets the same row again: rewritten, flag cleared, viewer sees it."""
        move = self._books()
        self.imp.mark_deleted("account.payment", [90])
        domain = [("x_source_id", "=", 90)]
        self.assertEqual(self._count(self.viewer, "account.payment", domain), 0)
        res = self.imp.import_payments([self._payment_row(90, move.id)], batch_id=2)[0]
        self.assertEqual(res["action"], "updated", "a flagged payment resent at the same version was skipped")
        self.assertFalse(self.env["account.payment"].search(domain).x_source_deleted_at)
        self.assertEqual(self._count(self.viewer, "account.payment", domain), 1)
        self._assert_resent_unchanged_is_skipped(self.imp.import_payments([self._payment_row(90, move.id)], batch_id=3)[0])

    def test_a4_a_flagged_contact_resent_at_the_same_version_is_unflagged_and_shown(self):
        """Partner 6 is flagged; import_records gets the same row again: rewritten, flag cleared, viewer finds it."""
        row = {"source_id": 6, "source_write_date": WD1, "values": {"name": "Customer"}}
        self.assertEqual(self.imp.import_records("res.partner", [row], 1)[0]["action"], "updated")  # now at version WD1
        self.imp.mark_deleted("res.partner", [6])
        domain = [("x_source_id", "=", 6)]
        self.assertEqual(self._count(self.viewer, "res.partner", domain), 0)
        res = self.imp.import_records("res.partner", [row], 2)[0]
        self.assertEqual(res["action"], "updated", "a flagged contact resent at the same version was skipped")
        self.assertFalse(self.partner.x_source_deleted_at)
        self.assertEqual(self._count(self.viewer, "res.partner", domain), 1)
        self._assert_resent_unchanged_is_skipped(self.imp.import_records("res.partner", [row], 3)[0])

    # ================================================================== B. contact balances: the SEARCH, and the vendor side
    def test_b1_customer_balance_search_leaves_out_a_flagged_invoice_for_the_viewer(self):
        """Searching contacts on Total Receivable > 0 must not find a customer whose only open invoice is flagged."""
        self._books()
        self.assertEqual(self._found_by_balance(self.viewer, self.partner, "credit"), 1)
        self.imp.mark_deleted("account.move", [1])
        self.imp.mark_deleted("account.move.line", [101, 102, 103])
        self.assertEqual(self._found_by_balance(self.viewer, self.partner, "credit"), 0,
                         "viewer's search on Total Receivable still finds the customer of a flagged invoice")
        self.assertEqual(self._found_by_balance(self.plain_auditor, self.partner, "credit"), 1)

    def test_b2_vendor_balance_leaves_out_a_flagged_bill_for_the_viewer(self):
        """res.partner.debit (Total Payable, = -SUM(amount_residual) of payable lines) is 0 for the viewer once the bill is
        flagged; the plain Auditor still reads 100."""
        self._import_document(10, 100.0, kind="in_invoice")
        for user in (self.viewer, self.plain_auditor):
            self.assertAlmostEqual(self._debit(user, self.vendor), 100.0, msg=f"{user.login}: payable before the flag")
        self._flag_document(10)
        self.assertAlmostEqual(self._debit(self.viewer, self.vendor), 0.0,
                               msg="viewer's vendor balance still counts a bill deleted in the source")
        self.assertAlmostEqual(self._debit(self.plain_auditor, self.vendor), 100.0)

    def test_b3_vendor_balance_search_leaves_out_a_flagged_bill_for_the_viewer(self):
        """Searching contacts on Total Payable > 0 must not find a vendor whose only open bill is flagged."""
        self._import_document(10, 100.0, kind="in_invoice")
        self.assertEqual(self._found_by_balance(self.viewer, self.vendor, "debit"), 1)
        self.assertEqual(self._found_by_balance(self.plain_auditor, self.vendor, "debit"), 1)
        self._flag_document(10)
        self.assertEqual(self._found_by_balance(self.viewer, self.vendor, "debit"), 0,
                         "viewer's search on Total Payable still finds the vendor of a flagged bill")
        self.assertEqual(self._found_by_balance(self.plain_auditor, self.vendor, "debit"), 1)

    # ================================================================== C. sale / purchase journal cards
    def test_c1_sales_card_waiting_figures_leave_out_a_flagged_invoice_for_the_viewer(self):
        """Invoices owed to you: open invoices of 230 (flagged) and 50 -> the viewer's card counts 1 / 50, the Auditor's 2 / 280."""
        self._import_document(10, 230.0)
        self._import_document(11, 50.0)
        self._flag_document(10)
        card = self._card(self.viewer, self.sale_j)
        self.assertEqual((card["number_waiting"], card["sum_waiting"]), (1, self._money(50.0)),
                         "viewer's Sales card still counts an open invoice deleted in the source")
        card = self._card(self.plain_auditor, self.sale_j)
        self.assertEqual((card["number_waiting"], card["sum_waiting"]), (2, self._money(280.0)))

    def test_c2_purchase_card_waiting_figures_leave_out_a_flagged_bill_for_the_viewer(self):
        """Bills to pay: open bills of 100 (flagged) and 40 -> the viewer's card counts 1 / 40, the Auditor's 2 / 140."""
        self._import_document(10, 100.0, kind="in_invoice")
        self._import_document(11, 40.0, kind="in_invoice")
        self._flag_document(10)
        card = self._card(self.viewer, self.purchase_j)
        self.assertEqual((card["number_waiting"], card["sum_waiting"]), (1, self._money(40.0)),
                         "viewer's Purchases card still counts an open bill deleted in the source")
        card = self._card(self.plain_auditor, self.purchase_j)
        self.assertEqual((card["number_waiting"], card["sum_waiting"]), (2, self._money(140.0)))

    def test_c3_sales_card_draft_figures_leave_out_a_flagged_draft_for_the_viewer(self):
        """A draft invoice of 230 deleted in the source is not in the viewer's draft count and sum."""
        self._import_document(10, 230.0, state="draft")
        self._import_document(11, 50.0, state="draft")
        self._flag_document(10)
        card = self._card(self.viewer, self.sale_j)
        self.assertEqual((card["number_draft"], card["sum_draft"]), (1, self._money(50.0)),
                         "viewer's Sales card still counts a draft deleted in the source")
        card = self._card(self.plain_auditor, self.sale_j)
        self.assertEqual((card["number_draft"], card["sum_draft"]), (2, self._money(280.0)))

    def test_c4_sales_card_late_figures_leave_out_a_flagged_late_invoice_for_the_viewer(self):
        """A flagged invoice of 230 due 30 days ago is not late for the viewer; the 50 due today is not late for anyone."""
        self._import_document(10, 230.0, due=fields.Date.today() - timedelta(days=30))
        self._import_document(11, 50.0)
        self.assertEqual(self._card(self.viewer, self.sale_j)["number_late"], 1)
        self._flag_document(10)
        card = self._card(self.viewer, self.sale_j)
        self.assertEqual((card["number_late"], card["sum_late"]), (0, self._money(0.0)),
                         "viewer's Sales card still shows a late invoice deleted in the source")
        card = self._card(self.plain_auditor, self.sale_j)
        self.assertEqual((card["number_late"], card["sum_late"]), (1, self._money(230.0)))

    # ================================================================== D. purchase bar graph
    def test_d_purchase_dashboard_graph_leaves_out_a_flagged_bill_for_the_viewer(self):
        """Bills of 100 (flagged) and 40, both due today: the viewer's bars add up to 40, the Auditor's to 140 (Odoo shows
        bills as positive bars: sign -1 on the negative amount_residual_signed)."""
        self._import_document(10, 100.0, kind="in_invoice")
        self._import_document(11, 40.0, kind="in_invoice")
        self.assertAlmostEqual(sum(self._graph_values(self.viewer, self.purchase_j)), 140.0)
        self._flag_document(10)
        self.assertAlmostEqual(sum(self._graph_values(self.viewer, self.purchase_j)), 40.0,
                               msg="viewer's Purchases graph still counts a bill deleted in the source")
        self.assertAlmostEqual(sum(self._graph_values(self.plain_auditor, self.purchase_j)), 140.0)

    # ================================================================== E. the week bars of the sales graph
    def test_e_sales_graph_takes_a_flagged_invoice_out_of_its_own_bar_only(self):
        """Flagged 230 due 30 days ago (always bar 0, Due) and open 50 due today (always bar 2, This Week): the viewer's
        bars are [0, 0, 50, 0, 0, 0], the Auditor's [230, 0, 50, 0, 0, 0]. Odoo 19 _get_sale_purchase_graph_data: bar 0
        ends at first_day_of_week - 7 >= today - 13, bar 2 is [first_day_of_week, +7) and holds today for any locale."""
        self._import_document(10, 230.0, due=fields.Date.today() - timedelta(days=30))
        self._import_document(11, 50.0)
        self.assertEqual(self._graph_values(self.viewer, self.sale_j), [230.0, 0.0, 50.0, 0.0, 0.0, 0.0])
        self._flag_document(10)
        self.assertEqual(self._graph_values(self.viewer, self.sale_j), [0.0, 0.0, 50.0, 0.0, 0.0, 0.0],
                         "viewer's Sales graph bars still carry a flagged invoice")
        self.assertEqual(self._graph_values(self.plain_auditor, self.sale_j), [230.0, 0.0, 50.0, 0.0, 0.0, 0.0])

    # ================================================================== F. bank journal card
    def _outstanding(self, user):
        """The Bank card's outstanding payments figure as `user` reads it. Odoo 19 _get_journal_dashboard_outstanding_payments
        has no COUNT column, so nb_lines_outstanding_pay_account_balance is the number of (company, currency) groups,
        not of payments: only the amount tells the payments apart."""
        card = self._card(user, self.bank_j)
        self.assertTrue(card["nb_lines_outstanding_pay_account_balance"], f"{user.login}: no outstanding payment at all")
        return card["outstanding_pay_account_balance"]

    def test_f1_bank_card_outstanding_payments_leave_out_a_flagged_payment_for_the_viewer(self):
        """Outstanding (unmatched) payments 230 (payment flagged) and 50: the viewer's card shows 50, the Auditor's 280."""
        self._bank_payment(20, 230.0)
        self._bank_payment(21, 50.0)
        self.assertEqual(self._outstanding(self.viewer), self._money(280.0))
        self.assertEqual(self.imp.mark_deleted("account.payment", [20]), 1)
        self.assertEqual(self._outstanding(self.viewer), self._money(50.0),
                         "viewer's Bank card still counts an outstanding payment deleted in the source")
        self.assertEqual(self._outstanding(self.plain_auditor), self._money(280.0))

    def test_f2_bank_card_outstanding_payments_leave_out_a_payment_whose_entry_is_flagged(self):
        """The light run flags the payment's entry first (payment not flagged yet): the viewer's card already shows 50."""
        entry_sid = self._bank_payment(20, 230.0)
        self._bank_payment(21, 50.0)
        self.assertEqual(self.imp.mark_deleted("account.move", [entry_sid]), 1)
        self.assertEqual(self._outstanding(self.viewer), self._money(50.0),
                         "viewer's Bank card counts a payment whose entry was deleted in the source")
        self.assertEqual(self._outstanding(self.plain_auditor), self._money(280.0))

    def test_f3_bank_card_balance_leaves_out_a_flagged_direct_payment_for_the_viewer(self):
        """Matched payments straight on the bank account (_get_direct_bank_payments) of 230 (flagged) and 50: the card's
        balance (account_balance = statement balance 0 + direct payments) is 50 for the viewer, 280 for the Auditor."""
        entry_sid = self._bank_payment(20, 230.0, matched=True)
        self._bank_payment(21, 50.0, matched=True)
        self.assertEqual(self._card(self.viewer, self.bank_j)["account_balance"], self._money(280.0))
        self.imp.mark_deleted("account.payment", [20])
        self.imp.mark_deleted("account.move", [entry_sid])
        self.assertEqual(self._card(self.viewer, self.bank_j)["account_balance"], self._money(50.0),
                         "viewer's Bank card balance still counts a direct payment deleted in the source")
        self.assertEqual(self._card(self.plain_auditor, self.bank_j)["account_balance"], self._money(280.0))

    # ================================================================== G. after the second review
    def test_g1_a_payment_without_an_entry_stays_visible_to_the_viewer(self):
        """A payment with no journal entry (Odoo makes none when the payment method has no outstanding account; the
        importer accepts move_id empty) is not deleted: the viewer must still see it."""
        row = self._payment_row(95, False, amount=70.0)
        row["values"]["state"] = "in_process"
        self.imp.import_payments([row], batch_id=1)
        self.assertEqual(self._count(self.plain_auditor, "account.payment", [("x_source_id", "=", 95)]), 1)
        self.assertEqual(self._count(self.viewer, "account.payment", [("x_source_id", "=", 95)]), 1,
                         "viewer cannot see a payment that has no entry, although nothing is deleted")

    def _rich_books(self):
        """Varied data where every filter of Odoo's own queries matters, nothing flagged:
        sales invoices in each of the six graph bars, a draft, a part-paid one; two vendor bills; on Bank T an unmatched
        inbound payment, a matched one, an unmatched outbound one, one whose entry is a draft, and a matched one whose
        outstanding account is not the bank's."""
        today = fields.Date.today()
        for sid, amount, days in ((30, 7.0, -30), (31, 11.0, -7), (32, 50.0, 0), (33, 13.0, 7), (34, 17.0, 14),
                                  (35, 19.0, 21)):
            self._import_document(sid, amount, due=today + timedelta(days=days))
        self._import_document(36, 230.0, state="draft")
        part = self._document_row(37, 100.0)
        part["stored"].update({"amount_residual": 80.0, "amount_residual_signed": 80.0, "payment_state": "partial"})
        part["lines"][1]["stored"].update({"amount_residual": 80.0, "amount_residual_currency": 80.0})
        self.imp.import_moves([part], batch_id=1)
        self._import_document(40, 100.0, kind="in_invoice", due=today - timedelta(days=30))
        self._import_document(41, 40.0, kind="in_invoice")
        self._bank_payment(50, 50.0)
        self._bank_payment(51, 100.0, matched=True)
        out = self.imp.import_moves([self._payment_entry_row(source_id=1052, amount=40.0)], batch_id=1)[0]
        row = self._payment_row(52, out["local_id"], amount=40.0)
        row["values"].update({"payment_type": "outbound", "partner_type": "supplier", "partner_id": self.vendor.id,
                              "amount_company_currency_signed": -40.0, "destination_account_id": self.payable.id})
        self.imp.import_payments([row], batch_id=1)
        draft = self._payment_entry_row(source_id=1053, amount=60.0)
        draft["state"] = "draft"
        d = self.imp.import_moves([draft], batch_id=1)[0]
        row = self._payment_row(53, d["local_id"], amount=60.0)
        row["values"]["state"] = "in_process"
        self.imp.import_payments([row], batch_id=1)
        other = self.env["account.account"].create({"code": "T10200", "name": "Outstanding T", "account_type": "asset_current"})
        o = self.imp.import_moves([self._payment_entry_row(source_id=1054, amount=25.0)], batch_id=1)[0]
        row = self._payment_row(54, o["local_id"], amount=25.0)
        row["values"].update({"is_matched": True, "outstanding_account_id": other.id})
        self.imp.import_payments([row], batch_id=1)

    def test_g2_with_nothing_flagged_the_viewer_gets_exactly_odoos_own_figures(self):
        """vo_core copies some of Odoo's SQL for viewers (balance search, bank card, graph correction). With nothing
        flagged a viewer must see exactly what Odoo itself computes for a user outside the group, on data where every
        filter of those queries matters. Catches a mistake in the copies and drift after an Odoo update."""
        self._rich_books()
        for journal in (self.sale_j, self.purchase_j):
            self.assertEqual(self._graph_values(self.viewer, journal), self._graph_values(self.plain_auditor, journal),
                             f"{journal.name}: viewer's graph differs from Odoo's own")
        keys = ("number_waiting", "sum_waiting", "number_draft", "sum_draft", "number_late", "sum_late")
        for journal in (self.sale_j, self.purchase_j):
            mine, odoo = self._card(self.viewer, journal), self._card(self.plain_auditor, journal)
            self.assertEqual({k: mine.get(k) for k in keys}, {k: odoo.get(k) for k in keys}, f"{journal.name} card")
        keys = ("outstanding_pay_account_balance", "nb_lines_outstanding_pay_account_balance", "account_balance",
                "nb_lines_bank_account_balance")
        mine, odoo = self._card(self.viewer, self.bank_j), self._card(self.plain_auditor, self.bank_j)
        self.assertEqual({k: mine.get(k) for k in keys}, {k: odoo.get(k) for k in keys}, "Bank card")
        both = [self.partner.id, self.vendor.id]
        for field, op, value in (("credit", ">", 0), ("credit", ">=", 50.0), ("credit", "<", 100.0),
                                 ("credit", ">", 300.0), ("credit", "=", 0), ("debit", ">", 0), ("debit", "<=", 5.0),
                                 ("debit", ">", 130.0)):
            def found(user):
                self.env.flush_all()
                self.env.invalidate_all()
                return sorted(self.env(user=user)["res.partner"].search([("id", "in", both), (field, op, value)]).ids)
            self.assertEqual(found(self.viewer), found(self.plain_auditor), f"search {field} {op} {value}")

    def test_g3_balance_search_leaves_out_an_invoice_whose_entry_only_is_flagged(self):
        """The light run may flag the entry one run before its lines: the viewer's search on Total Receivable > 0 must
        already leave the customer out."""
        self._books()
        self.imp.mark_deleted("account.move", [1])
        self.assertEqual(self._found_by_balance(self.viewer, self.partner, "credit"), 0)
        self.assertEqual(self._found_by_balance(self.plain_auditor, self.partner, "credit"), 1)

    def test_g4_balance_search_leaves_out_a_flagged_receivable_line(self):
        """Only the receivable line 102 flagged, its entry not: the viewer's search on Total Receivable > 0 finds nothing."""
        self._books()
        self.imp.mark_deleted("account.move.line", [102])
        self.assertEqual(self._found_by_balance(self.viewer, self.partner, "credit"), 0)
        self.assertEqual(self._found_by_balance(self.plain_auditor, self.partner, "credit"), 1)

    def test_g5_a_flagged_draft_invoice_changes_nothing_in_the_viewers_graph(self):
        """Odoo's graph counts posted invoices only; a flagged DRAFT must not be taken out of the bars either."""
        self._import_document(60, 230.0, state="draft")
        self._import_document(61, 50.0)
        self.imp.mark_deleted("account.move", [60])
        self.assertEqual(self._graph_values(self.viewer, self.sale_j), self._graph_values(self.plain_auditor, self.sale_j))
        self.assertEqual(sum(self._graph_values(self.viewer, self.sale_j)), 50.0)
