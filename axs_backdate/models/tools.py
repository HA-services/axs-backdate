import odoo
from odoo import fields

MAJOR = int(odoo.release.version_info[0])

# (code, label, model names): one settings block per document type.
DOC_TYPES = [
    ('sale', 'Sales Orders', ['sale.order']),
    ('purchase', 'Purchase Orders', ['purchase.order']),
    ('invoice', 'Invoices and Bills', ['account.move']),
    ('payment', 'Payments', ['account.payment']),
    ('picking', 'Transfers', ['stock.picking']),
    ('scrap', 'Scrap Orders', ['stock.scrap']),
    ('mrp', 'Manufacturing', ['mrp.production', 'mrp.unbuild']),
    ('inventory', 'Inventory Adjustments', ['stock.quant', 'stock.move']),
]
DOC_TYPE_SELECTION = [(code, label) for code, label, _models in DOC_TYPES]
REMARK_SELECTION = [('none', 'Not used'), ('optional', 'Optional'), ('required', 'Mandatory')]


def to_datetime(value):
    """A date or datetime value as a naive UTC datetime (dates at noon so no time zone moves the day)."""
    if not value:
        return False
    if isinstance(value, str):
        value = fields.Datetime.to_datetime(value) if len(value) > 10 else fields.Date.to_date(value)
    if not hasattr(value, 'hour'):
        return fields.Datetime.to_datetime(value).replace(hour=12)
    return value


def to_date(env, value):
    """The calendar day of a datetime in the user's time zone."""
    if not value:
        return False
    if not hasattr(value, 'hour'):
        return value
    return fields.Datetime.context_timestamp(env.user, value).date()
