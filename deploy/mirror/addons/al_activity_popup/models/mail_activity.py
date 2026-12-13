import logging

from odoo import api, models

_logger = logging.getLogger(__name__)


class MailActivity(models.Model):
    _inherit = 'mail.activity'

    @api.model_create_multi
    def create(self, vals_list):
        activities = super().create(vals_list)
        activities._al_popup()
        return activities

    def write(self, vals):
        previous = {a.id: a.user_id.id for a in self} if 'user_id' in vals else {}
        result = super().write(vals)
        if previous:
            self.filtered(lambda a: a.user_id.id != previous[a.id])._al_popup()
        return result

    def _al_popup(self):
        """Show a sticky pop-up to the assigned user (open sessions only)."""
        if self.env.context.get('vo_sync_import'):
            return  # a to-do copied from the live Odoo: the person already got the pop-up there
        for activity in self.sudo():
            user = activity.user_id
            # No pop-up for a to-do you assign to yourself.
            if not user or user == self.env.user or user.share or not user.active:
                continue
            try:
                with self.env.cr.savepoint(flush=False):
                    # bus.bus._sendone exists in every recent Odoo; res.users._bus_send was not verified for 19.
                    self.env['bus.bus']._sendone(user.partner_id, 'simple_notification', {
                        'title': activity.summary or activity.activity_type_id.name or 'To-Do',
                        'message': activity.res_name or '',
                        'type': 'warning',
                        'sticky': True,
                    })
            except Exception:  # a pop-up problem must never undo the user's action
                _logger.warning('Pop-up failed for activity %s', activity.id, exc_info=True)
