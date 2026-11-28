"""What is synced, per model (design section 4). DRAFT field lists: written from the plan and from the local
Odoo 19 Community spike, NOT yet checked against the client's source. The first read-only probe (step S0) must
compare them with `fields_get` and the list is then fixed. Fields the mirror does not have go to x_source_extra.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ModelSpec:
    model: str
    order: int  # load order: masters first
    fields: tuple[str, ...]  # plain values copied as they are
    refs: dict[str, str] = field(default_factory=dict)  # many2one field -> target model
    refs_many: dict[str, str] = field(default_factory=dict)  # many2many field -> target model
    optional_refs: frozenset[str] = frozenset()  # may be unresolved now: left empty and queued (parent_id...)
    stored: tuple[str, ...] = ()  # computed values copied from the source (see vo_core STORED_COLUMNS)
    importer: str = "records"  # "records" -> import_records, "moves" -> import_moves, "payments" -> import_payments
    parent: str | None = None  # model whose rows carry these as lines (account.move.line -> account.move)
    parent_field: str | None = None  # many2one on this model that points at the parent

    def read_fields(self) -> list[str]:
        names = {*self.fields, *self.refs, *self.refs_many, *self.stored}
        return sorted(names)


SPECS: dict[str, ModelSpec] = {
    s.model: s
    for s in [
        ModelSpec("res.country", 5, ("name", "code")),
        ModelSpec("res.currency", 10, ("name", "symbol", "rounding", "active")),
        ModelSpec("res.partner", 20, ("name", "email", "phone", "vat", "is_company", "company_type", "type",
                                      "active", "ref", "street", "city", "zip"),
                  refs={"parent_id": "res.partner", "country_id": "res.country"},
                  optional_refs=frozenset({"parent_id"})),
        ModelSpec("account.account", 30, ("code", "name", "account_type", "reconcile", "active")),
        ModelSpec("account.tax.group", 35, ("name",)),
        ModelSpec("account.tax", 40, ("name", "amount", "amount_type", "type_tax_use", "price_include", "active"),
                  refs={"tax_group_id": "account.tax.group"}),
        # A tax line points at its repartition line (that is how Odoo 19 knows which tax it is): spike S1 showed the
        # link is lost if these are not synced.
        ModelSpec("account.tax.repartition.line", 45,
                  ("repartition_type", "document_type", "factor_percent", "sequence"),
                  refs={"tax_id": "account.tax", "account_id": "account.account"}),
        ModelSpec("account.journal", 50, ("name", "code", "type", "active"),
                  refs={"default_account_id": "account.account"}),
        ModelSpec(
            "account.move", 60,
            ("name", "move_type", "state", "date", "invoice_date", "invoice_date_due", "ref", "narration",
             "sequence_prefix", "sequence_number", "posted_before"),
            refs={"journal_id": "account.journal", "partner_id": "res.partner", "currency_id": "res.currency"},
            stored=("amount_untaxed", "amount_tax", "amount_total", "amount_residual", "amount_untaxed_signed",
                    "amount_tax_signed", "amount_total_signed", "amount_residual_signed", "payment_state"),
            importer="moves",
        ),
        ModelSpec(
            "account.move.line", 70,
            ("name", "display_type", "debit", "credit", "amount_currency", "quantity", "price_unit", "discount",
             "date", "sequence"),
            refs={"move_id": "account.move", "account_id": "account.account", "partner_id": "res.partner",
                  "currency_id": "res.currency", "tax_repartition_line_id": "account.tax.repartition.line",
                  "tax_group_id": "account.tax.group"},
            refs_many={"tax_ids": "account.tax"},
            stored=("amount_residual", "amount_residual_currency", "reconciled"),
            importer="moves", parent="account.move", parent_field="move_id",
        ),
        # A payment is its own record that points at its entry; the entry is already in the mirror through the moves pass.
        ModelSpec(
            "account.payment", 65,
            ("name", "state", "payment_type", "partner_type", "memo", "payment_reference", "date", "amount",
             "amount_company_currency_signed", "is_reconciled", "is_matched", "is_sent"),
            refs={"move_id": "account.move", "journal_id": "account.journal", "partner_id": "res.partner",
                  "currency_id": "res.currency", "outstanding_account_id": "account.account",
                  "destination_account_id": "account.account", "paired_internal_transfer_payment_id": "account.payment"},
            optional_refs=frozenset({"paired_internal_transfer_payment_id"}),
            importer="payments",
        ),
        ModelSpec(
            "account.partial.reconcile", 80,
            ("amount", "debit_amount_currency", "credit_amount_currency"),
            refs={"debit_move_id": "account.move.line", "credit_move_id": "account.move.line"},
        ),
    ]
}

ORDERED = sorted(SPECS.values(), key=lambda s: s.order)
