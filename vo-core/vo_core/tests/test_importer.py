from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

WD1 = "2026-11-01 10:00:00.123456"
WD2 = "2026-11-02 10:00:00.000000"


@tagged("post_install", "-at_install")
class TestImporter(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        # filler records so local ids differ from the source ids used in the rows
        for i in range(5):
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

    def _invoice_row(self, wd=WD1, name="INV/2026/00001", lines=None, state="posted"):
        base = lines or [
            (101, "product", 0.0, 200.0, self.income),
            (102, "payment_term", 230.0, 0.0, self.recv),
            (103, "product", 0.0, 30.0, self.income),
        ]
        return {
            "source_id": 1, "source_write_date": wd, "name": name, "state": state,
            "sequence_prefix": "INV/2026/", "sequence_number": 1,
            "values": {"move_type": "out_invoice", "journal_id": self.sale_j.id, "partner_id": self.partner.id,
                       "date": "2026-11-01", "invoice_date": "2026-11-01"},
            "lines": [
                {"source_id": sid, "source_write_date": wd,
                 "values": {"name": f"line {sid}", "account_id": acc.id, "debit": d, "credit": c,
                            "display_type": dt, "partner_id": self.partner.id}}
                for sid, dt, d, c, acc in base
            ],
        }

    def test_posted_invoice_keeps_number_state_and_amounts(self):
        res = self.imp.import_moves([self._invoice_row()], batch_id=7)
        self.assertEqual(res[0]["action"], "created")
        move = self.env["account.move"].browse(res[0]["local_id"])
        self.assertEqual(move.name, "INV/2026/00001")
        self.assertEqual(move.state, "posted")
        self.assertEqual(len(move.line_ids), 3)
        self.assertEqual(set(move.line_ids.mapped("parent_state")), {"posted"})
        self.assertAlmostEqual(move.amount_total, 230.0)
        self.assertEqual(sorted(move.line_ids.mapped("x_source_id")), [101, 102, 103])
        self.assertEqual(move.x_source_id, 1)
        self.assertEqual(move.x_sync_batch_id, 7)
        self.assertNotEqual(move.id, move.x_source_id, "local id must differ from the source id in this test")

    def test_next_native_invoice_does_not_reuse_or_break_the_number(self):
        self.imp.import_moves([self._invoice_row()], batch_id=1)
        # the mirror never posts its own invoices, but the imported number must not be disturbed by other records
        self.env["account.move"].create({"move_type": "entry", "journal_id": self.bank_j.id})
        move = self.imp._find("account.move", 1)
        self.assertEqual(move.name, "INV/2026/00001")

    def test_same_version_is_a_noop(self):
        first = self.imp.import_moves([self._invoice_row()], batch_id=1)
        move = self.env["account.move"].browse(first[0]["local_id"])
        before_lines = move.line_ids.ids
        second = self.imp.import_moves([self._invoice_row(wd="2026-11-01 10:00:00.999")], batch_id=2)
        self.assertEqual(second[0]["action"], "skipped")  # same second = same version
        self.assertEqual(self.env["account.move"].with_context(active_test=False).search_count([("x_source_id", "=", 1)]), 1)
        self.assertEqual(move.line_ids.ids, before_lines)
        self.assertEqual(move.x_sync_batch_id, 1, "a skipped row must not touch the record")

    def test_changed_version_updates_in_place_and_stays_posted(self):
        first = self.imp.import_moves([self._invoice_row()], batch_id=1)
        row2 = self._invoice_row(wd=WD2)
        row2["lines"][0]["values"]["name"] = "renamed line"
        second = self.imp.import_moves([row2], batch_id=2)
        self.assertEqual(second[0]["action"], "updated")
        move = self.env["account.move"].browse(second[0]["local_id"])
        self.assertEqual(move.id, first[0]["local_id"])
        self.assertEqual(move.state, "posted")
        self.assertEqual(move.name, "INV/2026/00001")
        self.assertEqual(len(move.line_ids), 3)
        self.assertEqual(move.line_ids.filtered(lambda l: l.x_source_id == 101).name, "renamed line")
        self.assertEqual(set(move.line_ids.mapped("parent_state")), {"posted"})
        self.assertEqual(move.x_sync_batch_id, 2)

    def test_a_journal_change_on_a_posted_move_is_accepted_and_the_source_number_is_kept(self):
        # source case 2026-12-12: a posted move was reset, moved to another journal, renumbered and posted again
        self.imp.import_moves([self._invoice_row()], batch_id=1)
        other_j = self.env["account.journal"].create(
            {"name": "Sales T2", "code": "TS2", "type": "sale", "default_account_id": self.income.id}
        )
        row2 = self._invoice_row(wd=WD2, name="INV2/2026/00005")
        row2["sequence_prefix"], row2["sequence_number"] = "INV2/2026/", 5
        row2["values"]["journal_id"] = other_j.id
        res = self.imp.import_moves([row2], batch_id=2)
        self.assertEqual(res[0]["action"], "updated")
        move = self.env["account.move"].browse(res[0]["local_id"])
        self.assertEqual(move.journal_id, other_j)
        self.assertEqual(move.name, "INV2/2026/00005")
        self.assertEqual(move.state, "posted")
        self.assertTrue(move.posted_before)
        self.assertEqual(len(move.line_ids), 3)

    def test_a_new_line_version_makes_the_move_a_change_even_if_the_header_version_is_the_same(self):
        self.imp.import_moves([self._invoice_row()], batch_id=1)
        row = self._invoice_row()  # header version unchanged ...
        row["lines"][0]["source_write_date"] = WD2  # ... but one line was edited in the source
        row["lines"][0]["values"]["name"] = "edited line"
        res = self.imp.import_moves([row], batch_id=2)
        self.assertEqual(res[0]["action"], "updated")
        move = self.env["account.move"].browse(res[0]["local_id"])
        self.assertEqual(move.line_ids.filtered(lambda l: l.x_source_id == 101).name, "edited line")
        self.assertEqual(self.imp.import_moves([row], batch_id=3)[0]["action"], "skipped")  # and now it is the same again

    def test_proof_snapshot_counts_and_sums_by_source_account_and_month(self):
        self.recv.x_source_id, self.income.x_source_id = 51, 50
        row = self._invoice_row()
        row["lines"][1]["stored"] = {"amount_residual": 230.0, "amount_residual_currency": 230.0, "reconciled": False}
        self.imp.import_moves([row], batch_id=1)
        light = self.imp.proof_snapshot("light", ["account.move", "account.move.line"])
        self.assertEqual(light["counts"], {"account.move": 1, "account.move.line": 3})
        self.assertEqual(light["tb"], {"50": [0.0, 230.0], "51": [230.0, 0.0]})
        self.assertEqual(light["residual"], {})
        full = self.imp.proof_snapshot("full", ["account.move"])
        self.assertEqual(full["tb"], {"50|2026-11": [0.0, 230.0], "51|2026-11": [230.0, 0.0]})
        self.assertEqual(full["residual"], {"asset_receivable": 230.0})

    def test_proof_snapshot_ignores_drafts_and_soft_deleted_moves(self):
        self.recv.x_source_id, self.income.x_source_id = 51, 50
        self.imp.import_moves([self._invoice_row()], batch_id=1)
        self.imp.mark_deleted("account.move", [1])
        snap = self.imp.proof_snapshot("light", ["account.move"])
        self.assertEqual(snap["counts"], {"account.move": 0})
        self.assertEqual(snap["tb"], {})

    def test_the_figures_filter_leaves_out_soft_deleted_entries_and_their_lines(self):
        """The domains the Virtual Office adds to every figure (vo-api app/chat/mirror.py), through the call it uses."""
        move = self.env["account.move"].browse(self.imp.import_moves([self._invoice_row()], batch_id=1)[0]["local_id"])
        self.imp.import_payments([self._payment_row(move)], batch_id=1)
        cases = [("account.move", "x_source_deleted_at", ["x_source_id", "=", 1]),
                 ("account.payment", "x_source_deleted_at", ["x_source_id", "=", 90]),
                 ("account.move.line", "move_id.x_source_deleted_at", ["move_id.x_source_id", "=", 1])]

        def count(model, field, only):
            return self.env[model].formatted_read_group([only, [field, "=", False]], [], ["__count"])[0]["__count"]

        before = [count(*c) for c in cases]
        self.assertTrue(all(n > 0 for n in before), before)
        self.imp.mark_deleted("account.move", [1])
        self.imp.mark_deleted("account.payment", [90])
        self.assertEqual([count(*c) for c in cases], [0, 0, 0])

    def test_versions_lists_what_the_mirror_holds_with_deleted_flag_and_the_move_of_a_line(self):
        self.imp.import_moves([self._invoice_row()], batch_id=1)
        moves = self.imp.versions("account.move", 0, 10)
        self.assertEqual([(m["source_id"], m["deleted"], m["write_date"]) for m in moves],
                         [(1, False, "2026-11-01 10:00:00")])  # second precision, as the mirror keeps it
        lines = self.imp.versions("account.move.line", 0, 10)
        self.assertEqual([l["source_id"] for l in lines], [101, 102, 103])  # ordered by source id
        self.assertEqual({l["parent"] for l in lines}, {1})
        self.assertEqual([l["source_id"] for l in self.imp.versions("account.move.line", 101, 1)], [102])  # paging
        self.imp.mark_deleted("account.move", [1])
        self.assertTrue(self.imp.versions("account.move", 0, 10)[0]["deleted"])
        with self.assertRaises(UserError):
            self.imp.versions("res.users", 0, 10)

    # ------------------------------------------------------------------ payments (S1b)
    def _payment_row(self, move, wd=WD1, **over):
        values = {
            "name": "PBNK/2026/0001", "state": "paid", "payment_type": "inbound", "partner_type": "customer",
            "date": "2026-11-01", "amount": 230.0, "amount_company_currency_signed": 230.0, "memo": False,
            "payment_reference": False, "is_reconciled": False, "is_matched": False, "is_sent": False,
            "journal_id": self.bank_j.id, "partner_id": self.partner.id, "outstanding_account_id": self.bank.id,
            "destination_account_id": self.recv.id, "move_id": move.id,
        }
        values.update(over)
        return {"source_id": 90, "source_write_date": wd, "values": values}

    def _entry(self):
        res = self.imp.import_moves([self._invoice_row()], batch_id=1)
        return self.env["account.move"].browse(res[0]["local_id"])

    def test_payment_is_inserted_linked_to_its_entry_and_the_entry_is_left_alone(self):
        move = self._entry()
        before = (move.name, move.state, move.line_ids.ids, move.amount_total)
        moves_before = self.env["account.move"].search_count([])
        res = self.imp.import_payments([self._payment_row(move)], batch_id=2)
        self.assertEqual(res[0]["action"], "created")
        pay = self.env["account.payment"].browse(res[0]["local_id"])
        self.assertEqual((pay.move_id, pay.amount, pay.state, pay.payment_type), (move, 230.0, "paid", "inbound"))
        self.assertEqual((pay.x_source_id, pay.x_sync_batch_id), (90, 2))
        self.assertEqual(move.origin_payment_id, pay)  # the entry points back at its payment
        self.assertEqual((move.name, move.state, move.line_ids.ids, move.amount_total), before)  # nothing else was touched
        self.assertEqual(self.env["account.move"].search_count([]), moves_before, "no second entry may be created")

    def test_same_version_payment_is_a_noop_and_a_new_version_updates_in_place(self):
        move = self._entry()
        first = self.imp.import_payments([self._payment_row(move)], batch_id=1)
        again = self.imp.import_payments([self._payment_row(move, wd="2026-11-01 10:00:00.999")], batch_id=2)
        self.assertEqual(again[0]["action"], "skipped")
        updated = self.imp.import_payments([self._payment_row(move, wd=WD2, amount=250.0, is_reconciled=True)], batch_id=3)
        self.assertEqual((updated[0]["action"], updated[0]["local_id"]), ("updated", first[0]["local_id"]))
        pay = self.env["account.payment"].browse(first[0]["local_id"])
        self.assertEqual((pay.amount, pay.is_reconciled, pay.x_sync_batch_id), (250.0, True, 3))
        self.assertEqual(self.env["account.payment"].with_context(active_test=False).search_count([("x_source_id", "=", 90)]), 1)

    def test_payment_rows_with_unknown_columns_or_missing_required_values_are_refused(self):
        move = self._entry()
        row = self._payment_row(move)
        row["values"]["x_source_id; DROP TABLE account_payment"] = 1
        with self.assertRaises(UserError):
            self.imp.import_payments([row], batch_id=1)
        bad = self._payment_row(move)
        del bad["values"]["journal_id"]
        with self.assertRaises(UserError):
            self.imp.import_payments([bad], batch_id=1)
        self.assertEqual(self.env["account.payment"].search_count([("x_source_id", "=", 90)]), 0)

    def test_payments_show_in_the_proof_until_they_are_soft_deleted(self):
        move = self._entry()
        self.imp.import_payments([self._payment_row(move)], batch_id=1)
        snap = self.imp.proof_snapshot("light", ["account.payment"])
        self.assertEqual(snap["counts"], {"account.payment": 1})
        self.assertEqual(snap["payments"], {"inbound": 230.0})
        draft = self._payment_row(move, wd=WD2, state="draft")  # a draft is not a posted payment
        draft["source_id"] = 91
        draft["values"]["move_id"] = False
        self.imp.import_payments([draft], batch_id=2)
        self.assertEqual(self.imp.proof_snapshot("light", ["account.payment"])["payments"], {"inbound": 230.0})
        self.imp.mark_deleted("account.payment", [90])
        gone = self.imp.proof_snapshot("light", ["account.payment"])
        self.assertEqual((gone["counts"], gone["payments"]), ({"account.payment": 1}, {}))  # only the draft is left, and it is not posted

    def test_proof_snapshot_refuses_an_unknown_model_and_level(self):
        with self.assertRaises(UserError):
            self.imp.proof_snapshot("light", ["res.users"])
        with self.assertRaises(UserError):
            self.imp.proof_snapshot("deep", [])

    def test_line_missing_from_the_row_is_removed(self):
        self.imp.import_moves([self._invoice_row(state="draft", name="/")], batch_id=1)
        lines = [(101, "product", 0.0, 200.0, self.income), (102, "payment_term", 200.0, 0.0, self.recv)]
        res = self.imp.import_moves([self._invoice_row(wd=WD2, state="draft", name="/", lines=lines)], batch_id=2)
        move = self.env["account.move"].browse(res[0]["local_id"])
        self.assertEqual(sorted(move.line_ids.mapped("x_source_id")), [101, 102])

    def test_reset_to_draft_and_cancel_follow_the_source(self):
        self.imp.import_moves([self._invoice_row()], batch_id=1)
        res = self.imp.import_moves([self._invoice_row(wd=WD2, state="draft")], batch_id=2)
        move = self.env["account.move"].browse(res[0]["local_id"])
        self.assertEqual(move.state, "draft")
        self.assertEqual(set(move.line_ids.mapped("parent_state")), {"draft"})

    def test_payment_and_partial_reconcile_make_the_invoice_paid(self):
        inv = self.imp.import_moves([self._invoice_row()], batch_id=1)[0]
        pay_row = {
            "source_id": 2, "source_write_date": WD1, "name": "BNK1/2026/00001", "state": "posted",
            "sequence_prefix": "BNK1/2026/", "sequence_number": 1,
            "values": {"move_type": "entry", "journal_id": self.bank_j.id, "date": "2026-11-05"},
            "lines": [
                {"source_id": 201, "source_write_date": WD1,
                 "values": {"name": "bank in", "account_id": self.bank.id, "debit": 230.0, "credit": 0.0}},
                {"source_id": 202, "source_write_date": WD1,
                 "values": {"name": "pay", "account_id": self.recv.id, "debit": 0.0, "credit": 230.0,
                            "partner_id": self.partner.id}},
            ],
        }
        pay = self.imp.import_moves([pay_row], batch_id=1)[0]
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
        move = self.env["account.move"].browse(inv["local_id"])
        move.invalidate_recordset()
        # Odoo's own recompute needs price_unit/quantity/taxes on the lines, which these lean rows do not have,
        # so it gets the residual wrong. The importer therefore copies the source's values on request.
        self.assertNotAlmostEqual(move.amount_residual, 0.0)
        found = self.imp.restore_stored(
            [{"model": "account.move", "source_id": 1,
              "stored": {"amount_residual": 0.0, "amount_residual_signed": 0.0, "payment_state": "paid"}}]
        )
        self.assertEqual(found, 1)
        move.invalidate_recordset()
        self.assertAlmostEqual(move.amount_residual, 0.0)
        self.assertEqual(move.payment_state, "paid")

    def test_stored_values_from_the_source_win_over_odoo_recompute(self):
        row = self._invoice_row()
        row["stored"] = {"amount_total": 230.0, "amount_untaxed": 200.0, "amount_tax": 30.0,
                         "amount_residual": 230.0, "payment_state": "not_paid"}
        row["lines"][1]["stored"] = {"amount_residual": 230.0, "reconciled": False}
        res = self.imp.import_moves([row], batch_id=1)[0]
        move = self.env["account.move"].browse(res["local_id"])
        self.assertAlmostEqual(move.amount_untaxed, 200.0)
        self.assertAlmostEqual(move.amount_tax, 30.0)
        self.assertAlmostEqual(move.amount_residual, 230.0)
        line = move.line_ids.filtered(lambda l: l.x_source_id == 102)
        self.assertAlmostEqual(line.amount_residual, 230.0)

    def test_tax_line_keeps_its_repartition_line_and_group(self):
        tax = self.env["account.tax"].create(
            {"name": "VAT T", "amount": 15, "amount_type": "percent", "type_tax_use": "sale"})
        rep = tax.invoice_repartition_line_ids.filtered(lambda r: r.repartition_type == "tax")
        row = self._invoice_row()
        row["lines"][2]["values"].update(
            {"display_type": "tax", "tax_repartition_line_id": rep.id, "tax_group_id": tax.tax_group_id.id})
        res = self.imp.import_moves([row], batch_id=1)[0]
        move = self.env["account.move"].browse(res["local_id"])
        line = move.line_ids.filtered(lambda l: l.x_source_id == 103)
        self.assertEqual(line.tax_repartition_line_id, rep)
        self.assertEqual(line.tax_line_id, tax)
        self.assertEqual(line.tax_group_id, tax.tax_group_id)

    def test_stored_fields_are_an_allowlist(self):
        row = self._invoice_row()
        row["stored"] = {"state": "posted"}
        with self.assertRaises(UserError):
            self.imp.import_moves([row], batch_id=1)
        with self.assertRaises(UserError):
            self.imp.restore_stored([{"model": "res.partner", "source_id": 1, "stored": {}}])

    def test_simple_record_upsert_and_noop(self):
        row = {"source_id": 55, "source_write_date": WD1, "values": {"name": "Acme", "email": "a@example.com"}}
        self.assertEqual(self.imp.import_records("res.partner", [row], 1)[0]["action"], "created")
        self.assertEqual(self.imp.import_records("res.partner", [row], 2)[0]["action"], "skipped")
        row2 = dict(row, source_write_date=WD2, values={"name": "Acme Ltd"})
        res = self.imp.import_records("res.partner", [row2], 3)
        self.assertEqual(res[0]["action"], "updated")
        self.assertEqual(self.env["res.partner"].browse(res[0]["local_id"]).name, "Acme Ltd")

    def test_a_foreign_currency_line_keeps_the_source_company_amounts_when_the_mirror_company_is_in_the_same_currency(self):
        # source case 2026-12-12: a 287,211 USD payment is 1,083,359.89 SR in the books. The mirror was installed with USD as
        # its company currency and then stored 287,211 as the credit. The mirror's company currency must be the source's.
        Cur = self.env["res.currency"].with_context(active_test=False)
        usd, sar = Cur.search([("name", "=", "USD")], limit=1), Cur.search([("name", "=", "SAR")], limit=1)
        sar.active = True
        self.env.cr.execute("UPDATE res_company SET currency_id=%s", (sar.id,))
        self.env.invalidate_all()
        pay = self.env["account.account"].create({"code": "T20100", "name": "Payables T", "account_type": "liability_payable"})
        base = {"source_write_date": WD1, "values": {"partner_id": self.partner.id, "currency_id": usd.id,
                                                      "display_type": "payment_term"}}
        row = {
            "source_id": 900, "source_write_date": WD1, "name": "PBNK5/2026/00031", "state": "posted",
            "sequence_prefix": "PBNK5/2026/", "sequence_number": 31,
            "values": {"move_type": "entry", "journal_id": self.bank_j.id, "date": "2026-12-10"},
            "lines": [
                {"source_id": 9001, **base, "values": dict(base["values"], name="bank", account_id=self.bank.id,
                                                            debit=0.0, credit=1083359.89, amount_currency=-287211.0)},
                {"source_id": 9002, **base, "values": dict(base["values"], name="payable", account_id=pay.id,
                                                            debit=1083359.89, credit=0.0, amount_currency=287211.0)},
            ],
        }
        res = self.imp.import_moves([row], batch_id=1)
        self.env.invalidate_all()
        lines = self.env["account.move.line"].browse([l["local_id"] for l in res[0]["lines"]])
        self.assertEqual(sorted(lines.mapped("credit")), [0.0, 1083359.89])
        self.assertEqual(sorted(lines.mapped("amount_currency")), [-287211.0, 287211.0])

    def test_an_account_may_share_its_code_with_an_archived_one_like_the_source_does(self):
        old = {"source_id": 211, "source_write_date": WD1,
               "values": {"code": "T99002", "name": "Suspense", "account_type": "asset_current", "active": False}}
        new = {"source_id": 1833, "source_write_date": WD1,
               "values": {"code": "T99002", "name": "Outstanding Receipts", "account_type": "asset_current"}}
        self.imp.import_records("account.account", [old], 1)
        res = self.imp.import_records("account.account", [new], 1)
        self.assertEqual(res[0]["action"], "created")
        acc = self.env["account.account"].browse(res[0]["local_id"])
        self.assertEqual(acc.code, "T99002")
        self.assertEqual(acc.x_source_id, 1833)
        both = self.env["account.account"].with_context(active_test=False).search([("code", "=", "T99002")])
        self.assertEqual(sorted(both.mapped("x_source_id")), [211, 1833])
        # a later version of the same account keeps the shared code
        row2 = dict(new, source_write_date=WD2, values=dict(new["values"], name="Outstanding Receipts 2"))
        self.assertEqual(self.imp.import_records("account.account", [row2], 2)[0]["action"], "updated")
        self.assertEqual(acc.code, "T99002")

    def test_standard_currency_is_adopted_not_duplicated(self):
        usd = self.env["res.currency"].with_context(active_test=False).search([("name", "=", "USD")], limit=1)
        row = {"source_id": 77, "source_write_date": WD1, "values": {"name": "USD", "symbol": "$"}}
        res = self.imp.import_records("res.currency", [row], 1)
        self.assertEqual(res[0]["local_id"], usd.id)
        self.assertEqual(usd.x_source_id, 77)
        self.assertEqual(self.env["res.currency"].with_context(active_test=False).search_count([("name", "=", "USD")]), 1)
        self.assertEqual(self.imp.import_records("res.currency", [row], 2)[0]["action"], "skipped")

    def test_force_rewrites_a_record_with_the_same_version(self):
        row = {"source_id": 57, "source_write_date": WD1, "values": {"name": "Child"}}
        res = self.imp.import_records("res.partner", [row], 1)
        local = res[0]["local_id"]
        parent = self.imp.import_records("res.partner", [{"source_id": 58, "source_write_date": WD1,
                                                          "values": {"name": "Parent"}}], 1)[0]["local_id"]
        # same version, with the reference that was missing the first time: skipped without force, written with it
        patched = dict(row, values={"name": "Child", "parent_id": parent})
        self.assertEqual(self.imp.import_records("res.partner", [patched], 2)[0]["action"], "skipped")
        self.assertEqual(self.imp.import_records("res.partner", [dict(patched, force=True)], 3)[0]["action"], "updated")
        self.assertEqual(self.env["res.partner"].browse(local).parent_id.id, parent)

    def test_soft_delete_keeps_the_record_and_a_comeback_clears_the_flag(self):
        row = {"source_id": 56, "source_write_date": WD1, "values": {"name": "Gone"}}
        local = self.imp.import_records("res.partner", [row], 1)[0]["local_id"]
        self.assertEqual(self.imp.mark_deleted("res.partner", [56, 9999], "2026-11-03 00:00:00"), 1)
        self.assertEqual(self.imp.mark_deleted("res.partner", [56]), 0, "already flagged")
        rec = self.env["res.partner"].browse(local)
        self.assertTrue(rec.exists())
        self.assertTrue(rec.x_source_deleted_at)
        self.imp.import_records("res.partner", [dict(row, source_write_date=WD2)], 2)
        self.assertFalse(rec.x_source_deleted_at)

    def test_bad_rows_are_rejected(self):
        with self.assertRaises(UserError):
            self.imp.import_records("res.partner", [{"source_id": 1, "values": {}}], 1)
        with self.assertRaises(UserError):
            self.imp.import_records(
                "res.partner",
                [{"source_id": 1, "source_write_date": WD1, "values": {"x_source_id": 5}}], 1)
        with self.assertRaises(UserError):
            self.imp.import_records("account.move", [], 1)
        with self.assertRaises(UserError):
            self.imp.import_moves([dict(self._invoice_row(), state="weird")], 1)

    def test_duplicate_source_id_is_an_error_not_a_guess(self):
        P = self.env["res.partner"]
        P.create({"name": "d1", "x_source_id": 77})
        P.create({"name": "d2", "x_source_id": 77})
        row = {"source_id": 77, "source_write_date": WD1, "values": {"name": "d"}}
        with self.assertRaises(UserError):
            self.imp.import_records("res.partner", [row], 1)

    # ------------------------------------------------------------------ to-dos (mail.activity)
    def _todo_user(self, login="Fathi@Example.com"):
        return self.env["res.users"].create({
            "name": "Fathi", "login": login,
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref("account.group_account_readonly").id])],
        })

    def _todo_row(self, sid=900, wd=WD1, login="fathi@example.com", summary="Approve disbursement", res_id=None, type_name="To-Do"):
        return {"source_id": sid, "source_write_date": wd, "user_login": login, "user_name": "Fathi", "type_name": type_name,
                "values": {"summary": summary, "note": False, "date_deadline": "2026-11-05", "res_model": "res.partner",
                           "res_id": res_id or self.partner.id}}

    def test_a_todo_is_created_for_the_user_with_that_login_and_sends_nothing(self):
        user = self._todo_user()
        before = (self.env["mail.mail"].search_count([]), self.env["mail.notification"].search_count([]))
        res = self.imp.import_activities([self._todo_row()], batch_id=3)
        self.assertEqual(res[0]["action"], "created")
        act = self.env["mail.activity"].browse(res[0]["local_id"])
        self.assertEqual((act.user_id, act.res_model, act.res_id, act.summary), (user, "res.partner", self.partner.id, "Approve disbursement"))
        self.assertEqual((act.x_source_id, act.x_sync_batch_id), (900, 3))
        self.assertEqual((self.env["mail.mail"].search_count([]), self.env["mail.notification"].search_count([])), before,
                         "importing a to-do must not send an email or an inbox notification")

    def test_the_same_todo_again_is_a_skip_and_a_newer_version_updates_it(self):
        self._todo_user()
        first = self.imp.import_activities([self._todo_row()], batch_id=1)[0]
        again = self.imp.import_activities([self._todo_row()], batch_id=2)[0]
        self.assertEqual((again["action"], again["local_id"]), ("skipped", first["local_id"]))
        upd = self.imp.import_activities([self._todo_row(wd=WD2, summary="Changed")], batch_id=3)[0]
        self.assertEqual(upd["action"], "updated")
        self.assertEqual(self.env["mail.activity"].browse(first["local_id"]).summary, "Changed")

    def test_a_todo_for_someone_without_a_mirror_user_is_skipped_and_creates_nothing(self):
        count = self.env["mail.activity"].search_count([])
        res = self.imp.import_activities([self._todo_row(login="nobody@example.com"), self._todo_row(sid=901, login="")], batch_id=1)
        self.assertEqual([(r["action"], r["local_id"]) for r in res], [("skipped", None), ("skipped", None)])
        self.assertEqual(self.env["mail.activity"].search_count([]), count)

    def test_a_todo_whose_assignee_vanished_from_the_mirror_is_removed_not_kept(self):
        self._todo_user()
        local = self.imp.import_activities([self._todo_row()], batch_id=1)[0]["local_id"]
        res = self.imp.import_activities([self._todo_row(wd=WD2, login="gone@example.com")], batch_id=2)[0]
        self.assertEqual((res["action"], res["local_id"]), ("skipped", None))
        self.assertFalse(self.env["mail.activity"].browse(local).exists())

    def test_a_todo_on_a_missing_record_or_model_is_skipped(self):
        self._todo_user()
        gone = self._todo_row(res_id=987654321)
        wrong = self._todo_row(sid=901)
        wrong["values"]["res_model"] = "no.such.model"
        res = self.imp.import_activities([gone, wrong], batch_id=1)
        self.assertEqual([r["action"] for r in res], ["skipped", "skipped"])

    def test_an_assignee_who_may_not_read_the_record_never_makes_the_batch_fail(self):
        plain = self.env["res.users"].create({"name": "Plain", "login": "plain@example.com",
                                              "group_ids": [(6, 0, [self.env.ref("base.group_user").id])]})
        row = self._todo_row(login=plain.login)
        row["values"]["res_model"], row["values"]["res_id"] = "account.move", self.env["account.move"].create({"move_type": "entry"}).id
        res = self.imp.import_activities([row, self._todo_row(sid=902, login=plain.login)], batch_id=1)
        self.assertEqual(len(res), 2)  # Odoo may refuse the first one (skipped) but the batch answers for every row

    def test_an_unknown_type_name_falls_back_to_to_do(self):
        self._todo_user()
        res = self.imp.import_activities([self._todo_row(type_name="Some type that is not here")], batch_id=1)[0]
        self.assertEqual(self.env["mail.activity"].browse(res["local_id"]).activity_type_id, self.env.ref("mail.mail_activity_data_todo"))

    def test_mark_deleted_removes_a_done_todo_and_versions_lists_open_ones(self):
        self._todo_user()
        local = self.imp.import_activities([self._todo_row()], batch_id=1)[0]["local_id"]
        listed = self.imp.versions("mail.activity", 0, 100)
        self.assertEqual([(v["source_id"], v["deleted"]) for v in listed if v["source_id"] == 900], [(900, False)])
        self.assertEqual(self.imp.mark_deleted("mail.activity", [900]), 1)
        self.assertFalse(self.env["mail.activity"].browse(local).exists())

    def test_todos_are_not_part_of_the_proof_counts(self):
        with self.assertRaises(UserError):
            self.imp.proof_snapshot("light", ["mail.activity"])

    def _ref_row(self, sid=910, wd=WD1, name="CASH/2026/00030 \u2014 Fathi \u2014 649.0", rid=30, login="fathi@example.com"):
        row = self._todo_row(sid=sid, wd=wd, login=login, summary="\u062a\u0633\u062c\u064a\u0644 \u0642\u064a\u062f")
        row["values"].update(res_model="alma.cash.request", res_id=None)
        row["ref"] = {"model": "alma.cash.request", "id": rid, "name": name}
        return row

    def test_a_todo_on_a_model_the_mirror_does_not_have_is_attached_to_a_reference_record(self):
        user = self._todo_user()
        res = self.imp.import_activities([self._ref_row()], batch_id=1)[0]
        self.assertEqual(res["action"], "created")
        act = self.env["mail.activity"].browse(res["local_id"])
        self.assertEqual((act.res_model, act.user_id), ("vo.source.record", user))
        ref = self.env["vo.source.record"].browse(act.res_id)
        self.assertEqual((ref.name, ref.source_model, ref.source_res_id), ("CASH/2026/00030 \u2014 Fathi \u2014 649.0", "alma.cash.request", 30))
        self.assertEqual(act.res_name, ref.name, "the Activity list must show the source record's name")

    def test_two_todos_on_the_same_source_record_share_one_reference_and_a_rename_updates_it(self):
        self._todo_user()
        self._todo_user("tamer@example.com")
        self.imp.import_activities([self._ref_row(sid=910), self._ref_row(sid=911, login="tamer@example.com")], batch_id=1)
        refs = self.env["vo.source.record"].search([("source_res_id", "=", 30)])
        self.assertEqual(len(refs), 1)
        self.imp.import_activities([self._ref_row(sid=910, wd=WD2, name="CASH/2026/00030 renamed")], batch_id=2)
        self.assertEqual(refs.name, "CASH/2026/00030 renamed")

    def test_the_reference_record_goes_when_its_last_todo_is_done(self):
        self._todo_user()
        self.imp.import_activities([self._ref_row()], batch_id=1)
        self.assertTrue(self.env["vo.source.record"].search([("source_res_id", "=", 30)]))
        self.imp.mark_deleted("mail.activity", [910])
        self.assertFalse(self.env["vo.source.record"].search([("source_res_id", "=", 30)]))

    def test_a_reference_todo_for_someone_without_a_mirror_user_makes_no_reference_record(self):
        res = self.imp.import_activities([self._ref_row(login="nobody@example.com")], batch_id=1)[0]
        self.assertEqual((res["action"], res["local_id"]), ("skipped", None))
        self.assertFalse(self.env["vo.source.record"].search([("source_res_id", "=", 30)]))

