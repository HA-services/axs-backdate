from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.tools import format_date

from .tools import DOC_TYPE_SELECTION, to_date


class BackdateLog(models.Model):
    _name = 'axb.backdate.log'
    _description = 'Backdate Log'
    _order = 'id desc'
    _rec_name = 'reference'

    reference = fields.Char('Document', required=True, readonly=True)
    doc_type = fields.Selection(DOC_TYPE_SELECTION, 'Document Type', required=True, readonly=True, index=True)
    res_model = fields.Char('Model', required=True, readonly=True, index=True)
    res_id = fields.Integer('Record ID', readonly=True, index=True)
    old_date = fields.Datetime('Previous Date and Time', readonly=True)
    new_date = fields.Datetime('Backdate Date and Time', required=True, readonly=True)
    remark = fields.Text('Remark', readonly=True)
    source = fields.Selection([
        ('document', 'On the document'),
        ('mass', 'Mass assign'),
        ('linked', 'From the source document'),
    ], 'Applied By', required=True, default='document', readonly=True)
    user_id = fields.Many2one('res.users', 'User', required=True, readonly=True, default=lambda self: self.env.user)
    company_id = fields.Many2one('res.company', 'Company', required=True, readonly=True, index=True,
                                 default=lambda self: self.env.company)
    date_only = fields.Boolean('Date Only', readonly=True, help='The document has a date, not a date and time.')
    old_display = fields.Char('Previous Date', compute='_compute_display')
    new_display = fields.Char('Backdate', compute='_compute_display')
    stock_move_count = fields.Integer('Stock Moves', readonly=True, help='Stock moves dated on the backdate.')
    account_move_count = fields.Integer('Journal Entries', readonly=True, help='Journal entries dated on the backdate.')
    renumbered = fields.Char('Renumbered Entries', readonly=True,
                             help='Journal entries whose number changed because the new date falls in another period.')

    @api.depends_context('tz', 'lang')
    @api.depends('old_date', 'new_date', 'date_only')
    def _compute_display(self):
        def show(value, date_only):
            if not value:
                return False
            if date_only:
                return format_date(self.env, to_date(self.env, value))
            local = fields.Datetime.context_timestamp(self, value)
            return '%s %s' % (format_date(self.env, local.date()), local.strftime('%H:%M'))
        for log in self:
            log.old_display = show(log.old_date, log.date_only)
            log.new_display = show(log.new_date, log.date_only)

    @api.model
    def _axb_create(self, record, doc_type, old_date, new_date, remark=False, source='document',
                    stock_moves=0, account_moves=0, renumbered=None, date_only=False):
        return self._axb_create_batch([dict(
            record=record, doc_type=doc_type, old_date=old_date, new_date=new_date, remark=remark, source=source,
            stock_moves=stock_moves, account_moves=account_moves, renumbered=renumbered, date_only=date_only)])

    @api.model
    def _axb_create_batch(self, entries):
        """Write log entries and a note in the chatter of each document that has one."""
        vals_list = []
        for entry in entries:
            record = entry['record']
            company = record.company_id if 'company_id' in record._fields and record.company_id else self.env.company
            vals_list.append({
                'reference': record.display_name or '%s,%s' % (record._name, record.id),
                'doc_type': entry['doc_type'],
                'res_model': record._name,
                'res_id': record.id,
                'old_date': entry.get('old_date') or False,
                'new_date': entry['new_date'],
                'remark': entry.get('remark') or False,
                'source': entry.get('source') or 'document',
                'user_id': self.env.user.id,
                'company_id': company.id,
                'date_only': entry.get('date_only', False),
                'stock_move_count': entry.get('stock_moves', 0),
                'account_move_count': entry.get('account_moves', 0),
                'renumbered': ', '.join('%s to %s' % pair for pair in entry.get('renumbered') or []) or False,
            })
        logs = self.sudo().create(vals_list)
        for log, entry in zip(logs, entries):
            if hasattr(entry['record'], '_message_log'):
                entry['record']._message_log(body=log._axb_message())
        return logs

    def _axb_message(self):
        self.ensure_one()
        new = self.new_display
        if self.old_date:
            body = _('Backdated to %(new)s (was %(old)s).', new=new, old=self.old_display)
        else:
            body = _('Backdated to %(new)s.', new=new)
        parts = [escape(body)]
        if self.stock_move_count or self.account_move_count:
            parts.append(escape(_('%(moves)s stock moves and %(entries)s journal entries dated on the backdate.',
                                  moves=self.stock_move_count, entries=self.account_move_count)))
        if self.renumbered:
            parts.append(escape(_('Renumbered: %s', self.renumbered)))
        if self.remark:
            parts.append(escape(_('Remark: %s', self.remark)))
        return Markup('<br/>').join(parts)

    def action_open_document(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': self.res_model,
            'res_id': self.res_id,
            'view_mode': 'form',
            'target': 'current',
        }
