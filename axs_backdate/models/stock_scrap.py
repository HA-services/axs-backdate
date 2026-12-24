from odoo import models

from .tools import to_date, to_datetime


class StockScrap(models.Model):
    _name = 'stock.scrap'
    _inherit = ['stock.scrap', 'axb.backdate.mixin']
    _axb_doc_type = 'scrap'

    def do_scrap(self):
        plain = self.filtered(lambda s: not s.axb_backdate)
        res = super(StockScrap, plain).do_scrap() if plain else True
        for scrap in self - plain:
            super(StockScrap, scrap.with_context(force_period_date=to_date(self.env, scrap.axb_backdate))).do_scrap()
            if scrap.state == 'done':
                old = scrap.date_done
                moves, entries, renumbered = scrap._axb_apply(scrap.axb_backdate)
                scrap._axb_log(old, scrap.axb_backdate, scrap.axb_remark, 'document', moves, entries, renumbered)
        return res

    def _axb_moves(self):
        return self.move_ids if 'move_ids' in self._fields else self.move_id

    def _axb_apply(self, dt):
        result = self._axb_engine().redate_stock_moves(self._axb_moves(), dt)
        self.sudo().write({'date_done': dt})
        return result

    def _axb_mass_backdate(self, value, remark=False):
        dt = to_datetime(value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for scrap in self:
            scrap._axb_validate(dt, remark, mass=True)
            scrap.write({'axb_backdate': dt, 'axb_remark': remark})
            if scrap.state == 'done':
                old = scrap.date_done
                moves, entries, renumbered = scrap._axb_apply(dt)
                scrap._axb_log(old, dt, remark, 'mass', moves, entries, renumbered)
                summary['stock_moves'] += moves
                summary['entries'] += entries
            summary['documents'] += 1
        return summary
