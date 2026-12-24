from odoo import fields, models

from .tools import to_date


class AccountPayment(models.Model):
    _name = 'account.payment'
    _inherit = ['account.payment', 'axb.backdate.mixin']
    _axb_doc_type = 'payment'
    _axb_is_date = True

    axb_backdate = fields.Date('Backdate', copy=False,
                               help='The payment and its journal entry are dated on this day when it is confirmed.')

    def action_post(self):
        dated = self.filtered(lambda p: p.axb_backdate and p.state == 'draft')
        previous = {payment.id: payment.date for payment in dated}
        for payment in dated:
            payment.write({'date': payment.axb_backdate})
        res = super().action_post()
        for payment in dated:
            payment._axb_log(previous[payment.id], payment.axb_backdate, payment.axb_remark,
                             account_moves=1 if payment.move_id else 0)
        return res

    def _axb_redate_posted(self, day, remark, source):
        self.ensure_one()
        old = self.date
        renumbered = []
        count = 0
        if self.move_id:
            count, renumbered = self.env['axb.backdate.engine'].redate_account_moves(self.move_id, day)
        if 'account.move' not in self._inherits:     # Odoo 18 and later: the payment has its own date
            self.sudo().with_context(skip_account_move_synchronization=True).write({'date': day})
        self.sudo().write({'axb_backdate': day, 'axb_remark': remark})
        self._axb_log(old, day, remark, source, 0, count, renumbered)
        return count, renumbered

    def _axb_mass_backdate(self, value, remark=False):
        day = to_date(self.env, value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for payment in self.filtered(lambda p: p.state not in ('cancel', 'canceled', 'rejected')):
            payment._axb_validate(day, remark, mass=True)
            if payment.state == 'draft':
                payment.write({'axb_backdate': day, 'axb_remark': remark})
            else:
                count, _renumbered = payment._axb_redate_posted(day, remark, 'mass')
                summary['entries'] += count
            summary['documents'] += 1
        return summary
