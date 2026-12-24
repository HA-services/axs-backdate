from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    axb_sale_enabled = fields.Boolean(related='company_id.axb_sale_enabled', readonly=False)
    axb_sale_remark = fields.Selection(related='company_id.axb_sale_remark', readonly=False)
    axb_sale_mass = fields.Boolean(related='company_id.axb_sale_mass', readonly=False)
    axb_purchase_enabled = fields.Boolean(related='company_id.axb_purchase_enabled', readonly=False)
    axb_purchase_remark = fields.Selection(related='company_id.axb_purchase_remark', readonly=False)
    axb_purchase_mass = fields.Boolean(related='company_id.axb_purchase_mass', readonly=False)
    axb_invoice_enabled = fields.Boolean(related='company_id.axb_invoice_enabled', readonly=False)
    axb_invoice_remark = fields.Selection(related='company_id.axb_invoice_remark', readonly=False)
    axb_invoice_mass = fields.Boolean(related='company_id.axb_invoice_mass', readonly=False)
    axb_payment_enabled = fields.Boolean(related='company_id.axb_payment_enabled', readonly=False)
    axb_payment_remark = fields.Selection(related='company_id.axb_payment_remark', readonly=False)
    axb_payment_mass = fields.Boolean(related='company_id.axb_payment_mass', readonly=False)
    axb_picking_enabled = fields.Boolean(related='company_id.axb_picking_enabled', readonly=False)
    axb_picking_remark = fields.Selection(related='company_id.axb_picking_remark', readonly=False)
    axb_picking_mass = fields.Boolean(related='company_id.axb_picking_mass', readonly=False)
    axb_scrap_enabled = fields.Boolean(related='company_id.axb_scrap_enabled', readonly=False)
    axb_scrap_remark = fields.Selection(related='company_id.axb_scrap_remark', readonly=False)
    axb_scrap_mass = fields.Boolean(related='company_id.axb_scrap_mass', readonly=False)
    axb_mrp_enabled = fields.Boolean(related='company_id.axb_mrp_enabled', readonly=False)
    axb_mrp_remark = fields.Selection(related='company_id.axb_mrp_remark', readonly=False)
    axb_mrp_mass = fields.Boolean(related='company_id.axb_mrp_mass', readonly=False)
    axb_inventory_enabled = fields.Boolean(related='company_id.axb_inventory_enabled', readonly=False)
    axb_inventory_remark = fields.Selection(related='company_id.axb_inventory_remark', readonly=False)
    axb_inventory_mass = fields.Boolean(related='company_id.axb_inventory_mass', readonly=False)
    axb_sale_propagate = fields.Boolean(related='company_id.axb_sale_propagate', readonly=False)
    axb_purchase_propagate = fields.Boolean(related='company_id.axb_purchase_propagate', readonly=False)
    axb_max_days = fields.Integer(related='company_id.axb_max_days', readonly=False)
