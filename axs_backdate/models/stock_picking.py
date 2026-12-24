from itertools import groupby

from odoo import models

from .tools import to_date, to_datetime


class StockPicking(models.Model):
    _name = 'stock.picking'
    _inherit = ['stock.picking', 'axb.backdate.mixin']
    _axb_doc_type = 'picking'

    def _action_done(self):
        plain = self.filtered(lambda p: not p.axb_backdate)
        dated = self - plain
        res = super(StockPicking, plain)._action_done() if plain else True
        for dt, group in groupby(dated.sorted('axb_backdate'), key=lambda p: p.axb_backdate):
            pickings = self.browse([p.id for p in group])
            super(StockPicking, pickings.with_context(force_period_date=to_date(self.env, dt)))._action_done()
            done = pickings.filtered(lambda p: p.state == 'done')
            if not done:
                continue
            old = {picking.id: picking.date_done for picking in done}
            engine = self._axb_engine()
            # One pass for all the transfers validated together: their journal entries already carry the date.
            engine.redate_stock_moves(done.move_ids, dt)
            done.sudo().write({'date_done': dt})
            entries = []
            for picking in done:
                moves = picking.move_ids.filtered(lambda m: m.state == 'done')
                entries.append(dict(
                    record=picking, doc_type=self._axb_doc_type, old_date=old[picking.id], new_date=dt,
                    remark=picking.axb_remark, stock_moves=len(moves),
                    account_moves=len(engine._stock_account_moves(moves))))
            self.env['axb.backdate.log']._axb_create_batch(entries)
        return res

    def _axb_apply(self, dt):
        self.ensure_one()
        result = self._axb_engine().redate_stock_moves(self.move_ids, dt)
        self.sudo().write({'date_done': dt})
        return result

    def _axb_redate_done(self, dt, remark, source):
        """Backdate a done transfer and log it. Returns (stock moves, journal entries, renumbered)."""
        self.ensure_one()
        old = self.date_done
        self.sudo().write({'axb_backdate': dt, 'axb_remark': remark})
        moves, entries, renumbered = self._axb_apply(dt)
        self._axb_log(old, dt, remark, source, moves, entries, renumbered)
        return moves, entries, renumbered

    def _axb_mass_backdate(self, value, remark=False):
        dt = to_datetime(value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for picking in self.filtered(lambda p: p.state != 'cancel'):
            picking._axb_validate(dt, remark, mass=True)
            if picking.state == 'done':
                moves, entries, _renumbered = picking._axb_redate_done(dt, remark, 'mass')
                summary['stock_moves'] += moves
                summary['entries'] += entries
            else:
                picking.write({'axb_backdate': dt, 'axb_remark': remark})
            summary['documents'] += 1
        return summary
