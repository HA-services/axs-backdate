from itertools import groupby

from odoo import api, models

from .tools import to_date, to_datetime


class StockQuant(models.Model):
    _name = 'stock.quant'
    _inherit = ['stock.quant', 'axb.backdate.mixin']
    _axb_doc_type = 'inventory'

    @api.model
    def _get_inventory_fields_create(self):
        return super()._get_inventory_fields_create() + ['axb_backdate', 'axb_remark']

    @api.model
    def _get_inventory_fields_write(self):
        return super()._get_inventory_fields_write() + ['axb_backdate', 'axb_remark']

    def _apply_inventory(self, *args, **kwargs):
        plain = self.filtered(lambda q: not q.axb_backdate)
        res = super(StockQuant, plain)._apply_inventory(*args, **kwargs) if plain else None
        dated = self - plain
        key = lambda q: (q.axb_backdate, q.axb_remark or '', bool(q.accounting_date))  # noqa: E731
        for (dt, remark, own_accounting_date), group in groupby(dated.sorted(key), key=key):
            quants = self.browse([q.id for q in group])
            last = self.env['stock.move'].sudo().search([], order='id desc', limit=1).id
            products = quants.product_id
            super(StockQuant, quants.with_context(force_period_date=to_date(self.env, dt)))._apply_inventory(
                *args, **kwargs)
            moves = self.env['stock.move'].sudo().search([
                ('id', '>', last), ('is_inventory', '=', True), ('state', '=', 'done'),
                ('product_id', 'in', products.ids)])
            # An accounting date set on the line stays the date of the journal entries.
            self.env['stock.move']._axb_inventory_backdate(moves, dt, remark, 'document',
                                                          accounting=not own_accounting_date)
            quants.exists().sudo().write({'axb_backdate': False, 'axb_remark': False})
        return res

    def _axb_mass_backdate(self, value, remark=False):
        """Set the backdate on counted lines; it is used when the adjustment is applied."""
        dt = to_datetime(value)
        for quant in self:
            quant._axb_validate(dt, remark, mass=True)
        self.write({'axb_backdate': dt, 'axb_remark': remark})
        return {'documents': len(self), 'stock_moves': 0, 'entries': 0}


class StockMove(models.Model):
    _inherit = 'stock.move'

    @api.model
    def _axb_inventory_backdate(self, moves, dt, remark, source, accounting=True):
        engine = self.env['axb.backdate.engine']
        Log = self.env['axb.backdate.log']
        for move in moves:
            old = move.date
            count, entries, renumbered = engine.redate_stock_moves(move, dt, accounting=accounting)
            if not accounting:
                entries = 0
            Log._axb_create(move, 'inventory', old, dt, remark, source, count, entries, renumbered)
