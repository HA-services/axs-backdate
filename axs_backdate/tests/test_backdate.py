from datetime import date, datetime, timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase

from odoo.addons.axs_backdate.models.tools import MAJOR


@tagged('post_install', '-at_install', 'axs_backdate')
class TestBackdate(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.env.company
        cls.company.write({'axb_max_days': 0})
        cls.categ = cls.env['product.category'].create({
            'name': 'Backdate Auto', 'property_valuation': 'real_time', 'property_cost_method': 'standard'})
        cls.product = cls._storable('Backdate Widget', 10.0)
        cls.component = cls._storable('Backdate Part', 2.0)
        cls.partner = cls.env['res.partner'].create({'name': 'Backdate Customer'})
        cls.vendor = cls.env['res.partner'].create({'name': 'Backdate Vendor'})
        cls.stock = cls.env.ref('stock.stock_location_stock')
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.company.id)], limit=1)
        cls.env['stock.quant']._update_available_quantity(cls.product, cls.stock, 100)
        cls.env['stock.quant']._update_available_quantity(cls.component, cls.stock, 100)
        cls.past = (fields.Datetime.now() - timedelta(days=40)).replace(hour=9, minute=30, second=0, microsecond=0)
        cls.past_day = fields.Datetime.context_timestamp(cls.env.user, cls.past).date()
        cls.user = cls.env['res.users'].create({
            'name': 'Backdate Clerk', 'login': 'backdate_clerk', 'email': 'clerk@example.com',
            cls._groups_field(): [Command.set([cls.env.ref('base.group_user').id, cls.env.ref('sales_team.group_sale_salesman').id,
                                               cls.env.ref('stock.group_stock_user').id])]})

    @classmethod
    def _groups_field(cls):
        return 'group_ids' if 'group_ids' in cls.env['res.users']._fields else 'groups_id'

    @classmethod
    def _storable(cls, name, cost):
        vals = {'name': name, 'standard_price': cost, 'list_price': cost * 2, 'categ_id': cls.categ.id}
        if MAJOR >= 18:
            vals.update(type='consu', is_storable=True)
        else:
            vals['type'] = 'product'
        return cls.env['product.product'].create(vals)

    # ------------------------------------------------------------------ helpers
    def _process(self, picking):
        for move in picking.move_ids:
            if 'quantity_done' in move._fields:
                move.quantity_done = move.product_uom_qty
            else:
                move.quantity = move.product_uom_qty
                move.picked = True
        res = picking.button_validate()
        if isinstance(res, dict) and res.get('res_model'):
            wizard = self.env[res['res_model']].with_context(res['context']).create({})
            wizard.process()
        self.assertEqual(picking.state, 'done')

    def _move_vals(self, qty, destination):
        Move = self.env['stock.move']
        vals = {'product_id': self.product.id, 'product_uom_qty': qty, 'location_id': self.stock.id,
                'location_dest_id': destination.id}
        vals['uom_id' if 'uom_id' in Move._fields else 'product_uom'] = self.product.uom_id.id
        if 'name' in Move._fields:
            vals['name'] = self.product.name
        return vals

    def _entries(self, moves):
        engine = self.env['axb.backdate.engine']
        return engine._stock_account_moves(moves)

    def _logs(self, record):
        return self.env['axb.backdate.log'].search([('res_model', '=', record._name), ('res_id', '=', record.id)])

    def _invoice(self, move_type='out_invoice', partner=None, currency=None, day=None):
        vals = {
            'move_type': move_type,
            'partner_id': (partner or self.partner).id,
            'invoice_date': day or fields.Date.context_today(self.env.user),
            'invoice_line_ids': [Command.create({'name': 'Service', 'quantity': 1, 'price_unit': 100.0,
                                                 'tax_ids': [Command.clear()]})],
        }
        if currency:
            vals['currency_id'] = currency.id
        return self.env['account.move'].create(vals)

    def _pay(self, invoice):
        register = self.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=invoice.ids).create({})
        register._create_payments()
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))

    # ------------------------------------------------------------------ settings and access
    def test_01_checks(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        with self.assertRaises(AccessError):
            order.with_user(self.user).write({'axb_backdate': self.past})
        with self.assertRaises(AccessError):
            order.with_user(self.user).write({'axb_remark': 'Not allowed', 'axb_backdate': False})
        with self.assertRaises(ValidationError):
            order.write({'axb_backdate': fields.Datetime.now() + timedelta(days=2)})
        self.company.axb_max_days = 10
        with self.assertRaises(ValidationError):
            order.write({'axb_backdate': self.past})
        self.company.axb_max_days = 0
        self.company.axb_sale_remark = 'required'
        with self.assertRaises(ValidationError):
            order.write({'axb_backdate': self.past})
        order.write({'axb_backdate': self.past, 'axb_remark': 'Signed on paper last month'})
        self.company.axb_sale_enabled = False
        with self.assertRaises(ValidationError):
            order.write({'axb_remark': 'Changed'})
        order.invalidate_recordset()
        self.assertFalse(order.axb_allowed)
        self.company.axb_sale_enabled = True
        order.invalidate_recordset()
        self.assertTrue(order.axb_allowed)
        self.assertEqual(order.axb_remark_mode, 'required')

    # ------------------------------------------------------------------ sales flow
    def test_02_sale_order_delivery_invoice(self):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'axb_backdate': self.past, 'axb_remark': 'Phone order',
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 3})]})
        order.action_confirm()
        self.assertEqual(order.date_order, self.past)
        picking = order.picking_ids
        self.assertEqual(picking.axb_backdate, self.past)
        self._process(picking)
        self.assertEqual(picking.date_done, self.past)
        self.assertTrue(all(move.date == self.past for move in picking.move_ids))
        self.assertTrue(all(line.date == self.past for line in picking.move_line_ids))
        entries = self._entries(picking.move_ids)
        if MAJOR <= 18:   # later versions post stock valuation at invoicing or closing, not on transfers
            self.assertTrue(entries)
        self.assertTrue(all(entry.date == self.past_day for entry in entries))
        if 'stock_valuation_layer_ids' in picking.move_ids._fields:
            self.assertTrue(picking.move_ids.stock_valuation_layer_ids)
            self.assertTrue(all(layer.create_date == self.past for layer in picking.move_ids.stock_valuation_layer_ids))
        invoice = order._create_invoices()
        self.assertEqual(invoice.axb_backdate, self.past_day)
        invoice.action_post()
        self.assertEqual(invoice.invoice_date, self.past_day)
        self.assertEqual(invoice.date, self.past_day)
        if not invoice.invoice_payment_term_id:
            self.assertEqual(invoice.invoice_date_due, self.past_day)
        self.assertEqual(self._logs(invoice).account_move_count, 1)
        self.assertEqual(len(self._logs(order)), 1)
        self.assertEqual(len(self._logs(picking)), 1)
        self.assertEqual(len(self._logs(invoice)), 1)
        self.assertEqual(self._logs(picking).stock_move_count, len(picking.move_ids))
        self.assertEqual(order.axb_log_count, 1)
        self.assertTrue(any('Backdated to' in (message.body or '') for message in order.message_ids))

    def test_03_purchase_receipt_bill(self):
        self.company.axb_purchase_propagate = True
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'axb_backdate': self.past,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 5, 'price_unit': 10})]})
        order.button_confirm()
        self.assertEqual(order.date_approve, self.past)
        receipt = order.picking_ids
        self.assertEqual(receipt.axb_backdate, self.past)
        before = self.product.with_context(to_date=self.past - timedelta(days=1)).qty_available
        self._process(receipt)
        self.assertEqual(receipt.date_done, self.past)
        entries = self._entries(receipt.move_ids)
        if MAJOR <= 18:
            self.assertTrue(entries)
        self.assertTrue(all(entry.date == self.past_day for entry in entries))
        # The stock history follows the backdate: the quantity is there from that day, not before.
        self.assertEqual(self.product.with_context(to_date=self.past - timedelta(days=1)).qty_available, before)
        self.assertEqual(self.product.with_context(to_date=self.past + timedelta(hours=1)).qty_available, before + 5)
        order.action_create_invoice()
        bill = order.invoice_ids
        self.assertEqual(bill.axb_backdate, self.past_day)
        bill.action_post()
        self.assertEqual(bill.invoice_date, self.past_day)

    def test_04_linked_documents_off(self):
        self.company.axb_sale_propagate = False
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id, 'axb_backdate': self.past,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 1})]})
        order.action_confirm()
        self.assertEqual(order.date_order, self.past)
        self.assertFalse(order.picking_ids.axb_backdate)

    # ------------------------------------------------------------------ accounting
    def test_05_invoice_and_payment(self):
        invoice = self._invoice()
        invoice.write({'axb_backdate': self.past_day, 'axb_remark': 'Late entry'})
        invoice.action_post()
        self.assertEqual((invoice.invoice_date, invoice.date), (self.past_day, self.past_day))
        journal = self.env['account.journal'].search([('type', '=', 'bank'), ('company_id', '=', self.company.id)], limit=1)
        payment = self.env['account.payment'].create({
            'payment_type': 'inbound', 'partner_type': 'customer', 'partner_id': self.partner.id,
            'amount': 100.0, 'journal_id': journal.id, 'axb_backdate': self.past_day})
        payment.action_post()
        self.assertEqual(payment.date, self.past_day)
        if payment.move_id:
            self.assertEqual(payment.move_id.date, self.past_day)
        self.assertEqual(len(self._logs(payment)), 1)

    def test_06_mass_posted_paid_invoice_renumbered(self):
        invoice = self._invoice()
        invoice.action_post()
        self._pay(invoice)
        old_name = invoice.name
        last_year = date(fields.Date.today().year - 1, 11, 20)
        wizard = self.env['axb.mass.backdate'].with_context(active_model='account.move', active_ids=invoice.ids).create(
            {'backdate_day': last_year, 'remark': 'Belongs to last year'})
        self.assertTrue(wizard.is_date)
        result = wizard.action_apply()
        self.assertEqual(result['tag'], 'display_notification')
        self.assertEqual((invoice.invoice_date, invoice.date), (last_year, last_year))
        self.assertEqual(invoice.state, 'posted')
        self.assertIn(invoice.payment_state, ('paid', 'in_payment'))
        self.assertNotEqual(invoice.name, old_name)
        self.assertIn(str(last_year.year), invoice.name)
        log = self._logs(invoice)
        self.assertEqual(log.source, 'mass')
        self.assertIn(old_name, log.renumbered)

    def test_07_mass_unpaid_invoice_same_period(self):
        invoice = self._invoice()
        invoice.action_post()
        name = invoice.name
        day = fields.Date.today().replace(day=1)
        invoice._axb_mass_backdate(day, 'Start of month')
        self.assertEqual(invoice.date, day)
        self.assertEqual(invoice.name, name)
        self.assertEqual(invoice.state, 'posted')
        self.assertEqual(invoice.invoice_date_due, day)

    def test_08_lock_date_respected(self):
        invoice = self._invoice()
        invoice.action_post()
        lock = date(fields.Date.today().year - 3, 12, 31)
        self.company.sudo().fiscalyear_lock_date = lock
        with self.assertRaises(UserError):
            invoice._axb_mass_backdate(lock - timedelta(days=10), False)
        draft = self._invoice()
        draft.write({'axb_backdate': lock - timedelta(days=10)})
        with self.assertRaises(UserError):
            draft.action_post()

    def test_09_foreign_currency_matched_blocked(self):
        currency = self.env['res.currency'].with_context(active_test=False).search(
            [('id', '!=', self.company.currency_id.id)], limit=1)
        currency.active = True
        self.env['res.currency.rate'].create({'currency_id': currency.id, 'rate': 2.0,
                                              'name': fields.Date.today() - timedelta(days=400),
                                              'company_id': self.company.id})
        invoice = self._invoice(currency=currency)
        invoice.action_post()
        self._pay(invoice)
        with self.assertRaises(UserError):
            invoice._axb_mass_backdate(self.past_day, False)

    # ------------------------------------------------------------------ inventory
    def test_10_mass_done_picking(self):
        picking = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.out_type_id.id, 'partner_id': self.partner.id,
            'location_id': self.stock.id, 'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            'move_ids': [Command.create(self._move_vals(2, self.env.ref('stock.stock_location_customers')))]})
        picking.action_confirm()
        self._process(picking)
        wizard = self.env['axb.mass.backdate'].with_context(active_model='stock.picking', active_ids=picking.ids).create(
            {'backdate': self.past})
        wizard.action_apply()
        self.assertEqual(picking.date_done, self.past)
        self.assertEqual(picking.move_ids.date, self.past)
        self.assertTrue(all(entry.date == self.past_day for entry in self._entries(picking.move_ids)))
        self.assertEqual(self._logs(picking).source, 'mass')

    def test_11_scrap(self):
        if 'stock.scrap' in self.env:
            scrap = self.env['stock.scrap'].create({
                'product_id': self.product.id, 'scrap_qty': 1, 'location_id': self.stock.id, 'axb_backdate': self.past})
            scrap.action_validate()
            self.assertEqual(scrap.state, 'done')
            self.assertEqual(scrap.date_done, self.past)
            self.assertEqual(scrap._axb_moves().date, self.past)
            self.assertEqual(len(self._logs(scrap)), 1)
            return
        # Odoo 20: scrap is a stock move
        vals = dict(self._move_vals(1, self.company.scrap_location_id), quantity=1, axb_backdate=self.past)
        move = self.env['stock.move'].with_context(default_is_scrap=True).create(vals)
        move.action_scrap()
        self.assertEqual(move.state, 'done')
        self.assertTrue(move.is_scrap)
        self.assertEqual(move.date, self.past)
        self.assertEqual(len(self._logs(move)), 1)
        move._axb_mass_backdate(self.past - timedelta(days=1), 'Corrected')
        self.assertEqual(move.date, self.past - timedelta(days=1))

    def test_12_inventory_adjustment(self):
        quant = self.env['stock.quant'].with_context(inventory_mode=True).create({
            'product_id': self.product.id, 'location_id': self.stock.id, 'inventory_quantity': 90})
        quant.write({'axb_backdate': self.past, 'axb_remark': 'Count of last month'})
        quant.action_apply_inventory()
        move = self.env['stock.move'].search([('product_id', '=', self.product.id), ('is_inventory', '=', True)],
                                             order='id desc', limit=1)
        self.assertEqual(move.date, self.past)
        self.assertTrue(all(entry.date == self.past_day for entry in self._entries(move)))
        log = self._logs(move)
        self.assertEqual((log.doc_type, log.remark), ('inventory', 'Count of last month'))
        quants = self.env['stock.quant'].with_context(inventory_mode=True).search(
            [('product_id', '=', self.component.id), ('location_id', '=', self.stock.id)])
        wizard = self.env['axb.mass.backdate'].with_context(active_model='stock.quant', active_ids=quants.ids).create(
            {'backdate': self.past})
        wizard.action_apply()
        self.assertEqual(quants.axb_backdate, self.past)

    # ------------------------------------------------------------------ manufacturing
    def _bom(self):
        return self.env['mrp.bom'].create({
            'product_tmpl_id': self.product.product_tmpl_id.id, 'product_qty': 1,
            'bom_line_ids': [Command.create({'product_id': self.component.id, 'product_qty': 2})]})

    def test_13_manufacturing_and_unbuild(self):
        bom = self._bom()
        form = Form(self.env['mrp.production'])
        form.product_id = self.product
        form.bom_id = bom
        form.product_qty = 1
        production = form.save()
        production.write({'axb_backdate': self.past})
        production.action_confirm()
        form = Form(production)
        form.qty_producing = 1
        production = form.save()
        for move in production.move_raw_ids:
            if 'picked' in move._fields:
                move.picked = True
        res = production.button_mark_done()
        if isinstance(res, dict) and res.get('res_model'):
            self.env[res['res_model']].with_context(res['context']).create({}).action_confirm()
        self.assertEqual(production.state, 'done')
        self.assertEqual(production.date_finished, self.past)
        moves = production.move_raw_ids | production.move_finished_ids
        self.assertTrue(all(move.date == self.past for move in moves))
        self.assertLessEqual(production.date_planned_start, self.past)
        unbuild = self.env['mrp.unbuild'].create({
            'product_id': self.product.id, 'product_qty': 1, 'mo_id': production.id, 'bom_id': bom.id,
            'axb_backdate': self.past + timedelta(hours=2)})
        unbuild.action_unbuild()
        self.assertTrue(all(move.date == self.past + timedelta(hours=2)
                            for move in unbuild.produce_line_ids | unbuild.consume_line_ids))
        self.assertEqual(len(self._logs(unbuild)), 1)

    # ------------------------------------------------------------------ wizard, logs and security
    def test_14_wizard_rules(self):
        order = self.env['sale.order'].create({'partner_id': self.partner.id})
        with self.assertRaises(UserError):
            self.env['axb.mass.backdate'].with_context(active_model='res.partner', active_ids=self.partner.ids).create({})
        self.company.axb_sale_mass = False
        with self.assertRaises(UserError):
            self.env['axb.mass.backdate'].with_context(active_model='sale.order', active_ids=order.ids).create({})
        self.company.axb_sale_mass = True
        with self.assertRaises(AccessError):
            self.env['axb.mass.backdate'].with_user(self.user).with_context(
                active_model='sale.order', active_ids=order.ids).create({})
        wizard = self.env['axb.mass.backdate'].with_context(active_model='sale.order', active_ids=order.ids).create(
            {'backdate': self.past, 'remark': 'Quote from last month'})
        self.assertEqual(wizard.record_count, 1)
        self.assertEqual(wizard.remark_mode, 'optional')
        wizard.action_apply()
        self.assertEqual(order.axb_backdate, self.past)
        order.action_confirm()
        self.assertEqual(order.date_order, self.past)

    def test_15_mass_confirmed_sale_redates_linked(self):
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [Command.create({'product_id': self.product.id, 'product_uom_qty': 1})]})
        order.action_confirm()
        self._process(order.picking_ids)
        invoice = order._create_invoices()
        invoice.action_post()
        order._axb_mass_backdate(self.past, 'Entered late')
        self.assertEqual(order.date_order, self.past)
        self.assertEqual(order.picking_ids.date_done, self.past)
        self.assertEqual(invoice.invoice_date, self.past_day)
        log = self._logs(order)
        self.assertEqual(log.source, 'mass')
        self.assertGreaterEqual(log.stock_move_count, 1)
        self.assertEqual(self._logs(invoice).source, 'linked')

    def test_16_log_security(self):
        log = self.env['axb.backdate.log']._axb_create(self.partner, 'sale', False, self.past, 'x')
        with self.assertRaises(AccessError):
            log.with_user(self.user).read(['reference'])
        with self.assertRaises(AccessError):
            log.with_user(self.user).write({'remark': 'changed'})
        other = self.env['res.company'].create({'name': 'Backdate Other Co'})
        foreign = self.env['axb.backdate.log'].sudo().create({
            'reference': 'X', 'doc_type': 'sale', 'res_model': 'sale.order', 'res_id': 0,
            'new_date': self.past, 'company_id': other.id})
        auditor = self.env['res.users'].create({
            'name': 'Auditor', 'login': 'backdate_auditor',
            self._groups_field(): [Command.set([self.env.ref('base.group_user').id,
                                                self.env.ref('axs_backdate.group_axb_auditor').id])]})
        visible = self.env['axb.backdate.log'].with_user(auditor).search([('id', 'in', (log | foreign).ids)])
        self.assertEqual(visible, log)
        action = self.env['sale.order'].create({'partner_id': self.partner.id}).action_axb_logs()
        self.assertEqual(action['res_model'], 'axb.backdate.log')

    def test_17_large_mass_assign(self):
        orders = self.env['sale.order'].create([{'partner_id': self.partner.id} for _i in range(200)])
        start = datetime.now()
        summary = orders._axb_mass_backdate(self.past, 'Batch')
        self.assertEqual(summary['documents'], 200)
        self.assertTrue(all(order.axb_backdate == self.past for order in orders))
        self.assertLess((datetime.now() - start).total_seconds(), 60)

    def test_18_credit_note_and_mass_payment(self):
        refund = self._invoice('out_refund')
        refund.write({'axb_backdate': self.past_day})
        refund.action_post()
        self.assertEqual((refund.invoice_date, refund.date), (self.past_day, self.past_day))
        journal = self.env['account.journal'].search([('type', '=', 'bank'), ('company_id', '=', self.company.id)], limit=1)
        payment = self.env['account.payment'].create({
            'payment_type': 'outbound', 'partner_type': 'supplier', 'partner_id': self.vendor.id,
            'amount': 40.0, 'journal_id': journal.id})
        payment.action_post()
        payment._axb_mass_backdate(self.past_day, 'Paid by cheque that day')
        self.assertEqual(payment.date, self.past_day)
        if payment.move_id:
            self.assertEqual(payment.move_id.date, self.past_day)
        self.assertEqual(self._logs(payment).source, 'mass')

    def test_19_mass_done_production_scrap_unbuild(self):
        bom = self._bom()
        form = Form(self.env['mrp.production'])
        form.product_id = self.product
        form.bom_id = bom
        form.product_qty = 1
        production = form.save()
        production.action_confirm()
        form = Form(production)
        form.qty_producing = 1
        production = form.save()
        for move in production.move_raw_ids:
            if 'picked' in move._fields:
                move.picked = True
        res = production.button_mark_done()
        if isinstance(res, dict) and res.get('res_model'):
            self.env[res['res_model']].with_context(res['context']).create({}).action_confirm()
        self.assertEqual(production.state, 'done')
        production._axb_mass_backdate(self.past, 'Produced last month')
        self.assertEqual(production.date_finished, self.past)
        self.assertTrue(all(move.date == self.past for move in production.move_raw_ids | production.move_finished_ids))
        unbuild = self.env['mrp.unbuild'].create({
            'product_id': self.product.id, 'product_qty': 1, 'mo_id': production.id, 'bom_id': bom.id})
        unbuild.action_unbuild()
        unbuild._axb_mass_backdate(self.past + timedelta(hours=1), False)
        self.assertTrue(all(move.date == self.past + timedelta(hours=1)
                            for move in unbuild.produce_line_ids | unbuild.consume_line_ids))
        if 'stock.scrap' in self.env:
            scrap = self.env['stock.scrap'].create({
                'product_id': self.product.id, 'scrap_qty': 1, 'location_id': self.stock.id})
            scrap.action_validate()
            scrap._axb_mass_backdate(self.past, 'Broken in transit')
            self.assertEqual(scrap.date_done, self.past)
            self.assertEqual(scrap._axb_moves().date, self.past)

    def test_20_purchase_double_approval(self):
        self.company.write({'po_double_validation': 'two_step', 'po_double_validation_amount': 10})
        order = self.env['purchase.order'].create({
            'partner_id': self.vendor.id, 'axb_backdate': self.past,
            'order_line': [Command.create({'product_id': self.product.id, 'product_qty': 5, 'price_unit': 10})]})
        user = self.env['res.users'].create({
            'name': 'Buyer', 'login': 'backdate_buyer',
            self._groups_field(): [Command.set([self.env.ref('base.group_user').id,
                                                self.env.ref('purchase.group_purchase_user').id])]})
        order.with_user(user).button_confirm()
        self.assertEqual(order.state, 'to approve')
        order.button_approve()
        self.assertEqual(order.date_approve, self.past)
        self.assertEqual(order.picking_ids.axb_backdate, self.past)
