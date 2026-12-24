from odoo import models

from .tools import to_date, to_datetime


class MrpUnbuild(models.Model):
    _name = 'mrp.unbuild'
    _inherit = ['mrp.unbuild', 'axb.backdate.mixin']
    _axb_doc_type = 'mrp'

    def action_unbuild(self):
        if not self.axb_backdate:
            return super().action_unbuild()
        self.ensure_one()
        dt = self.axb_backdate
        res = super(MrpUnbuild, self.with_context(force_period_date=to_date(self.env, dt))).action_unbuild()
        if self.state == 'done':
            moves, entries, renumbered = self._axb_apply(dt)
            self._axb_log(self.create_date, dt, self.axb_remark, 'document', moves, entries, renumbered)
        return res

    def _axb_apply(self, dt):
        return self._axb_engine().redate_stock_moves(self.produce_line_ids | self.consume_line_ids, dt)

    def _axb_mass_backdate(self, value, remark=False):
        dt = to_datetime(value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for unbuild in self:
            unbuild._axb_validate(dt, remark, mass=True)
            unbuild.write({'axb_backdate': dt, 'axb_remark': remark})
            if unbuild.state == 'done':
                old = max(unbuild.produce_line_ids.mapped('date') or [unbuild.create_date])
                moves, entries, renumbered = unbuild._axb_apply(dt)
                unbuild._axb_log(old, dt, remark, 'mass', moves, entries, renumbered)
                summary['stock_moves'] += moves
                summary['entries'] += entries
            summary['documents'] += 1
        return summary
