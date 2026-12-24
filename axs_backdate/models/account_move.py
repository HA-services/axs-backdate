from odoo import fields, models

from .tools import to_date


class AccountMove(models.Model):
    _name = 'account.move'
    _inherit = ['account.move', 'axb.backdate.mixin']
    _axb_doc_type = 'invoice'
    _axb_is_date = True

    axb_backdate = fields.Date(
        'Backdate', copy=False,
        help='The invoice date and the accounting date are set to this date when the document is posted.')

    def action_post(self):
        dated = self.filtered(lambda m: m.axb_backdate and m.state == 'draft')
        previous = {}
        for move in dated:
            previous[move.id] = move.invoice_date or move.date
            engine = self.env['axb.backdate.engine']
            engine._write_dates(move, engine.account_vals(move, move.axb_backdate))
        res = super().action_post()
        for move in dated.filtered(lambda m: m.state == 'posted'):
            self.env['axb.backdate.engine'].check_posted_date(move, move.axb_backdate)
            move._axb_log(previous[move.id], move.axb_backdate, move.axb_remark, account_moves=1)
        return res

    def _axb_redate_posted(self, value, remark, source):
        """Backdate a posted entry and log it. Returns (entries updated, renumbered)."""
        self.ensure_one()
        day = to_date(self.env, value)
        old = self.invoice_date or self.date
        count, renumbered = self.env['axb.backdate.engine'].redate_account_moves(self, day)
        self.sudo().write({'axb_backdate': day, 'axb_remark': remark})
        self._axb_log(old, day, remark, source, 0, count, renumbered)
        return count, renumbered

    def _axb_mass_backdate(self, value, remark=False):
        day = to_date(self.env, value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for move in self.filtered(lambda m: m.state != 'cancel'):
            move._axb_validate(day, remark, mass=True)
            if move.state == 'draft':
                move.write({'axb_backdate': day, 'axb_remark': remark})
            else:
                count, _renumbered = move._axb_redate_posted(day, remark, 'mass')
                summary['entries'] += count
            summary['documents'] += 1
        return summary
