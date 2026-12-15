from odoo import api, fields, models
from odoo.tools import float_compare


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    rental_fecha_evento = fields.Date(
        related="order_id.fecha_evento", string="Fecha del evento"
    )
    rental_entrega_dt = fields.Datetime(
        related="order_id.entrega_dt", string="Entrega"
    )
    rental_recoleccion_dt = fields.Datetime(
        related="order_id.recoleccion_dt", string="Recolección"
    )
    rental_domicilio_entrega = fields.Char(
        related="order_id.domicilio_entrega", string="Domicilio de entrega"
    )

    rental_disponible = fields.Float(
        string="Disponible",
        compute="_compute_rental_disponibilidad",
        digits="Product Unit",
        help="Existencia estimada para las fechas de la renta: lo que hay en "
        "el almacén menos lo comprometido en otras rentas y lo reservado "
        "para ventas. Es informativo y de uso interno; no se imprime.",
    )
    rental_faltante = fields.Float(
        string="Faltante",
        compute="_compute_rental_disponibilidad",
        digits="Product Unit",
        help="Cantidad que no alcanza con inventario propio y podría "
        "requerir subarrendamiento. Es informativo y de uso interno; no se "
        "imprime.",
    )

    @api.depends(
        "product_id",
        "product_uom_qty",
        "product_uom_id",
        "display_type",
        "order_id.is_rental",
        "order_id.state",
        "order_id.rental_status",
        "order_id.entrega_dt",
        "order_id.recoleccion_dt",
        "order_id.warehouse_id",
        "order_id.subrental_ids.state",
    )
    def _compute_rental_disponibilidad(self):
        """Disponible y faltante de cada línea frente al inventario propio.

        El cálculo se hace por orden (ver `sale.order._rental_disponible_por_producto`)
        porque descuenta lo comprometido en otras rentas. No está almacenado:
        se recalcula en cada lectura para reflejar el inventario del momento.
        """
        for order in self.order_id:
            lines = self.filtered(lambda line: line.order_id == order)
            disponible = order._rental_disponible_por_producto(lines)
            for line in lines:
                line.rental_disponible = 0.0
                line.rental_faltante = 0.0
                product = line.product_id
                if product.id not in disponible or not line.product_uom_id:
                    continue
                cantidad = product.uom_id._compute_quantity(
                    disponible[product.id], line.product_uom_id
                )
                line.rental_disponible = max(cantidad, 0.0)
                if (
                    float_compare(
                        line.product_uom_qty,
                        cantidad,
                        precision_rounding=line.product_uom_id.rounding,
                    )
                    > 0
                ):
                    line.rental_faltante = line.product_uom_qty - cantidad

    def _prepare_invoice_line(self, **optional_values):
        """Aplica la cuenta de ingreso de renta a las líneas facturadas.

        Solo aplica a líneas de renta (no anticipos ni secciones) y únicamente
        si el producto tiene una cuenta de renta definida; si no, se conserva
        la cuenta de ingreso del producto o de su categoría.
        """
        vals = super()._prepare_invoice_line(**optional_values)
        if (
            self.order_id.is_rental
            and not self.is_downpayment
            and not self.display_type
        ):
            account = self.product_id.with_company(
                self.company_id
            ).rental_income_account_id
            if account:
                vals["account_id"] = account.id
        return vals

    def _get_display_price(self):
        """En una cotización de renta el precio base es tarifa por día × días.

        Es el hook oficial para precios que no vienen del tarifario. Se
        multiplica la tarifa diaria del producto por los días de renta de la
        orden y se convierte a la moneda de la orden cuando difiere.
        """
        self.ensure_one()
        if (
            self.order_id.is_rental
            and self.product_id
            and self.product_id.rental_ok
        ):
            dias = max(self.order_id.rental_dias or 1, 1)
            price = (self.product_id.rental_price or 0.0) * dias
            company_currency = self.company_id.currency_id
            order_currency = self.currency_id
            if (
                order_currency
                and company_currency
                and order_currency != company_currency
            ):
                price = company_currency._convert(
                    price,
                    order_currency,
                    self.company_id,
                    self.order_id.date_order or fields.Date.context_today(self),
                )
            return price
        return super()._get_display_price()
