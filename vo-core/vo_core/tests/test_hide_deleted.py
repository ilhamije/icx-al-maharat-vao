"""Viewers in the group "hide records deleted in the source" must not see flagged records in the mirror's Odoo screens.
Everyone else (the sync user, the admin) still sees them: the sync's deletion and drift passes depend on that."""
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, tagged

WD1 = "2026-11-01 10:00:00.123456"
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
        cls.recv = A.create({"code": "T12100", "name": "Receivable", "account_type": "asset_receivable"})
        cls.income = A.create({"code": "T40000", "name": "Sales", "account_type": "income"})
        cls.bank = A.create({"code": "T10100", "name": "Bank", "account_type": "asset_cash"})
        J = env["account.journal"]
        cls.sale_j = J.create({"name": "Sales T", "code": "TSL", "type": "sale", "default_account_id": cls.income.id})
        cls.bank_j = J.create({"name": "Bank T", "code": "TBK", "type": "bank", "default_account_id": cls.bank.id})

        group_field = "group_ids" if "group_ids" in env["res.users"]._fields else "groups_id"  # renamed in Odoo 19
        auditor = env.ref("base.group_user") | env.ref("account.group_account_readonly")  # what make_viewer.py gives
        Users = env["res.users"].with_context(no_reset_password=True)
        cls.viewer = Users.create({"name": "Viewer", "login": "viewer@example.invalid",
                                   group_field: [(6, 0, (auditor | env.ref(HIDE)).ids)]})
        cls.plain_auditor = Users.create({"name": "Auditor", "login": "auditor@example.invalid",
                                          group_field: [(6, 0, auditor.ids)]})

    def _books(self):
        """A posted invoice (source id 1, three lines) and its payment (source id 90), as the worker sends them."""
        row = {
            "source_id": 1, "source_write_date": WD1, "name": "INV/2026/00001", "state": "posted",
            "sequence_prefix": "INV/2026/", "sequence_number": 1,
            "values": {"move_type": "out_invoice", "journal_id": self.sale_j.id, "partner_id": self.partner.id,
                       "date": "2026-11-01", "invoice_date": "2026-11-01"},
            "lines": [
                {"source_id": sid, "source_write_date": WD1,
                 "values": {"name": f"line {sid}", "account_id": acc.id, "debit": d, "credit": c,
                            "display_type": dt, "partner_id": self.partner.id}}
                for sid, dt, d, c, acc in [
                    (101, "product", 0.0, 200.0, self.income),
                    (102, "payment_term", 230.0, 0.0, self.recv),
                    (103, "product", 0.0, 30.0, self.income),
                ]
            ],
        }
        move = self.env["account.move"].browse(self.imp.import_moves([row], batch_id=1)[0]["local_id"])
        self.imp.import_payments([{"source_id": 90, "source_write_date": WD1, "values": {
            "name": "PBNK/2026/0001", "state": "paid", "payment_type": "inbound", "partner_type": "customer",
            "date": "2026-11-01", "amount": 230.0, "amount_company_currency_signed": 230.0, "memo": False,
            "payment_reference": False, "is_reconciled": False, "is_matched": False, "is_sent": False,
            "journal_id": self.bank_j.id, "partner_id": self.partner.id, "outstanding_account_id": self.bank.id,
            "destination_account_id": self.recv.id, "move_id": move.id}}], batch_id=1)
        return move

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

    def _delete_in_source(self):
        # what a light run does; the lines can be flagged a run later, so they are left unflagged here on purpose
        self.imp.mark_deleted("account.move", [1])
        self.imp.mark_deleted("account.payment", [90])
        self.imp.mark_deleted("res.partner", [6])

    def test_a_viewer_sees_the_books_until_the_source_deletes_them(self):
        self._books()
        before = self._seen(self.viewer)
        self.assertEqual(before["move"], 1)
        self.assertEqual(before["lines"], 3)
        self.assertEqual(before["payment"], 1)
        self.assertGreater(before["invoice_analysis"], 0)
        self.assertEqual(before["partner"], 1)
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
        self._books()
        before = self._seen(self.plain_auditor)
        self._delete_in_source()
        self.assertEqual(self._seen(self.plain_auditor), before)
        self.assertEqual(self._seen(self.env.ref("base.user_admin")), before)

    def test_the_sync_calls_still_see_flagged_records_when_made_by_the_admin(self):
        self._books()
        imp = self.imp.with_user(self.env.ref("base.user_admin"))
        self.assertEqual(imp.mark_deleted("account.move", [1]), 1)
        self.assertTrue(imp.versions("account.move", 0, 10)[0]["deleted"])
        self.assertEqual(imp.mark_deleted("account.move", [1]), 0, "already flagged: found, not flagged twice")
