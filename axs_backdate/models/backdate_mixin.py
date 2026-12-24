from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .tools import DOC_TYPES, REMARK_SELECTION, to_date, to_datetime

GROUP = 'axs_backdate.group_axb_backdate'


class BackdateMixin(models.AbstractModel):
    """Backdate fields, checks, logs and the smart button, shared by every document that can be backdated."""
    _name = 'axb.backdate.mixin'
    _description = 'Backdate Mixin'
    _axb_doc_type = False
    _axb_is_date = False   # True when the document date is a date, not a date and time

    axb_backdate = fields.Datetime(
        'Backdate', copy=False,
        help='The document is recorded on this date when it is confirmed, validated or posted, '
             'together with its stock moves and journal entries.')
    axb_remark = fields.Text('Backdate Remark', copy=False, help='Why the document is backdated. Kept in the audit log.')
    axb_allowed = fields.Boolean('Backdate Allowed', compute='_compute_axb_settings')
    axb_remark_mode = fields.Selection(REMARK_SELECTION, 'Backdate Remark Mode', compute='_compute_axb_settings')
    axb_log_count = fields.Integer('Backdate Logs', compute='_compute_axb_log_count')

    # ------------------------------------------------------------------ settings
    def _axb_company(self):
        self.ensure_one()
        return self.company_id if 'company_id' in self._fields and self.company_id else self.env.company

    def _axb_setting(self, name, company=None):
        company = company or (self._axb_company() if self else self.env.company)
        return company['axb_%s_%s' % (self._axb_doc_type, name)]

    @api.depends_context('uid', 'company')
    def _compute_axb_settings(self):
        member = self.env.user.has_group(GROUP)
        for rec in self:
            rec.axb_allowed = member and rec._axb_setting('enabled')
            rec.axb_remark_mode = rec._axb_setting('remark')

    def _compute_axb_log_count(self):
        Log = self.env['axb.backdate.log']
        for rec in self:
            rec.axb_log_count = Log.search_count([('res_model', '=', rec._name), ('res_id', '=', rec.id)]) if rec.id else 0

    def _axb_label(self):
        return next(label for code, label, _models in DOC_TYPES if code == self._axb_doc_type)

    # ------------------------------------------------------------------ checks
    def _axb_check_access(self):
        if not self.env.su and not self.env.user.has_group(GROUP):
            raise AccessError(_('You are not allowed to backdate documents. Ask an administrator for the '
                                '"Backdate Documents" access right.'))

    def _axb_validate(self, value, remark=False, company=None, mass=False):
        """Refuse a backdate that the settings do not allow. ``value`` is a date or a datetime."""
        company = company or self._axb_company()
        label = self._axb_label()
        if not self._axb_setting('enabled', company):
            raise ValidationError(_('Backdating %(documents)s is disabled for %(company)s. Enable it in Settings.',
                                    documents=label, company=company.name))
        if mass and not self._axb_setting('mass', company):
            raise ValidationError(_('Mass assign of backdates is disabled for %(documents)s in Settings.',
                                    documents=label))
        if self._axb_setting('remark', company) == 'required' and not (remark or '').strip():
            raise ValidationError(_('A remark is mandatory when backdating %s.', label))
        day = to_date(self.env, value)
        today = fields.Date.context_today(self)
        if day > today or (hasattr(value, 'hour') and value > fields.Datetime.now() + timedelta(minutes=5)):
            raise ValidationError(_('A backdate cannot be in the future.'))
        if company.axb_max_days and day < today - timedelta(days=company.axb_max_days):
            raise ValidationError(_('Backdates older than %(days)s days are not allowed for %(company)s.',
                                    days=company.axb_max_days, company=company.name))

    @api.constrains('axb_backdate', 'axb_remark')
    def _check_axb_backdate(self):
        for rec in self:
            if rec.axb_backdate:
                rec._axb_validate(rec.axb_backdate, rec.axb_remark)

    @api.model_create_multi
    def create(self, vals_list):
        if any(vals.get('axb_backdate') or vals.get('axb_remark') for vals in vals_list):
            self._axb_check_access()
        return super().create(vals_list)

    def write(self, vals):
        if 'axb_backdate' in vals or 'axb_remark' in vals:
            self._axb_check_access()
        return super().write(vals)

    # ------------------------------------------------------------------ helpers
    def _axb_day(self, value=None):
        return to_date(self.env, value if value is not None else self.axb_backdate)

    def _axb_log(self, old_date, new_date, remark=False, source='document', stock_moves=0, account_moves=0,
                 renumbered=None):
        self.ensure_one()
        return self.env['axb.backdate.log']._axb_create(
            self, self._axb_doc_type, to_datetime(old_date), to_datetime(new_date), remark, source,
            stock_moves, account_moves, renumbered, date_only=self._axb_is_date)

    def _axb_engine(self):
        return self.env['axb.backdate.engine']

    # ------------------------------------------------------------------ mass assign
    def _axb_mass_backdate(self, value, remark=False):
        """Apply a backdate to existing documents. Implemented by each document; returns a summary dict."""
        raise UserError(_('Mass assign is not available for this document.'))

    def action_axb_logs(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('axs_backdate.action_backdate_log')
        action['domain'] = [('res_model', '=', self._name), ('res_id', '=', self.id)]
        action['context'] = {'create': False}
        return action
