from odoo import _, models

from .tools import to_datetime


class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'axb.backdate.mixin']
    _axb_doc_type = 'purchase'

    def button_approve(self, force=False):
        dated = self.filtered(lambda o: o.axb_backdate and o.state != 'purchase')
        previous = {order.id: order.date_approve or order.date_order for order in dated}
        res = super().button_approve(force=force)
        for order in dated.filtered(lambda o: o.state in ('purchase', 'done')):
            order.write({'date_order': order.axb_backdate, 'date_approve': order.axb_backdate})
            order._axb_propagate(order.axb_backdate, order.axb_remark)
            order._axb_log(previous[order.id], order.axb_backdate, order.axb_remark)
        return res

    def _prepare_invoice(self):
        vals = super()._prepare_invoice()
        if self.axb_backdate and self.company_id.axb_purchase_propagate and self.company_id.axb_invoice_enabled:
            vals['axb_backdate'] = self._axb_day()
            vals['axb_remark'] = self.axb_remark or _('Backdated with %s', self.name)
        return vals

    def _axb_propagate(self, dt, remark, redate_done=False):
        """Give the backdate to receipts and bills. Returns (stock moves, journal entries, renumbered)."""
        self.ensure_one()
        if not self.company_id.axb_purchase_propagate:
            return 0, 0, []
        remark = remark or _('Backdated with %s', self.name)
        totals = [0, 0, []]
        if self.company_id.axb_picking_enabled:
            for picking in self.picking_ids.filtered(lambda p: p.state != 'cancel'):
                if picking.state != 'done':
                    picking.sudo().write({'axb_backdate': dt, 'axb_remark': remark})
                elif redate_done:
                    moves, entries, renumbered = picking._axb_redate_done(dt, remark, 'linked')
                    totals[0] += moves
                    totals[1] += entries
                    totals[2] += renumbered
        if self.company_id.axb_invoice_enabled:
            for move in self.invoice_ids.filtered(lambda m: m.state != 'cancel'):
                if move.state == 'draft':
                    move.sudo().write({'axb_backdate': move._axb_day(dt), 'axb_remark': remark})
                elif redate_done:
                    entries, renumbered = move._axb_redate_posted(dt, remark, 'linked')
                    totals[1] += entries
                    totals[2] += renumbered
        return tuple(totals)

    def _axb_mass_backdate(self, value, remark=False):
        dt = to_datetime(value)
        summary = {'documents': 0, 'stock_moves': 0, 'entries': 0}
        for order in self.filtered(lambda o: o.state != 'cancel'):
            order._axb_validate(dt, remark, mass=True)
            if order.state in ('draft', 'sent', 'to approve'):
                order.write({'axb_backdate': dt, 'axb_remark': remark})
                summary['documents'] += 1
                continue
            old = order.date_approve or order.date_order
            order.write({'date_order': dt, 'date_approve': dt, 'axb_backdate': dt, 'axb_remark': remark})
            moves, entries, renumbered = order._axb_propagate(dt, remark, redate_done=True)
            order._axb_log(old, dt, remark, 'mass', moves, entries, renumbered)
            summary['documents'] += 1
            summary['stock_moves'] += moves
            summary['entries'] += entries
        return summary
