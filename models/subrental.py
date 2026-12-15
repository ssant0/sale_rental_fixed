import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)


class SaleRentalSubrental(models.Model):
    """Orden de subarrendamiento: bienes rentados a un proveedor.

    Es un documento de uso interno. El cliente de la renta nunca ve que algo
    se subarrendó, por eso no se imprime y no se menciona en la orden de venta
    más allá de los accesos internos del formulario.
    """

    _name = "sale.rental.subrental"
    _description = "Orden de subarrendamiento"
    _order = "fecha_devolucion, id"

    name = fields.Char(
        string="Orden",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _("Nuevo"),
    )
    state = fields.Selection(
        selection=[
            ("draft", "Borrador"),
            ("received", "Recibido"),
            ("returned", "Devuelto"),
            ("cancel", "Cancelada"),
        ],
        string="Estado",
        default="draft",
        required=True,
        copy=False,
        readonly=True,
        help="Ciclo de la orden: recibir los bienes del proveedor y "
        "devolverlos al finalizar la renta.",
    )
    partner_id = fields.Many2one(
        comodel_name="res.partner",
        string="Subarrendador",
        required=True,
        index=True,
        help="Proveedor al que se le rentan los bienes.",
    )
    sale_order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Renta de origen",
        domain=[("is_rental", "=", True)],
        ondelete="set null",
        copy=False,
        index=True,
        help="Renta para la que se subarrendó. Es opcional: también se puede "
        "subarrendar sin una cotización.",
    )
    fecha_recepcion = fields.Date(
        string="Fecha de recepción",
        required=True,
        help="Fecha en que se reciben los bienes del subarrendador.",
    )
    fecha_devolucion = fields.Date(
        string="Fecha de devolución al proveedor",
        required=True,
        help="Fecha límite para devolver los bienes al subarrendador. El "
        "sistema envía un aviso para no olvidarla.",
    )
    dias = fields.Integer(
        string="Días de subarrendamiento",
        compute="_compute_dias",
        store=True,
        readonly=False,
        help="Días naturales entre la recepción y la devolución, mínimo 1. "
        "Se recalcula al cambiar las fechas y puede ajustarse a mano. El costo "
        "de cada línea es el costo por día multiplicado por este número.",
    )
    line_ids = fields.One2many(
        comodel_name="sale.rental.subrental.line",
        inverse_name="order_id",
        string="Artículos",
        copy=True,
    )
    costo_total = fields.Monetary(
        string="Costo total",
        compute="_compute_costo_total",
        store=True,
        currency_field="currency_id",
        help="Suma del costo de los artículos, sin impuestos.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Moneda",
        related="company_id.currency_id",
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
    )
    warehouse_id = fields.Many2one(
        comodel_name="stock.warehouse",
        string="Almacén",
        required=True,
        check_company=True,
        domain="[('company_id', '=', company_id)]",
        help="Almacén donde entran los bienes subarrendados y desde donde se "
        "devuelven al proveedor.",
    )
    picking_ids = fields.One2many(
        comodel_name="stock.picking",
        inverse_name="subrental_id",
        string="Movimientos de inventario",
        copy=False,
        help="Entrada del proveedor y devolución al proveedor.",
    )
    picking_count = fields.Integer(
        string="Movimientos",
        compute="_compute_picking_count",
    )
    nota = fields.Text(string="Notas internas")
    devolucion_recordatorio_enviado = fields.Boolean(
        string="Recordatorio de devolución enviado", copy=False, readonly=True
    )
    devolucion_retraso_notificado = fields.Boolean(
        string="Devolución vencida notificada", copy=False, readonly=True
    )
    invoice_ids = fields.Many2many(
        comodel_name="account.move",
        string="Facturas de proveedor",
        compute="_compute_invoice_ids",
        help="Facturas de proveedor generadas desde esta orden para pagar el "
        "subarrendamiento.",
    )
    invoice_count = fields.Integer(
        string="Facturas",
        compute="_compute_invoice_ids",
    )
    payment_state = fields.Selection(
        selection=[
            ("not_paid", "No pagado"),
            ("partial", "Parcialmente pagado"),
            ("in_payment", "En proceso de pago"),
            ("paid", "Pagado"),
            ("reversed", "Revertido"),
        ],
        string="Estado del pago",
        compute="_compute_payment_state",
        help="Estado de pago de las facturas de proveedor de la orden. El pago "
        "se registra en la factura.",
    )

    def _compute_invoice_ids(self):
        # Se lee con sudo para que el formulario no falle en usuarios de rentas
        # sin acceso a Contabilidad.
        AccountMove = self.env["account.move"].sudo()
        for order in self:
            lines = order.line_ids.ids
            invoices = AccountMove
            if lines:
                invoices = AccountMove.search(
                    [("line_ids.subrental_line_id", "in", lines)]
                )
            order.invoice_ids = invoices
            order.invoice_count = len(invoices)

    def _compute_payment_state(self):
        """Se calcula en cada petición: no hay ruta almacenada desde la orden
        hasta la factura, así que no puede declarar `@api.depends`."""
        AccountMove = self.env["account.move"].sudo()
        for order in self:
            estados = set()
            if order.line_ids:
                estados = set(
                    AccountMove.search(
                        [("line_ids.subrental_line_id", "in", order.line_ids.ids)]
                    ).mapped("payment_state")
                )
            if not estados:
                order.payment_state = False
            elif "not_paid" in estados:
                order.payment_state = "not_paid"
            elif "partial" in estados:
                order.payment_state = "partial"
            elif "reversed" in estados:
                order.payment_state = "reversed"
            else:
                order.payment_state = "paid"

    # ------------------------------------------------------------------
    # Notificaciones de devolución al proveedor
    # ------------------------------------------------------------------

    def write(self, vals):
        if "fecha_devolucion" in vals:
            # Si cambia la fecha de devolución, se vuelven a habilitar los
            # avisos para la nueva fecha.
            vals = dict(
                vals,
                devolucion_recordatorio_enviado=False,
                devolucion_retraso_notificado=False,
            )
        return super().write(vals)

    @api.model
    def _cron_subrental_notifications(self):
        """Envía recordatorios y alertas de devolución al proveedor.

        Lo llama el cron diario de rentas (`sale.order._cron_rental_notifications`).
        """
        today = fields.Date.context_today(self)
        orders = self.search(
            [
                ("state", "in", ["draft", "received"]),
                ("fecha_devolucion", "!=", False),
            ]
        )
        if not orders:
            return
        reminder_template = self.env.ref(
            "sale_rental_fixed.mail_template_subrental_return_reminder",
            raise_if_not_found=False,
        )
        late_template = self.env.ref(
            "sale_rental_fixed.mail_template_subrental_return_late",
            raise_if_not_found=False,
        )
        for order in orders:
            emails = order._subrental_notification_emails()
            if not emails:
                continue
            if order.fecha_devolucion < today:
                if (
                    order.devolucion_retraso_notificado
                    or not late_template
                ):
                    continue
                if order._subrental_send_notification(late_template, emails):
                    order.devolucion_retraso_notificado = True
            elif order.fecha_devolucion <= today + timedelta(days=1):
                if (
                    order.devolucion_recordatorio_enviado
                    or not reminder_template
                ):
                    continue
                if order._subrental_send_notification(reminder_template, emails):
                    order.devolucion_recordatorio_enviado = True

    def _subrental_notification_emails(self):
        """Correos de los administradores de rentas y del creador de la orden."""
        self.ensure_one()
        manager_group = self.env.ref("sale_rental_fixed.group_rental_manager")
        users = manager_group.user_ids | self.create_uid
        emails = []
        for user in users.filtered(lambda u: u.active and u.email):
            if user.email not in emails:
                emails.append(user.email)
        return emails

    def _subrental_send_notification(self, template, emails):
        self.ensure_one()
        try:
            template.send_mail(
                self.id,
                email_values={"email_to": ", ".join(emails)},
            )
            return True
        except Exception as exc:  # pragma: no cover - defensivo
            _logger.warning(
                "No se pudo enviar la notificación de subarrendamiento %s: %s",
                self.name,
                exc,
            )
            return False

    @api.depends("picking_ids")
    def _compute_picking_count(self):
        for order in self:
            order.picking_count = len(order.picking_ids)

    @api.onchange("company_id")
    def _onchange_company_id(self):
        self.warehouse_id = self.env["stock.warehouse"].search(
            [("company_id", "=", self.company_id.id)], limit=1
        )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == _("Nuevo"):
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("sale.rental.subrental")
                    or _("Nuevo")
                )
        return super().create(vals_list)

    def unlink(self):
        activas = self.filtered(lambda order: order.state not in ("draft", "cancel"))
        if activas:
            raise UserError(
                _(
                    "Solo se pueden eliminar órdenes de subarrendamiento en "
                    "borrador o canceladas. Revisa: %s",
                    ", ".join(activas.mapped("name")),
                )
            )
        return super().unlink()

    @api.constrains("fecha_recepcion", "fecha_devolucion")
    def _check_fechas(self):
        for order in self:
            if (
                order.fecha_recepcion
                and order.fecha_devolucion
                and order.fecha_devolucion < order.fecha_recepcion
            ):
                raise ValidationError(
                    _(
                        "La devolución al proveedor no puede ser anterior a la "
                        "recepción."
                    )
                )

    @api.depends("fecha_recepcion", "fecha_devolucion")
    def _compute_dias(self):
        """Días naturales entre recepción y devolución, mínimo 1.

        Al ser `store=True, readonly=False`, una edición manual conserva su
        valor hasta que cambie una de las dos fechas.
        """
        for order in self:
            dias = 1
            if order.fecha_recepcion and order.fecha_devolucion:
                dias = max(
                    (order.fecha_devolucion - order.fecha_recepcion).days, 1
                )
            order.dias = dias

    @api.depends("line_ids.costo_subtotal")
    def _compute_costo_total(self):
        for order in self:
            order.costo_total = sum(order.line_ids.mapped("costo_subtotal"))

    def default_get(self, fields_list):
        """Al venir de una renta, precarga sus fechas y las líneas faltantes."""
        res = super().default_get(fields_list)
        order = self.env["sale.order"].browse(
            self.env.context.get("default_sale_order_id") or False
        )
        if not order.exists() or not order.is_rental:
            return res
        if "company_id" in fields_list and order.company_id:
            res["company_id"] = order.company_id.id
        if "warehouse_id" in fields_list and order.warehouse_id:
            res["warehouse_id"] = order.warehouse_id.id
        if "fecha_recepcion" in fields_list and order.entrega_dt:
            res["fecha_recepcion"] = fields.Datetime.context_timestamp(
                order, order.entrega_dt
            ).date()
        if "fecha_devolucion" in fields_list and order.recoleccion_dt:
            res["fecha_devolucion"] = fields.Datetime.context_timestamp(
                order, order.recoleccion_dt
            ).date()
        if "line_ids" in fields_list:
            res["line_ids"] = [
                (
                    0,
                    0,
                    {
                        "product_id": product.id,
                        "product_uom_qty": faltante["cantidad"],
                        "costo_dia": product.subrental_cost,
                        "sale_order_line_id": faltante["line"].id,
                    },
                )
                for product, faltante in order._rental_faltantes_por_producto().items()
            ]
        return res

    def action_cancelar(self):
        for order in self:
            if order.state != "draft":
                raise UserError(
                    _("Solo se puede cancelar una orden en borrador.")
                )
            order.state = "cancel"
        return True

    # ------------------------------------------------------------------
    # Factura de proveedor
    # ------------------------------------------------------------------

    def action_ver_facturas(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Facturas de proveedor"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("line_ids.subrental_line_id", "in", self.line_ids.ids)],
        }

    def action_crear_factura(self):
        """Genera la factura de proveedor del subarrendamiento.

        La factura toma una copia del costo de los artículos en este momento;
        si después cambia el costo de la orden, la factura no se actualiza.
        Los impuestos y la cuenta de gasto son los del producto, y se ajustan
        en la propia factura. El pago se registra en la factura con el botón
        nativo *Registrar pago*.
        """
        self.ensure_one()
        if self.state == "cancel":
            raise UserError(
                _("No se puede facturar una orden de subarrendamiento cancelada.")
            )
        if not self.line_ids:
            raise UserError(
                _("Agrega artículos a la orden antes de crear la factura.")
            )
        try:
            bill = self.env["account.move"].create(
                {
                    "move_type": "in_invoice",
                    "partner_id": self.partner_id.id,
                    "invoice_origin": self.name,
                    "invoice_date": fields.Date.context_today(self),
                    "invoice_line_ids": [
                        (0, 0, line._subrental_prepare_invoice_line())
                        for line in self.line_ids
                    ],
                }
            )
        except AccessError:
            raise UserError(
                _(
                    "Necesitas permiso de Contabilidad (facturación de "
                    "proveedores) para crear la factura. Pídelo a tu "
                    "administrador."
                )
            ) from None
        return {
            "type": "ir.actions.act_window",
            "name": _("Factura de proveedor"),
            "res_model": "account.move",
            "view_mode": "form",
            "res_id": bill.id,
            "target": "current",
        }

    # ------------------------------------------------------------------
    # Inventario
    # ------------------------------------------------------------------

    def action_ver_movimientos(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Movimientos de inventario"),
            "res_model": "stock.picking",
            "view_mode": "list,form",
            "domain": [("subrental_id", "=", self.id)],
        }

    def action_recibir(self):
        """Recibe los bienes del proveedor: entran al inventario propio."""
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("Solo se puede recibir una orden en borrador."))
        picking = self._subrental_movimiento_pendiente(entrada=True)
        if not picking:
            picking = self._subrental_crear_movimiento(entrada=True)
        if self._subrental_validar_movimiento(picking):
            return True
        return self._subrental_aviso_pendiente(picking)

    def action_devolver(self):
        """Devuelve los bienes al proveedor: salen del inventario propio."""
        self.ensure_one()
        if self.state != "received":
            raise UserError(
                _("Solo se puede devolver al proveedor una orden recibida.")
            )
        picking = self._subrental_movimiento_pendiente(entrada=False)
        if not picking:
            picking = self._subrental_crear_movimiento(entrada=False)
        if self._subrental_validar_movimiento(picking):
            return True
        return self._subrental_aviso_pendiente(picking)

    def _subrental_movimiento_pendiente(self, entrada):
        """Movimiento de la orden que todavía no se valida ni se cancela."""
        self.ensure_one()
        return self.picking_ids.filtered(
            lambda p: p.state not in ("done", "cancel")
            and (p.location_id.usage == "supplier") == entrada
        )[:1]

    def _subrental_crear_movimiento(self, entrada):
        """Crea la entrada del proveedor o la devolución al proveedor.

        Las ubicaciones van explícitas entre Proveedores y el almacén, así el
        movimiento no depende de que el almacén reciba en varios pasos. El
        movimiento no se liga a la orden de venta: el cliente no debe verlo.
        """
        self.ensure_one()
        almacen = self.warehouse_id.lot_stock_id
        proveedor = (
            self.warehouse_id.in_type_id.default_location_src_id
            or self.env.ref("stock.stock_location_suppliers")
        )
        origen, destino = (
            (proveedor, almacen) if entrada else (almacen, proveedor)
        )
        movimientos = []
        for line in self.line_ids:
            movimientos.append(
                (
                    0,
                    0,
                    {
                        "description_picking": line.product_id.display_name,
                        "product_id": line.product_id.id,
                        "product_uom_qty": line.product_uom_qty,
                        "product_uom": line.product_uom.id,
                        "location_id": origen.id,
                        "location_dest_id": destino.id,
                    },
                )
            )
        return self.env["stock.picking"].create(
            {
                "picking_type_id": self.warehouse_id.in_type_id.id,
                "location_id": origen.id,
                "location_dest_id": destino.id,
                "partner_id": self.partner_id.id,
                "origin": self.name,
                "subrental_id": self.id,
                "move_ids": movimientos,
            }
        )

    def _subrental_validar_movimiento(self, picking):
        """Valida el movimiento con toda la cantidad; False si queda pendiente.

        El movimiento queda pendiente cuando le falta información que solo se
        captura en Inventario (por ejemplo el número de serie) o cuando no hay
        existencia que sacar. Al validarlo a mano, la orden se actualiza sola
        (ver `stock.picking._action_done`).
        """
        picking.action_assign()
        if picking.move_ids.filtered(
            lambda move: move.state not in ("assigned", "done")
        ):
            return False
        for move in picking.move_ids.filtered(lambda move: move.state != "done"):
            move.quantity = move.product_uom_qty
            move.picked = True
        try:
            result = picking.with_context(skip_backorder=True).button_validate()
        except UserError as exc:
            _logger.info(
                "Movimiento de subarrendamiento %s pendiente de validación: %s",
                picking.name,
                exc,
            )
            return False
        return not isinstance(result, dict) and picking.state == "done"

    def _subrental_aviso_pendiente(self, picking):
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Movimiento pendiente"),
                "message": _(
                    "El movimiento %(movimiento)s no se pudo validar "
                    "automáticamente. Complétalo y valídalo desde Inventario; "
                    "la orden se actualizará al validarlo.",
                    movimiento=picking.name,
                ),
                "type": "warning",
                "sticky": True,
            },
        }

    def _subrental_sincronizar_estado(self):
        """Actualiza la orden a partir de sus movimientos validados."""
        for order in self:
            validados = order.picking_ids.filtered(lambda p: p.state == "done")
            if validados.filtered(
                lambda p: p.location_dest_id.usage == "supplier"
            ):
                if order.state == "received":
                    order.state = "returned"
            elif validados.filtered(
                lambda p: p.location_id.usage == "supplier"
            ):
                if order.state == "draft":
                    order.state = "received"


class SaleRentalSubrentalLine(models.Model):
    _name = "sale.rental.subrental.line"
    _description = "Línea de orden de subarrendamiento"
    _order = "order_id, id"

    order_id = fields.Many2one(
        comodel_name="sale.rental.subrental",
        string="Orden de subarrendamiento",
        required=True,
        ondelete="cascade",
        index=True,
    )
    product_id = fields.Many2one(
        comodel_name="product.product",
        string="Producto",
        required=True,
        domain=[("rental_ok", "=", True), ("is_storable", "=", True)],
        help="Bien que se subarrenda. Debe poder rentarse y ocupar inventario.",
    )
    product_uom_qty = fields.Float(
        string="Cantidad",
        default=1.0,
        required=True,
        digits="Product Unit",
    )
    product_uom = fields.Many2one(
        comodel_name="uom.uom",
        string="Unidad de medida",
        related="product_id.uom_id",
        readonly=True,
    )
    costo_dia = fields.Monetary(
        string="Costo por día",
        currency_field="currency_id",
        compute="_compute_costo_dia",
        store=True,
        readonly=False,
        help="Lo que cuesta por día cada unidad rentada al subarrendador. Se "
        "propone el costo de subarrendamiento del producto y puede ajustarse.",
    )
    dias = fields.Integer(string="Días", related="order_id.dias")
    costo_subtotal = fields.Monetary(
        string="Subtotal",
        currency_field="currency_id",
        compute="_compute_costo_subtotal",
        store=True,
        help="Costo por día × días × cantidad.",
    )
    currency_id = fields.Many2one(
        comodel_name="res.currency",
        string="Moneda",
        related="order_id.currency_id",
    )
    sale_order_line_id = fields.Many2one(
        comodel_name="sale.order.line",
        string="Línea de renta",
        ondelete="set null",
        copy=False,
        help="Línea de la renta cuyo faltante cubre este artículo.",
    )

    @api.constrains("product_uom_qty")
    def _check_cantidad(self):
        for line in self:
            if line.product_uom_qty <= 0:
                raise ValidationError(
                    _("La cantidad de un artículo debe ser mayor a cero.")
                )

    @api.depends("product_id")
    def _compute_costo_dia(self):
        """Propone el costo de subarrendamiento del producto."""
        for line in self:
            line.costo_dia = line.product_id.subrental_cost

    @api.depends("costo_dia", "product_uom_qty", "order_id.dias")
    def _compute_costo_subtotal(self):
        for line in self:
            line.costo_subtotal = (
                line.costo_dia * (line.order_id.dias or 1) * line.product_uom_qty
            )

    def _subrental_prepare_invoice_line(self):
        """Valores de la línea de la factura de proveedor.

        El precio unitario es el costo por los días completos del
        subarrendamiento, así el subtotal coincide con el de la orden. La
        cuenta es la de gasto del producto, salvo que tenga definida la cuenta
        de gasto de subarrendamiento. Los impuestos no se fijan: la factura
        propone los de compra del producto.
        """
        self.ensure_one()
        vals = {
            "product_id": self.product_id.id,
            "name": self.product_id.display_name,
            "product_uom_id": self.product_uom.id,
            "quantity": self.product_uom_qty,
            "price_unit": self.costo_dia * (self.order_id.dias or 1),
            "subrental_line_id": self.id,
        }
        account = (
            self.product_id.with_company(self.order_id.company_id)
            .sudo()
            .subrental_expense_account_id
        )
        company = self.order_id.company_id
        if account and (not account.company_id or account.company_id == company):
            vals["account_id"] = account.id
        return vals
