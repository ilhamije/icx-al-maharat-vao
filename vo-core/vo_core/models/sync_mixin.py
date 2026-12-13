"""Sync fields on every synced model (plan v2.1, section 05, "Sync fields")."""

from odoo import fields, models

# Phase 1 models: masters, accounting, reconciliation (docs: plans/sync-design.md in the client folder section 4).
PHASE1 = [
    "res.country",
    "res.currency",
    "res.partner",
    "res.partner.bank",
    "account.account",
    "account.journal",
    "account.tax",
    "account.tax.group",
    "account.tax.repartition.line",
    "account.move",
    "account.move.line",
    "account.payment",
    "account.partial.reconcile",
    "account.full.reconcile",
]

# To-dos are copied too (mail.activity), but they are not part of the books: no proof count, and a to-do that was done in the
# source is deleted here instead of being flagged. See VoImporter.import_activities.
ACTIVITY_MODEL = "mail.activity"


class VoSyncMixin(models.AbstractModel):
    _name = "vo.sync.mixin"
    _description = "Fields that trace a record back to the source database"

    x_source_id = fields.Integer("Source ID", index=True, copy=False)
    x_source_write_date = fields.Datetime("Source write date", copy=False)
    x_sync_batch_id = fields.Integer("Sync batch", copy=False)
    x_source_extra = fields.Json("Source-only fields", copy=False)
    x_source_deleted_at = fields.Datetime("Deleted in source at", copy=False)


# Explicit classes, not generated ones: Odoo derives the model name from the class and a generated
# class made a second model with the same many2many tables.
class ResCountry(models.Model):
    _inherit = ["res.country", "vo.sync.mixin"]


class ResCurrency(models.Model):
    _inherit = ["res.currency", "vo.sync.mixin"]


class ResPartner(models.Model):
    _inherit = ["res.partner", "vo.sync.mixin"]


class ResPartnerBank(models.Model):
    _inherit = ["res.partner.bank", "vo.sync.mixin"]


class AccountAccount(models.Model):
    _inherit = ["account.account", "vo.sync.mixin"]


class AccountJournal(models.Model):
    _inherit = ["account.journal", "vo.sync.mixin"]


class AccountTax(models.Model):
    _inherit = ["account.tax", "vo.sync.mixin"]


class AccountTaxGroup(models.Model):
    _inherit = ["account.tax.group", "vo.sync.mixin"]


class AccountTaxRepartitionLine(models.Model):
    _inherit = ["account.tax.repartition.line", "vo.sync.mixin"]


class AccountMove(models.Model):
    _inherit = ["account.move", "vo.sync.mixin"]


class AccountMoveLine(models.Model):
    _inherit = ["account.move.line", "vo.sync.mixin"]


class AccountPayment(models.Model):
    _inherit = ["account.payment", "vo.sync.mixin"]


class AccountPartialReconcile(models.Model):
    _inherit = ["account.partial.reconcile", "vo.sync.mixin"]


class AccountFullReconcile(models.Model):
    _inherit = ["account.full.reconcile", "vo.sync.mixin"]


class MailActivity(models.Model):
    _inherit = ["mail.activity", "vo.sync.mixin"]


class VoSourceRecord(models.Model):
    """Stands in, in the mirror, for a record of the source that the mirror does not hold (the client's own cash request, a
    shipment, an employee...), so a to-do on it can be shown with the right name. It carries nothing else: no data of the record."""

    _name = "vo.source.record"
    _description = "Reference to a source record the mirror does not copy"
    _inherit = ["mail.thread", "mail.activity.mixin"]  # creating a to-do subscribes the assignee as a follower: needs mail.thread
    _rec_name = "name"

    name = fields.Char(required=True)
    source_model = fields.Char(required=True, index=True)
    source_res_id = fields.Integer(required=True, index=True)
    # one reference per (source_model, source_res_id): kept by VoImporter.import_activities, not by a database constraint
