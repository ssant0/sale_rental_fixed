from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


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
    nota = fields.Text(string="Notas internas")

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
