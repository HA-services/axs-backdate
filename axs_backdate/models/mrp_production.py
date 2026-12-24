from odoo import models

from .tools import to_date, to_datetime


class MrpProduction(models.Model):
    _name = 'mrp.production'
    _inherit = ['mrp.production', 'axb.backdate.mixin']
    _axb_doc_type = 'mrp'

    def _post_inventory(self, cancel_backorder=False):
        plain = self.filtered(lambda p: not p.axb_backdate)
        res = super(MrpProduction, plain)._post_inventory(cancel_backorder=cancel_backorder) if plain else True
        for production in self - plain:
            day = to_date(self.env, production.axb_backdate)
            super(MrpProduction, production.with_context(force_period_date=day))._post_inventory(
                cancel_backorder=cancel_backorder)
        return res

    def button_mark_done(self):
        dated = self.filtered('axb_backdate')
        res = super().button_mark_done()
        for production in dated.filtered(lambda p: p.state == 'done'):
            old = production.date_finished
            moves, entries, renumbered = production._axb_apply(production.axb_backdate)
            production._axb_log(old, production.axb_backdate, production.axb_remark, 'document', moves, entries,
                                renumbered)
        return res

    def _axb_apply(self, dt):
        self.ensure_one()
        result = self._axb_engine().redate_stock_moves(self.move_raw_ids | self.move_finished_ids, dt)
        vals = {'date_finished': dt}
        if self.date_planned_start and self.date_planned_start > dt:
            vals['date_planned_start'] = dt
        self.sudo().with_context(force_date=True).write(vals)
        return result

    def _axb_mass_backdate(self, value, remark=False):
        dt = to_datetime(value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for production in self.filtered(lambda p: p.state != 'cancel'):
            production._axb_validate(dt, remark, mass=True)
            production.write({'axb_backdate': dt, 'axb_remark': remark})
            if production.state == 'done':
                old = production.date_finished
                moves, entries, renumbered = production._axb_apply(dt)
                production._axb_log(old, dt, remark, 'mass', moves, entries, renumbered)
                summary['stock_moves'] += moves
                summary['entries'] += entries
            summary['documents'] += 1
        return summary
