"""Investigation 2026-12-14: on the first working day the mirror lost reconciliations in light runs (19135 against 19257 in
the source by 08:52 UTC), while the full run put them back. These tests replay what a light run does after a payment is
matched in the source: the invoice and the payment entry come again with a newer version (Odoo touches the reconciled
lines), the reconciliation itself does not (it did not change). The reconciliation must still be there afterwards."""
from odoo.tests import TransactionCase, tagged

WD1 = "2026-11-01 10:00:00.123456"
WD2 = "2026-11-02 10:00:00.000000"


@tagged("post_install", "-at_install")
class TestReconcileSurvives(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        for i in range(5):
            env["res.partner"].create({"name": f"filler {i}"})
        cls.imp = env["vo.importer"]
        cls.partner = env["res.partner"].create({"name": "Customer", "x_source_id": 6})
        A = env["account.account"]
        cls.recv = A.create({"code": "T12100", "name": "Receivable", "account_type": "asset_receivable", "reconcile": True})
        cls.income = A.create({"code": "T40000", "name": "Sales", "account_type": "income"})
        cls.bank = A.create({"code": "T10100", "name": "Bank", "account_type": "asset_cash"})
        J = env["account.journal"]
        cls.sale_j = J.create({"name": "Sales T", "code": "TSL", "type": "sale", "default_account_id": cls.income.id})
        cls.bank_j = J.create({"name": "Bank T", "code": "TBK", "type": "bank", "default_account_id": cls.bank.id})

    # ------------------------------------------------------------------ rows as the worker sends them
    def _invoice_row(self, wd=WD1, line_wd=None, recv_values=None):
        line_wd = line_wd or {}
        recv = {"name": "line 102", "account_id": self.recv.id, "debit": 230.0, "credit": 0.0,
                "display_type": "payment_term", "partner_id": self.partner.id}
        recv.update(recv_values or {})
        return {
            "source_id": 1, "source_write_date": wd, "name": "INV/2026/00001", "state": "posted",
            "sequence_prefix": "INV/2026/", "sequence_number": 1,
            "values": {"move_type": "out_invoice", "journal_id": self.sale_j.id, "partner_id": self.partner.id,
                       "date": "2026-11-01", "invoice_date": "2026-11-01"},
            "lines": [
                {"source_id": 101, "source_write_date": line_wd.get(101, WD1),
                 "values": {"name": "line 101", "account_id": self.income.id, "debit": 0.0, "credit": 230.0,
                            "display_type": "product", "partner_id": self.partner.id}},
                {"source_id": 102, "source_write_date": line_wd.get(102, WD1), "values": recv},
            ],
        }

    def _payment_entry_row(self, wd=WD1, line_wd=None):
        line_wd = line_wd or {}
        return {
            "source_id": 2, "source_write_date": wd, "name": "BNK1/2026/00001", "state": "posted",
            "sequence_prefix": "BNK1/2026/", "sequence_number": 1,
            "values": {"move_type": "entry", "journal_id": self.bank_j.id, "date": "2026-11-05"},
            "lines": [
                {"source_id": 201, "source_write_date": line_wd.get(201, WD1),
                 "values": {"name": "bank in", "account_id": self.bank.id, "debit": 230.0, "credit": 0.0}},
                {"source_id": 202, "source_write_date": line_wd.get(202, WD1),
                 "values": {"name": "pay", "account_id": self.recv.id, "debit": 0.0, "credit": 230.0,
                            "partner_id": self.partner.id}},
            ],
        }

    def _matched(self):
        """Invoice + payment entry + their reconciliation, imported the way the first load does."""
        inv = self.imp.import_moves([self._invoice_row()], batch_id=1)[0]
        pay = self.imp.import_moves([self._payment_entry_row()], batch_id=1)[0]
        inv_recv = next(l for l in inv["lines"] if l["source_id"] == 102)["local_id"]
        pay_recv = next(l for l in pay["lines"] if l["source_id"] == 202)["local_id"]
        res = self.imp.import_records(
            "account.partial.reconcile",
            [{"source_id": 900, "source_write_date": WD1,
              "values": {"debit_move_id": inv_recv, "credit_move_id": pay_recv, "amount": 230.0,
                         "debit_amount_currency": 230.0, "credit_amount_currency": 230.0}}],
            batch_id=1,
        )
        self.assertEqual(res[0]["action"], "created")
        return self._partial()

    def _partial(self):
        return self.env["account.partial.reconcile"].search([("x_source_id", "=", 900)])

    # ------------------------------------------------------------------ the cases
    def test_baseline_the_reconciliation_exists_after_the_first_load(self):
        self.assertEqual(len(self._matched()), 1)

    def test_invoice_header_comes_again_with_a_newer_version(self):
        self._matched()
        res = self.imp.import_moves([self._invoice_row(wd=WD2)], batch_id=2)[0]
        self.assertEqual(res["action"], "updated")
        self.assertEqual(len(self._partial()), 1, "a newer invoice header dropped the reconciliation")

    def test_invoice_receivable_line_comes_again_with_a_newer_version_same_values(self):
        self._matched()
        res = self.imp.import_moves([self._invoice_row(wd=WD2, line_wd={102: WD2})], batch_id=2)[0]
        self.assertEqual(res["action"], "updated")
        self.assertEqual(len(self._partial()), 1, "rewriting the reconciled receivable line dropped the reconciliation")

    def test_payment_entry_lines_come_again_with_a_newer_version_same_values(self):
        self._matched()
        res = self.imp.import_moves([self._payment_entry_row(wd=WD2, line_wd={201: WD2, 202: WD2})], batch_id=2)[0]
        self.assertEqual(res["action"], "updated")
        self.assertEqual(len(self._partial()), 1, "rewriting the payment entry's lines dropped the reconciliation")

    def test_reconciled_line_comes_again_with_its_date_as_the_worker_sends_it(self):
        """The worker sends every line field it syncs, `date` included, as the source prints it (a string). Odoo breaks
        the reconciliation of a line whose date "will change", and compares the stored date object with that string."""
        self._matched()
        row = self._invoice_row(wd=WD2, line_wd={102: WD2}, recv_values={"date": "2026-11-01"})
        res = self.imp.import_moves([row], batch_id=2)[0]
        self.assertEqual(res["action"], "updated")
        self.assertEqual(len(self._partial()), 1, "the same date, sent as text, dropped the reconciliation")

    def test_only_the_income_line_of_the_invoice_is_newer(self):
        self._matched()
        res = self.imp.import_moves([self._invoice_row(wd=WD2, line_wd={101: WD2})], batch_id=2)[0]
        self.assertEqual(res["action"], "updated")
        self.assertEqual(len(self._partial()), 1, "rewriting an unreconciled line of the invoice dropped the reconciliation")
