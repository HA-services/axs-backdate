from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..models.tools import REMARK_SELECTION, to_datetime

MODELS = ['sale.order', 'purchase.order', 'account.move', 'account.payment', 'stock.picking', 'stock.scrap',
          'mrp.production', 'mrp.unbuild', 'stock.quant']


class MassBackdate(models.TransientModel):
    _name = 'axb.mass.backdate'
    _description = 'Mass Assign Backdate'

    res_model = fields.Char(required=True, readonly=True)
    res_ids = fields.Char(required=True, readonly=True)
    record_count = fields.Integer('Selected Documents', readonly=True)
    document_label = fields.Char('Documents', readonly=True)
    is_date = fields.Boolean(readonly=True)
    backdate = fields.Datetime('Backdate')
    backdate_day = fields.Date('Backdate Date')
    remark = fields.Text('Remark')
    remark_mode = fields.Selection(REMARK_SELECTION, readonly=True)
    summary = fields.Text('What Happens', readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        model = self.env.context.get('active_model')
        ids = self.env.context.get('active_ids') or []
        if model not in MODELS:
            raise UserError(_('Mass assign is not available for this document.'))
        if not ids:
            raise UserError(_('Select at least one document.'))
        records = self.env[model].browse(ids).exists()
        if hasattr(records, 'check_access'):
            records.check_access('write')
        else:
            records.check_access_rights('write')
            records.check_access_rule('write')
        records._axb_check_access()
        companies = records.mapped('company_id') if 'company_id' in records._fields else self.env.company
        for company in companies or self.env.company:
            if not records._axb_setting('enabled', company):
                raise UserError(_('Backdating %(documents)s is disabled for %(company)s in Settings.',
                                  documents=records._axb_label(), company=company.name))
            if not records._axb_setting('mass', company):
                raise UserError(_('Mass assign is disabled for %(documents)s in Settings.',
                                  documents=records._axb_label()))
        modes = {records._axb_setting('remark', company) for company in companies or self.env.company}
        mode = 'required' if 'required' in modes else 'optional' if 'optional' in modes else 'none'
        res.update({
            'res_model': model,
            'res_ids': ','.join(str(i) for i in records.ids),
            'record_count': len(records),
            'document_label': records._axb_label(),
            'is_date': records._axb_is_date,
            'remark_mode': mode,
            'summary': self._summary(records),
        })
        return res

    @api.model
    def _summary(self, records):
        notes = {
            'sale.order': _('Confirmed orders get the new order date. With linked documents enabled in Settings, '
                            'their deliveries and invoices are backdated too. Quotations get the backdate for '
                            'their confirmation.'),
            'purchase.order': _('Confirmed orders get the new confirmation date. With linked documents enabled in '
                                'Settings, their receipts and bills are backdated too. Requests for quotation get '
                                'the backdate for their confirmation.'),
            'account.move': _('Posted entries get the new invoice and accounting date; Odoo renumbers an entry when '
                              'the date falls in another numbering period. Drafts get it when posted.'),
            'account.payment': _('Confirmed payments and their journal entries get the new date. Drafts get it when '
                                 'confirmed.'),
            'stock.picking': _('Done transfers, their stock moves, valuation and journal entries get the new date. '
                               'Other transfers get it when validated.'),
            'stock.scrap': _('Done scrap orders, their stock moves, valuation and journal entries get the new date. '
                             'Drafts get it when validated.'),
            'mrp.production': _('Done manufacturing orders, their component and finished product moves, valuation '
                                'and journal entries get the new date. Other orders get it when marked as done.'),
            'mrp.unbuild': _('Done unbuild orders and their stock moves get the new date. Drafts get it when '
                             'unbuilt.'),
            'stock.quant': _('The counted lines get the backdate. When the adjustment is applied, its stock moves, '
                             'valuation and journal entries are recorded on that date.'),
        }
        return notes[records._name]

    def _records(self):
        return self.env[self.res_model].browse([int(i) for i in self.res_ids.split(',') if i]).exists()

    def action_apply(self):
        self.ensure_one()
        value = self.backdate_day if self.is_date else self.backdate
        if not value:
            raise UserError(_('Enter the backdate.'))
        records = self._records()
        records._axb_check_access()
        summary = records._axb_mass_backdate(value if self.is_date else to_datetime(value), self.remark or False)
        message = _('%(count)s documents backdated.', count=summary['documents'])
        if summary['stock_moves'] or summary['entries']:
            message += ' ' + _('%(moves)s stock moves and %(entries)s journal entries updated.',
                               moves=summary['stock_moves'], entries=summary['entries'])
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Backdate applied'),
                'message': message,
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
