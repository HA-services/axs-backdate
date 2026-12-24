from odoo import _, models
from odoo.exceptions import UserError

from .tools import to_date, to_datetime


class StockMove(models.Model):
    """On this version scrap is a stock move: scrap moves carry the backdate."""
    _name = 'stock.move'
    _inherit = ['stock.move', 'axb.backdate.mixin']
    _axb_doc_type = 'scrap'

    def _action_scrap(self):
        plain = self.filtered(lambda m: not m.axb_backdate)
        res = super(StockMove, plain)._action_scrap() if plain else self.env['stock.move']
        for move in self - plain:
            dt = move.axb_backdate
            res |= super(StockMove, move.with_context(force_period_date=to_date(self.env, dt)))._action_scrap()
            if move.state == 'done':
                old = move.date
                moves, entries, renumbered = self._axb_engine().redate_stock_moves(move, dt)
                move._axb_log(old, dt, move.axb_remark, 'document', moves, entries, renumbered)
        return res

    def _axb_mass_backdate(self, value, remark=False):
        if self.filtered(lambda m: not m.is_scrap):
            raise UserError(_('Mass Assign Backdate on stock moves is available for scrap moves only.'))
        dt = to_datetime(value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for move in self.filtered(lambda m: m.state != 'cancel'):
            move._axb_validate(dt, remark, mass=True)
            move.write({'axb_backdate': dt, 'axb_remark': remark})
            if move.state == 'done':
                old = move.date
                moves, entries, renumbered = self._axb_engine().redate_stock_moves(move, dt)
                move._axb_log(old, dt, remark, 'mass', moves, entries, renumbered)
                summary['stock_moves'] += moves
                summary['entries'] += entries
            summary['documents'] += 1
        return summary
