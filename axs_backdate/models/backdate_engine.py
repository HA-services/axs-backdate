from odoo import _, api, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import format_date

from .tools import to_date


class BackdateEngine(models.AbstractModel):
    """Moves already done documents to a new date: stock moves, move lines, valuation and journal entries."""
    _name = 'axb.backdate.engine'
    _description = 'Backdate Engine'

    # ------------------------------------------------------------------ stock
    @api.model
    def _stock_account_moves(self, moves):
        if 'account_move_ids' in moves._fields:        # Odoo 16 to 18
            return moves.sudo().account_move_ids
        if 'account_move_id' in moves._fields:         # Odoo 19 and later
            return moves.sudo().account_move_id
        return self.env['account.move']

    @api.model
    def redate_stock_moves(self, moves, dt, accounting=True):
        """Set the date of done stock moves and everything derived from them.

        Returns (stock moves updated, journal entries updated, [(old number, new number)]).
        """
        moves = moves.filtered(lambda m: m.state == 'done')
        if not moves:
            return 0, 0, []
        moves.sudo().write({'date': dt})
        moves.sudo().move_line_ids.write({'date': dt})
        if 'stock_valuation_layer_ids' in moves._fields:
            # Valuation layers are dated by their creation date, which the ORM never writes.
            layers = moves.sudo().stock_valuation_layer_ids
            if layers:
                layers.flush_recordset()
                self.env.cr.execute('UPDATE stock_valuation_layer SET create_date = %s WHERE id IN %s',
                                    (dt, tuple(layers.ids)))
                layers.invalidate_recordset(['create_date'])
        entries, renumbered = self.env['account.move'], []
        if accounting:
            entries = self._stock_account_moves(moves)
            count, renumbered = self.redate_account_moves(entries, to_date(self.env, dt))
            return len(moves), count, renumbered
        return len(moves), 0, []

    # ------------------------------------------------------------------ accounting
    @api.model
    def _write_dates(self, move, vals):
        """Write the dates; when the number belongs to another period, let Odoo number the entry again."""
        try:
            with self.env.cr.savepoint():
                move.write(vals)
        except ValidationError:
            # Posted entries check their number against the date when it is written.
            move.write(dict(vals, name='/'))
            if move.state == 'posted':
                move._compute_name()
            return
        # Drafts are checked only when posted: clear a number that no longer matches the date.
        if move.state == 'draft' and move.name and move.name != '/' and not move._sequence_matches_date():
            move.write({'name': '/'})

    @api.model
    def account_vals(self, move, day, invoice_date=True):
        """The values that put an entry on ``day``."""
        vals = {'date': day}
        if invoice_date and move.is_invoice(include_receipts=True):
            vals['invoice_date'] = day
            old_day = move.invoice_date or move.date
            matched = any(line.matched_debit_ids or line.matched_credit_ids for line in move.line_ids)
            if not move.invoice_payment_term_id and move.invoice_date_due and old_day and not matched:
                # Without payment terms Odoo keeps the due date: move it by the same number of days.
                vals['invoice_date_due'] = move.invoice_date_due + (day - old_day)
        return vals

    @api.model
    def check_posted_date(self, move, day):
        """Odoo posts an entry dated in a locked period on the next open date: refuse that silent change."""
        if move.date != day:
            raise UserError(_(
                '%(entry)s cannot be dated %(day)s: that period is locked for posting. Odoo would have used '
                '%(open)s instead. Change the lock dates in Accounting settings or choose another date.',
                entry=move.display_name, day=format_date(self.env, day), open=format_date(self.env, move.date)))

    @api.model
    def redate_account_moves(self, entries, day, invoice_date=True):
        """Move journal entries to ``day``. Lock dates and secured journals stay enforced by Odoo.

        Unreconciled posted entries are reset to draft and posted again, so taxes, rates and due dates follow
        the new date. Reconciled entries keep their matching: only their dates change, which is possible only
        when no foreign currency is involved (amounts would otherwise change under the matching).
        Returns (entries dated on ``day``, [(old number, new number)]).
        """
        count, renumbered = 0, []
        for move in entries.sudo():
            if move.state == 'cancel':
                continue
            vals = self.account_vals(move, day, invoice_date)
            if move.date == day and (not vals.get('invoice_date') or move.invoice_date == day):
                count += 1   # already on the backdate (created with it)
                continue
            old_name = move.name
            if move.state == 'draft':
                self._write_dates(move, vals)
            elif not any(line.matched_debit_ids or line.matched_credit_ids for line in move.line_ids):
                move.button_draft()
                self._write_dates(move, vals)
                move.action_post()
                self.check_posted_date(move, day)
            else:
                company_currency = move.company_id.currency_id
                if any(line.currency_id and line.currency_id != company_currency for line in move.line_ids):
                    raise UserError(_(
                        '%s is matched with payments in a foreign currency. Changing its date would change its '
                        'amounts under the matching. Unreconcile it first, backdate it, then reconcile it again.',
                        move.display_name))
                self._write_dates(move.with_context(skip_readonly_check=True), vals)
                # Analytic lines are created at posting; this entry is not posted again, so move them too.
                move.line_ids.analytic_line_ids.write({'date': day})
            count += 1
            if old_name and old_name != '/' and move.name != old_name:
                renumbered.append((old_name, move.name))
        return count, renumbered
