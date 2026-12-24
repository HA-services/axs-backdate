from odoo import fields, models

from .tools import REMARK_SELECTION


class ResCompany(models.Model):
    _inherit = 'res.company'

    axb_sale_enabled = fields.Boolean('Backdate Sales Orders', default=True)
    axb_sale_remark = fields.Selection(REMARK_SELECTION, 'Remark for Sales Orders', default='optional', required=True)
    axb_sale_mass = fields.Boolean('Mass Assign for Sales Orders', default=True)
    axb_purchase_enabled = fields.Boolean('Backdate Purchase Orders', default=True)
    axb_purchase_remark = fields.Selection(REMARK_SELECTION, 'Remark for Purchase Orders', default='optional', required=True)
    axb_purchase_mass = fields.Boolean('Mass Assign for Purchase Orders', default=True)
    axb_invoice_enabled = fields.Boolean('Backdate Invoices and Bills', default=True)
    axb_invoice_remark = fields.Selection(REMARK_SELECTION, 'Remark for Invoices and Bills', default='optional', required=True)
    axb_invoice_mass = fields.Boolean('Mass Assign for Invoices and Bills', default=True)
    axb_payment_enabled = fields.Boolean('Backdate Payments', default=True)
    axb_payment_remark = fields.Selection(REMARK_SELECTION, 'Remark for Payments', default='optional', required=True)
    axb_payment_mass = fields.Boolean('Mass Assign for Payments', default=True)
    axb_picking_enabled = fields.Boolean('Backdate Transfers', default=True)
    axb_picking_remark = fields.Selection(REMARK_SELECTION, 'Remark for Transfers', default='optional', required=True)
    axb_picking_mass = fields.Boolean('Mass Assign for Transfers', default=True)
    axb_scrap_enabled = fields.Boolean('Backdate Scrap Orders', default=True)
    axb_scrap_remark = fields.Selection(REMARK_SELECTION, 'Remark for Scrap Orders', default='optional', required=True)
    axb_scrap_mass = fields.Boolean('Mass Assign for Scrap Orders', default=True)
    axb_mrp_enabled = fields.Boolean('Backdate Manufacturing', default=True)
    axb_mrp_remark = fields.Selection(REMARK_SELECTION, 'Remark for Manufacturing', default='optional', required=True)
    axb_mrp_mass = fields.Boolean('Mass Assign for Manufacturing', default=True)
    axb_inventory_enabled = fields.Boolean('Backdate Inventory Adjustments', default=True)
    axb_inventory_remark = fields.Selection(REMARK_SELECTION, 'Remark for Inventory Adjustments', default='optional', required=True)
    axb_inventory_mass = fields.Boolean('Mass Assign for Inventory Adjustments', default=True)
    axb_sale_propagate = fields.Boolean(
        'Use the Sales Order Backdate on Deliveries and Invoices', default=True,
        help='Deliveries and invoices created from a backdated sales order get the same backdate.')
    axb_purchase_propagate = fields.Boolean(
        'Use the Purchase Order Backdate on Receipts and Bills', default=True,
        help='Receipts and bills created from a backdated purchase order get the same backdate.')
    axb_max_days = fields.Integer(
        'Maximum Days in the Past', default=0,
        help='Backdates older than this number of days are refused. 0 means no limit.')
