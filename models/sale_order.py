import logging
import math
from collections import defaultdict
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tools import format_date, format_datetime

_logger = logging.getLogger(__name__)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    is_rental = fields.Boolean(
        string="Es renta",
        default=False,
        copy=True,
        index=True,
        tracking=True,
        help="La orden es de renta. Una cotización es de venta o de renta, "
        "nunca las dos.",
    )
    fecha_evento = fields.Date(string="Fecha del evento")
    entrega_dt = fields.Datetime(string="Entrega")
    recoleccion_dt = fields.Datetime(string="Recolección")
    rental_dias = fields.Integer(
        string="Días de renta",
        compute="_compute_rental_dias",
        store=True,
        readonly=False,
        copy=True,
        help="Días naturales de renta entre Entrega y Recolección, mínimo 1. "
        "Se recalcula al cambiar las fechas, pero puede ajustarse a mano "
        "para el presupuesto. El precio de cada línea es la tarifa por día "
        "multiplicada por este número. No se imprime en el PDF.",
    )
    domicilio_entrega = fields.Char(
        string="Domicilio de entrega",
        help="Domicilio donde se entrega la renta. Se captura en cada "
        "cotización porque un mismo cliente puede recibir en distintos "
        "domicilios; no se toma de la dirección del contacto.",
    )
    rental_status = fields.Selection(
        selection=[
            ("pending", "Por entregar"),
            ("active", "Activo"),
            ("returned", "Devuelto"),
            ("closed", "Cerrado"),
        ],
        string="Estado de renta",
        default="pending",
        copy=False,
        tracking=True,
        help="Ciclo operativo de la renta: entregar, devolver y cerrar.",
    )
    rental_cancel_reason = fields.Text(string="Motivo de cancelación")
    rental_is_late = fields.Boolean(
        string="Retraso",
        compute="_compute_rental_is_late",
        search="_search_rental_is_late",
    )
    rental_late_notified = fields.Boolean(
        string="Retraso notificado", copy=False, readonly=True
    )
    rental_reminder_sent = fields.Boolean(
        string="Recordatorio enviado", copy=False, readonly=True
    )
    rental_entrega_reminder_sent = fields.Boolean(
        string="Recordatorio de entrega enviado", copy=False, readonly=True
    )
    rental_has_faltante = fields.Boolean(
        string="Posible necesidad de subarrendar",
        compute="_compute_rental_faltante",
        help="Hay líneas de la renta cuya cantidad no alcanza con el "
        "inventario propio estimado.",
    )
    rental_faltante_help = fields.Html(
        string="Faltante de inventario",
        compute="_compute_rental_faltante",
        help="Detalle interno de las líneas con faltante. Nunca se imprime ni "
        "se envía al cliente.",
    )
    subrental_ids = fields.One2many(
        comodel_name="sale.rental.subrental",
        inverse_name="sale_order_id",
        string="Subarrendamientos",
        copy=False,
        help="Órdenes de subarrendamiento ligadas a esta renta. Son de uso "
        "interno: el cliente nunca las ve.",
    )
    subrental_count = fields.Integer(
        string="Órdenes de subarrendamiento",
        compute="_compute_subrental_count",
    )
    rental_entrega_event_id = fields.Many2one(
        comodel_name="calendar.event",
        string="Evento de calendario: entrega",
        copy=False,
        readonly=True,
        help="Evento del calendario con la hora de entrega. Lo administra "
        "el módulo: la cotización manda sobre el calendario.",
    )
    rental_evento_event_id = fields.Many2one(
        comodel_name="calendar.event",
        string="Evento de calendario: día del evento",
        copy=False,
        readonly=True,
        help="Evento de día completo en la fecha del evento. Lo administra "
        "el módulo: la cotización manda sobre el calendario.",
    )
    rental_recoleccion_event_id = fields.Many2one(
        comodel_name="calendar.event",
        string="Evento de calendario: recolección",
        copy=False,
        readonly=True,
        help="Evento del calendario con la hora de recolección. Lo "
        "administra el módulo: la cotización manda sobre el calendario.",
    )

    @api.depends("subrental_ids")
    def _compute_subrental_count(self):
        for order in self:
            order.subrental_count = len(order.subrental_ids)

    def action_rental_open_subrentals(self):
        """Acceso interno a las órdenes de subarrendamiento de la renta."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Órdenes de subarrendamiento"),
            "res_model": "sale.rental.subrental",
            "view_mode": "list,form",
            "domain": [("sale_order_id", "=", self.id)],
            "context": {"default_sale_order_id": self.id},
        }

    def action_rental_create_subrental(self):
        """Abre una orden de subarrendamiento precargada con el faltante."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Nueva orden de subarrendamiento"),
            "res_model": "sale.rental.subrental",
            "view_mode": "form",
            "views": [(self.env.ref("sale_rental_fixed.view_subrental_form").id, "form")],
            "target": "current",
            "context": {"default_sale_order_id": self.id},
        }

    @api.depends("is_rental", "state", "rental_status", "order_line.rental_faltante")
    def _compute_rental_faltante(self):
        """Aviso interno de las líneas que no alcanzan con inventario propio."""
        for order in self:
            faltantes = order.order_line.filtered(
                lambda line: line.rental_faltante > 0
            )
            order.rental_has_faltante = bool(faltantes)
            if not faltantes:
                order.rental_faltante_help = False
                continue
            items = "".join(
                Markup("<li>%s: faltan %s de %s (disponibles %s)</li>")
                % (
                    line.product_id.display_name,
                    "%g" % line.rental_faltante,
                    "%g" % line.product_uom_qty,
                    "%g" % line.rental_disponible,
                )
                for line in faltantes
            )
            order.rental_faltante_help = Markup(
                "<p><strong>Posible necesidad de subarrendar.</strong> "
                "El inventario propio no alcanza para:</p><ul>%s</ul>"
                "<p>Uso interno: esta información nunca se muestra al "
                "cliente.</p>"
            ) % Markup(items)

    @api.constrains("is_rental", "order_line")
    def _check_rental_lines(self):
        """Una cotización de renta solo admite productos rentables."""
        for order in self.filtered("is_rental"):
            invalid = order.order_line.filtered(
                lambda line: not line.display_type
                and not line.is_downpayment
                and line.product_id
                and not line.product_id.rental_ok
            )
            if invalid:
                raise ValidationError(
                    _(
                        "Las cotizaciones de renta solo pueden incluir productos "
                        "rentables. Revisa: %s",
                        ", ".join(invalid.mapped("product_id.display_name")),
                    )
                )

    @api.constrains("is_rental", "fecha_evento", "entrega_dt", "recoleccion_dt")
    def _check_rental_dates(self):
        for order in self.filtered("is_rental"):
            if (
                order.entrega_dt
                and order.recoleccion_dt
                and order.recoleccion_dt < order.entrega_dt
            ):
                raise ValidationError(
                    _("La recolección no puede ser anterior a la entrega.")
                )

    @api.depends("entrega_dt", "recoleccion_dt")
    def _compute_rental_dias(self):
        """Días naturales entre Entrega y Recolección, mínimo 1.

        Al ser `store=True, readonly=False`, una edición manual conserva su
        valor hasta que cambie una de las dos fechas, que siempre lo
        recalculan.
        """
        for order in self:
            dias = 1
            if order.entrega_dt and order.recoleccion_dt:
                dias = max(
                    (order.recoleccion_dt.date() - order.entrega_dt.date()).days,
                    1,
                )
            order.rental_dias = dias

    @api.constrains("is_rental", "rental_dias")
    def _check_rental_dias(self):
        for order in self.filtered("is_rental"):
            if order.rental_dias < 1:
                raise ValidationError(
                    _("Los días de renta deben ser al menos 1.")
                )

    @api.depends("is_rental", "state", "rental_status", "recoleccion_dt")
    def _compute_rental_is_late(self):
        now = fields.Datetime.now()
        for order in self:
            order.rental_is_late = bool(
                order.is_rental
                and order.state == "sale"
                and order.rental_status in ("pending", "active")
                and order.recoleccion_dt
                and order.recoleccion_dt < now
            )

    def _search_rental_is_late(self, operator, value):
        late_domain = [
            ("is_rental", "=", True),
            ("state", "=", "sale"),
            ("rental_status", "in", ["pending", "active"]),
            ("recoleccion_dt", "<", fields.Datetime.now()),
        ]
        negated = ["!", "&", "&", "&"] + late_domain
        try:
            values = (
                set(value)
                if not isinstance(value, (str, bytes, bool, int, float))
                else {value}
            )
        except TypeError:
            values = {value}
        if values == {True, False}:
            return []
        want_true = True in values
        if operator in ("=", "in"):
            return late_domain if want_true else negated
        if operator in ("!=", "not in"):
            return negated if want_true else late_domain
        return []

    def write(self, vals):
        if "recoleccion_dt" in vals:
            # Si cambia la fecha de recolección, se vuelven a habilitar los
            # avisos para la nueva fecha.
            vals = dict(
                vals,
                rental_late_notified=False,
                rental_reminder_sent=False,
            )
        if "entrega_dt" in vals:
            # Igual con el recordatorio de entrega para la nueva fecha.
            vals = dict(vals, rental_entrega_reminder_sent=False)
        fechas_antes = {}
        if any(
            field in vals
            for field in ("fecha_evento", "entrega_dt", "recoleccion_dt")
        ):
            # Fechas de cada renta antes del cambio, para detectar
            # reprogramaciones y avisar con lo que había y con lo que quedó.
            fechas_antes = {
                order.id: (
                    order.fecha_evento,
                    order.entrega_dt,
                    order.recoleccion_dt,
                )
                for order in self
            }
        if "is_rental" in vals:
            blocked = self.filtered(
                lambda order: order.state in ("sale", "done")
                and order.is_rental != vals["is_rental"]
            )
            if blocked:
                raise ValidationError(
                    _(
                        "No puedes cambiar el tipo de una orden confirmada. "
                        "Cancélala y vuelve a cotización para cambiar entre "
                        "venta y renta."
                    )
                )
        res = super().write(vals)
        if any(
            field in vals
            for field in ("is_rental", "rental_dias", "entrega_dt", "recoleccion_dt")
        ):
            # Al convertir una cotización o cambiar los días de renta (de
            # forma directa o porque cambiaron las fechas), los precios se
            # recalculan: tarifa por día × días en modo renta y precio de
            # venta/tarifario en modo venta.
            self.order_line.with_context(
                force_price_recomputation=True
            )._compute_price_unit()
        # El calendario sigue a la cotización: al guardar una renta
        # confirmada se corrigen sus tres eventos (diferencias, invitados y
        # eventos borrados a mano).
        confirmadas = self.filtered(
            lambda record: record.is_rental and record.state == "sale"
        )
        for order in confirmadas:
            order._rental_sync_events()
        # Reprogramación: un solo aviso por renta aunque cambien las tres
        # fechas en el mismo guardado. Cambiar el domicilio o el cliente
        # actualiza los eventos pero no avisa.
        for order in confirmadas:
            antes = fechas_antes.get(order.id)
            if (
                antes
                and antes
                != (
                    order.fecha_evento,
                    order.entrega_dt,
                    order.recoleccion_dt,
                )
            ):
                order._rental_send_reprogrammed_notice(antes)
        return res

    def action_confirm(self):
        missing = self.filtered("is_rental").filtered(
            lambda order: not (
                order.fecha_evento
                and order.entrega_dt
                and order.recoleccion_dt
                and order.domicilio_entrega
            )
        )
        if missing:
            raise ValidationError(
                _(
                    "Antes de confirmar una renta captura la fecha del evento, "
                    "la entrega, la recolección y el domicilio de entrega: %s",
                    ", ".join(missing.mapped("name")),
                )
            )
        res = super().action_confirm()
        # Los eventos se crean en el `write()` de la confirmación; aquí solo
        # avisan las rentas que quedaron confirmadas. Un aviso nunca bloquea.
        for order in self.filtered(
            lambda record: record.is_rental and record.state == "sale"
        ):
            order._rental_send_confirmed_notice()
        return res

    def action_cancel(self):
        """Al cancelar una renta confirmada, quita sus eventos y avisa."""
        rentas = self.filtered(
            lambda order: order.is_rental and order.state == "sale"
        )
        res = super().action_cancel()
        for order in rentas.filtered(lambda record: record.state == "cancel"):
            order._rental_delete_events()
            order._rental_send_cancelled_notice()
        return res

    def unlink(self):
        # Defensa extra: las rentas cancelables ya no tienen eventos, pero si
        # algún camino dejó uno atrás no debe quedar huérfano en el calendario.
        eventos = (
            self.rental_entrega_event_id
            | self.rental_evento_event_id
            | self.rental_recoleccion_event_id
        ).sudo()
        res = super().unlink()
        eventos.exists().unlink()
        return res

    # ------------------------------------------------------------------
    # PDF de confirmación
    # ------------------------------------------------------------------

    def _rental_signature_layout(self):
        """Posición de la firma del cliente dentro del PDF de confirmación.

        Devuelve ``{"spacer_mm": float, "new_page": bool}``. El espaciador va
        en el flujo normal del documento, así que nunca se encima con la tabla.
        Se calcula a partir del formato de papel y de una estimación del
        contenido para que la firma quede al pie de la última página; cuando no
        cabe en la página actual, ``new_page`` fuerza una página nueva y la
        firma queda al pie de esa página.
        """
        self.ensure_one()
        if not self.is_rental or self.state not in ("sale", "done"):
            return {"spacer_mm": 0.0, "new_page": False}

        # Fila de fecha/vendedor, encabezado de tabla, totales y holguras.
        content_mm = 59.0
        for line in self._get_order_lines_to_report():
            chars = len(line.name or "")
            if line.display_type:
                content_mm += 7.0 + 3.0 * max(
                    0, math.ceil(chars / 80.0) - 1
                )
                continue
            content_mm += 10.5 + 5.0 * max(
                0, math.ceil(chars / 65.0) - 1
            )

        content_mm += 16.0  # fila con las fechas de la renta
        if self.domicilio_entrega:
            chars = len(self.domicilio_entrega)
            content_mm += 14.0 + 5.0 * max(
                0, math.ceil(chars / 65.0) - 1
            )
        for note in (
            self.note,
            self.payment_term_id.note,
            self.fiscal_position_id.note,
        ):
            if note:
                chars = len(note)
                content_mm += 10.0 + 5.0 * max(
                    0, math.ceil(chars / 60.0) - 1
                )

        report = self.env.ref(
            "sale_rental_fixed.action_report_rental_order",
            raise_if_not_found=False,
        )
        paperformat = (
            report.get_paperformat()
            if report
            else self.env.company.paperformat_id
        )
        page_height = (
            paperformat.print_page_height if paperformat else 0.0
        ) or 297.0
        margin_top = paperformat.margin_top if paperformat else 0.0
        margin_bottom = paperformat.margin_bottom if paperformat else 0.0
        body_height = max(page_height - margin_top - margin_bottom, 80.0)

        # La primera página gasta espacio en el bloque del cliente y el
        # título; las siguientes usan todo el cuerpo.
        first_page = max(body_height - 30.0, 80.0)
        if content_mm <= first_page:
            remaining = first_page - content_mm
        else:
            remaining = body_height - (
                (content_mm - first_page) % body_height
            )

        signature_mm = 30.0
        gap_mm = 8.0
        same_page_min = signature_mm + 4.0  # margen ante estimaciones cortas
        if remaining >= same_page_min:
            return {
                "spacer_mm": max(remaining - signature_mm - gap_mm, 0.0),
                "new_page": False,
            }
        # No cabe al pie de la página actual: página nueva y firma al pie.
        return {
            "spacer_mm": max(body_height - signature_mm - gap_mm, 0.0),
            "new_page": True,
        }

    # ------------------------------------------------------------------
    # Disponibilidad de inventario (uso interno)
    # ------------------------------------------------------------------

    def _rental_revisa_disponibilidad(self):
        """True mientras todavía se puede subarrendar para esta renta.

        Aplica a cotizaciones y a rentas confirmadas pendientes de entrega;
        una vez entregada, la salida ya se hizo y el faltante ya no aplica.
        """
        self.ensure_one()
        return bool(
            self.is_rental
            and (
                self.state in ("draft", "sent")
                or (self.state == "sale" and self.rental_status == "pending")
            )
        )

    def _rental_lineas_con_stock(self, lines=None):
        """Líneas de producto almacenable, que son las que ocupan inventario."""
        lines = self.order_line if lines is None else lines
        return lines.filtered(
            lambda line: not line.display_type
            and line.product_id
            and line.product_id.is_storable
        )

    def _rental_se_traslapa(self, inicio, fin):
        """True si el periodo de otra renta se cruza con el de esta renta.

        Dos rentas se cruzan cuando la entrega de una es anterior a la
        recolección de la otra. Si a esta renta aún le faltan fechas, se toma
        cualquier otra renta pendiente como comprometida, para no dar por
        disponible algo que puede hacer falta.
        """
        self.ensure_one()
        if not (self.entrega_dt and self.recoleccion_dt):
            return True
        if not (inicio and fin):
            return True
        return inicio < self.recoleccion_dt and self.entrega_dt < fin

    def _rental_cantidades_comprometidas(self, products):
        """Cantidad de cada producto ocupada en otras rentas por entregar.

        Devuelve ``{product_id: {"traslape": x, "total": y}}`` en la unidad de
        medida del producto. ``traslape`` son las rentas cuyas fechas se cruzan
        con las de esta; ``total`` incluye todas las pendientes del almacén y
        sirve para saber cuánto de la reserva del inventario es de rentas.
        """
        self.ensure_one()
        result = {product.id: {"traslape": 0.0, "total": 0.0} for product in products}
        domain = [
            ("display_type", "=", False),
            ("product_id", "in", products.ids),
            ("order_id.is_rental", "=", True),
            ("order_id.state", "=", "sale"),
            ("order_id.rental_status", "=", "pending"),
        ]
        if self.id:
            domain.append(("order_id", "!=", self.id))
        if self.warehouse_id:
            domain.append(("order_id.warehouse_id", "=", self.warehouse_id.id))
        for line in self.env["sale.order.line"].search(domain):
            cantidad = line.product_uom_id._compute_quantity(
                line.product_uom_qty, line.product_id.uom_id
            )
            result[line.product_id.id]["total"] += cantidad
            if self._rental_se_traslapa(
                line.rental_entrega_dt, line.rental_recoleccion_dt
            ):
                result[line.product_id.id]["traslape"] += cantidad
        return result

    def _rental_disponible_por_producto(self, lines=None):
        """Existencia propia estimada por producto para las fechas de la renta.

        Para cada producto resta de la existencia del almacén:

        - lo comprometido en otras rentas pendientes cuyas fechas se cruzan
          con las de esta, esté o no reservado;
        - lo reservado para ventas, es decir, la reserva del inventario que no
          pertenece a rentas pendientes ni a la propia orden;

        y suma lo pedido a un subarrendador en una orden de subarrendamiento
        ligada a esta renta que todavía no se recibe.

        Lo reservado para otras rentas con fechas distintas no se descuenta:
        esos bienes ya habrán regresado cuando llegue esta renta.

        Devuelve ``{product_id: cantidad}`` en la unidad de medida del
        producto. Está vacío cuando la renta ya no requiere revisión.
        """
        self.ensure_one()
        lines = self._rental_lineas_con_stock(lines)
        products = lines.product_id
        if not products or not self._rental_revisa_disponibilidad():
            return {}
        comprometido = self._rental_cantidades_comprometidas(products)

        # La reserva de la propia orden no es un faltante: se descuenta de la
        # reserva total para no restarla dos veces.
        propio = defaultdict(float)
        for move in self.picking_ids.filtered(
            lambda p: p.picking_type_code == "outgoing"
        ).move_ids.filtered(
            lambda m: m.state in ("assigned", "partially_available")
            and m.product_id in products
        ):
            # `quantity` es la cantidad reservada, en la unidad del movimiento.
            propio[move.product_id.id] += move.product_uom._compute_quantity(
                move.quantity, move.product_id.uom_id
            )

        # Lo pedido a un subarrendador y aún no recibido cubre faltante: entra
        # al almacén antes de la entrega. Una vez recibido ya está en la
        # existencia.
        subarrendado = defaultdict(float)
        for subrental in self.subrental_ids.filtered(
            lambda s: s.state == "draft"
        ):
            for line in subrental.line_ids:
                if line.product_id in products:
                    subarrendado[line.product_id.id] += line.product_uom_qty

        ubicacion = {"warehouse": self.warehouse_id.id} if self.warehouse_id else {}
        disponible = {}
        for product in products:
            stock = product.with_company(self.company_id).with_context(**ubicacion)
            existente = stock.qty_available
            reservado = max(existente - stock.free_qty, 0.0)
            ocupado = comprometido[product.id]
            reservado_ventas = max(
                reservado - ocupado["total"] - propio[product.id], 0.0
            )
            disponible[product.id] = (
                existente
                - ocupado["traslape"]
                - reservado_ventas
                + subarrendado[product.id]
            )
        return disponible

    def _rental_faltantes_por_producto(self):
        """Faltante total de cada producto y una línea de renta de referencia.

        Sirve para precargar una orden de subarrendamiento con lo que falta.
        Devuelve ``{product: {"cantidad": x, "line": línea}}`` con la cantidad
        en la unidad de medida del producto.
        """
        self.ensure_one()
        faltantes = {}
        for line in self.order_line:
            product = line.product_id
            if not product or not line.rental_faltante or not line.product_uom_id:
                continue
            faltante = faltantes.setdefault(
                product, {"cantidad": 0.0, "line": line}
            )
            faltante["cantidad"] += line.product_uom_id._compute_quantity(
                line.rental_faltante, product.uom_id
            )
        return faltantes

    # ------------------------------------------------------------------
    # Ciclo operativo de la renta
    # ------------------------------------------------------------------

    def action_rental_deliver(self):
        """Valida la entrega (salida de stock) y marca la renta como activa.

        Si para algún artículo no hay existencia que entregar, la entrega se
        detiene antes de mover nada: se recibe primero una orden de
        subarrendamiento o se ajustan las cantidades.
        """
        for order in self:
            order._check_rental_action("deliver")
            pickings = order.picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing"
                and p.state not in ("done", "cancel")
            )
            for picking in pickings:
                faltantes = order._rental_faltantes_de_entrega(picking)
                if faltantes:
                    raise UserError(
                        _(
                            "No hay inventario suficiente para entregar la renta "
                            "%(renta)s: %(detalle)s. Recibe una orden de "
                            "subarrendamiento o ajusta las cantidades.",
                            renta=order.name,
                            detalle=", ".join(faltantes),
                        )
                    )
                order._rental_validate_picking(picking)
            order.rental_status = "active"
        return True

    def _rental_faltantes_de_entrega(self, picking):
        """Artículos del movimiento que no se pueden reservar con existencias.

        Devuelve una lista de textos "Producto (faltan N)". Solo revisa los
        movimientos que ya deberían tener existencia; los que esperan a otro
        paso del almacén no cuentan. Sin esta revisión, validar a mano la
        cantidad dejaría inventario en negativo.
        """
        self.ensure_one()
        picking.action_assign()
        faltantes = []
        for move in picking.move_ids.filtered(
            lambda m: m.state in ("confirmed", "partially_available")
        ):
            producto = move.product_id.display_name
            # `quantity` es la cantidad reservada, en la unidad del movimiento.
            reservado = move.product_uom._compute_quantity(
                move.quantity, move.product_id.uom_id
            )
            faltantes.append(
                _(
                    "%(producto)s (faltan %(cantidad)s)",
                    producto=producto,
                    cantidad="%g" % max(move.product_uom_qty - reservado, 0.0),
                )
            )
        return faltantes

    def action_rental_return(self):
        """Genera y valida la devolución (entrada de stock)."""
        for order in self:
            order._check_rental_action("return")
            deliveries = order.picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing" and p.state == "done"
            )
            for delivery in deliveries:
                wizard = (
                    self.env["stock.return.picking"]
                    .with_context(
                        active_id=delivery.id,
                        active_model="stock.picking",
                    )
                    .create({})
                )
                for return_line in wizard.product_return_moves:
                    return_line.quantity = return_line.move_quantity
                return_picking = wizard._create_return()
                order._rental_validate_picking(return_picking)
            order.rental_status = "returned"
        # Aviso interno, sin bloquear: los bienes subarrendados todavía tienen
        # que devolverse al proveedor.
        pendientes = self.subrental_ids.filtered(lambda s: s.state == "received")
        if pendientes:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Devolución al proveedor pendiente"),
                    "message": _(
                        "La renta ya fue devuelta. No olvides devolver al "
                        "proveedor los bienes de: %s.",
                        ", ".join(pendientes.mapped("name")),
                    ),
                    "type": "warning",
                    "sticky": True,
                },
            }
        return True

    def action_rental_close(self):
        """Cierra la renta una vez devuelta."""
        for order in self:
            if order.rental_status != "returned":
                raise UserError(
                    _("Solo se puede cerrar una renta que ya fue devuelta.")
                )
            order.rental_status = "closed"
        return True

    def _check_rental_action(self, action):
        self.ensure_one()
        if not self.is_rental or self.state != "sale":
            raise UserError(
                _("Esta acción solo aplica a rentas confirmadas.")
            )
        expected = {"deliver": "pending", "return": "active"}[action]
        if self.rental_status != expected:
            raise UserError(
                _("La renta no está en el estado correcto para esta acción.")
            )

    def _rental_validate_picking(self, picking):
        picking.action_assign()
        for move in picking.move_ids.filtered(lambda m: m.state != "done"):
            move.quantity = move.product_uom_qty
            move.picked = True
        result = picking.with_context(skip_backorder=True).button_validate()
        if isinstance(result, dict) or picking.state != "done":
            raise UserError(
                _(
                    "No se pudo validar automáticamente %(picking)s. "
                    "Valídala manualmente desde Inventario y vuelve a intentar.",
                    picking=picking.name,
                )
            )

    # ------------------------------------------------------------------
    # Calendario
    # ------------------------------------------------------------------

    def action_rental_create_calendar_events(self):
        """Crea los eventos de rentas confirmadas que no los tengan.

        Sirve para las rentas que ya estaban confirmadas cuando se instaló
        esta función: su formulario no necesita cambios para quedar en el
        calendario.
        """
        self.filtered(
            lambda order: order.is_rental and order.state == "sale"
        )._rental_sync_events()
        return True

    def _rental_calendar_partners(self):
        """Contactos invitados a los eventos de la renta.

        Son los usuarios de los grupos de rentas de esta empresa. Si no
        hubiera ninguno, el evento queda a nombre del vendedor o de quien
        creó la cotización para que nunca se pierda.
        """
        self.ensure_one()
        users = (
            self.env.ref("sale_rental_fixed.group_rental_user")
            .with_context(active_test=False)
            .user_ids
            | self.env.ref("sale_rental_fixed.group_rental_manager")
            .with_context(active_test=False)
            .user_ids
        ).filtered(
            lambda user: user.active and self.company_id in user.company_ids
        )
        partners = users.partner_id
        if not partners:
            partners = (
                self.user_id or self.create_uid or self.env.user
            ).partner_id
        return partners

    def _rental_format_date(self, value):
        """Fecha en la zona horaria y el idioma del despliegue."""
        self.ensure_one()
        if not value:
            return "—"
        return format_date(
            self.env,
            value,
            lang_code="es",
            date_format="EEEE d 'de' MMMM 'de' y",
        )

    def _rental_format_datetime(self, value):
        """Fecha y hora en la zona horaria de la empresa."""
        self.ensure_one()
        if not value:
            return "—"
        return format_datetime(
            self.env,
            value,
            tz=self.company_id.partner_id.tz or self.env.user.tz,
            lang_code="es",
            dt_format="EEEE d 'de' MMMM 'de' y 'a las' HH:mm",
        )

    def _rental_event_description(self):
        """Descripción interna común de los tres eventos de la renta."""
        self.ensure_one()
        partes = [
            "<p><b>%s</b> — %s</p>"
            % (escape(self.name), escape(self.partner_id.display_name or "")),
            "<p>Evento: %s<br/>Entrega: %s<br/>Recolección: %s</p>"
            % (
                self._rental_format_date(self.fecha_evento),
                self._rental_format_datetime(self.entrega_dt),
                self._rental_format_datetime(self.recoleccion_dt),
            ),
        ]
        if self.domicilio_entrega:
            partes.append(
                "<p>Domicilio de entrega: %s</p>"
                % escape(self.domicilio_entrega)
            )
        articulos = "".join(
            "<li>%s × %s</li>"
            % (
                escape(line.product_id.display_name),
                "%g" % line.product_uom_qty,
            )
            for line in self.order_line.filtered(
                lambda line: not line.display_type
            )
        )
        if articulos:
            partes.append("<p>Artículos:</p><ul>%s</ul>" % articulos)
        enlace = escape(self._notify_get_action_link("view"))
        partes.append(
            '<p><a href="%s">Abrir la cotización en Odoo</a></p>' % enlace
        )
        return Markup("".join(partes))

    def _rental_event_base_vals(self, tipo):
        """Valores comunes del evento de la renta ``tipo``."""
        self.ensure_one()
        tag = self.env.ref(
            "sale_rental_fixed.calendar_event_type_rental",
            raise_if_not_found=False,
        )
        responsable = self.user_id or self.create_uid or self.env.user
        vals = {
            "name": "%s · %s · %s"
            % (
                tipo,
                self.name,
                self.partner_id.display_name or "",
            ),
            "location": self.domicilio_entrega or False,
            "description": self._rental_event_description(),
            "res_model_id": self.env["ir.model"]._get_id("sale.order"),
            "res_id": self.id,
            "user_id": responsable.id,
        }
        if tag:
            vals["categ_ids"] = [Command.set([tag.id])]
        return vals

    def _rental_event_fecha_vals(self, clave):
        """Fecha y hora del evento según su tipo.

        El día del evento es de día completo; entrega y recolección duran
        una hora. Para el evento se pasa por ``start_date``/``stop_date``:
        el calendario guarda los eventos de día completo como fechas, sin
        hora ni zona horaria.
        """
        self.ensure_one()
        if clave == "evento":
            return {
                "allday": True,
                "start_date": self.fecha_evento,
                "stop_date": self.fecha_evento,
            }
        inicio = self.entrega_dt if clave == "entrega" else self.recoleccion_dt
        return {
            "allday": False,
            "start": inicio,
            "stop": inicio + timedelta(hours=1),
        }

    def _rental_sync_events(self):
        """Crea o actualiza los tres eventos del calendario de la renta.

        La cotización manda sobre el calendario: cualquier diferencia se
        corrige aquí y un evento borrado a mano se vuelve a crear. El
        contexto ``no_mail_to_attendees`` apaga los correos de invitación y
        de cambio de fecha de Odoo: los únicos avisos son los del módulo,
        uno por acción.
        """
        self = self.with_context(no_mail_to_attendees=True)
        partners = self._rental_calendar_partners()
        specs = (
            ("rental_entrega_event_id", "Entrega", "entrega"),
            ("rental_evento_event_id", "Evento", "evento"),
            ("rental_recoleccion_event_id", "Recolección", "recolección"),
        )
        for field, tipo, clave in specs:
            event = self[field]
            if event and not event.exists():
                self[field] = event = self.env["calendar.event"]
            if not event:
                event = self.env["calendar.event"].create(
                    self._rental_event_base_vals(tipo)
                )
                self[field] = event
            else:
                cambios = {
                    key: value
                    for key, value in self._rental_event_base_vals(
                        tipo
                    ).items()
                    if event[key] != value
                }
                if cambios:
                    event.write(cambios)
            fecha_vals = self._rental_event_fecha_vals(clave)
            if fecha_vals.get("start") or fecha_vals.get("start_date"):
                cambios_fecha = {
                    key: value
                    for key, value in fecha_vals.items()
                    if event[key] != value
                }
                if cambios_fecha:
                    event.write(cambios_fecha)
            if set(event.partner_ids.ids) != set(partners.ids):
                event.partner_ids = [Command.set(partners.ids)]
            por_aceptar = event.attendee_ids.filtered(
                lambda attendee: attendee.state != "accepted"
            )
            if por_aceptar:
                por_aceptar.write({"state": "accepted"})
        return True

    def _rental_delete_events(self):
        """Elimina los tres eventos del calendario de la renta cancelada."""
        self.ensure_one()
        eventos = (
            self.rental_entrega_event_id
            | self.rental_evento_event_id
            | self.rental_recoleccion_event_id
        )
        self.write(
            {
                "rental_entrega_event_id": False,
                "rental_evento_event_id": False,
                "rental_recoleccion_event_id": False,
            }
        )
        eventos.sudo().unlink()

    def _rental_telegram_message(self, encabezado, detalle=None):
        """Mensaje HTML de Telegram con el resumen operativo de la renta."""
        self.ensure_one()
        lineas = [
            "<b>%s</b>" % escape(encabezado),
            "%s · %s"
            % (escape(self.name), escape(self.partner_id.display_name or "")),
            "Evento: %s" % self._rental_format_date(self.fecha_evento),
            "Entrega: %s" % self._rental_format_datetime(self.entrega_dt),
            "Recolección: %s" % self._rental_format_datetime(self.recoleccion_dt),
        ]
        if self.domicilio_entrega:
            lineas.append("Domicilio: %s" % escape(self.domicilio_entrega))
        if detalle:
            lineas.append(detalle)
        enlace = escape(self._notify_get_action_link("view"))
        lineas.append('<a href="%s">Abrir la cotización</a>' % enlace)
        return "\n".join(lineas)

    def _rental_send_notice(self, template_xmlid, telegram_message):
        """Envía el correo a los destinatarios de siempre y el Telegram.

        Un aviso nunca bloquea la operación: los fallos quedan anotados en
        el registro de Odoo. Sin plantilla o sin destinatarios de correo se
        omite esa parte; Telegram se intenta siempre que esté configurado.
        """
        self.ensure_one()
        emails = self._rental_notification_emails()
        template = (
            self.env.ref(template_xmlid, raise_if_not_found=False)
            if template_xmlid
            else False
        )
        if template and emails:
            self._send_rental_notification(template, emails)
        self.company_id._rental_telegram_send(telegram_message)

    def _rental_send_confirmed_notice(self):
        """Aviso único de renta confirmada: un correo y un Telegram."""
        self.ensure_one()
        self._rental_send_notice(
            "sale_rental_fixed.mail_template_rental_confirmed",
            self._rental_telegram_message("✅ Renta confirmada"),
        )

    def _rental_send_reprogrammed_notice(self, antes):
        """Aviso único de reprogramación, con las fechas anteriores."""
        self.ensure_one()
        fecha_evento, entrega, recoleccion = antes
        detalle = (
            "Antes:\n"
            "Evento: %s\n"
            "Entrega: %s\n"
            "Recolección: %s"
            % (
                self._rental_format_date(fecha_evento),
                self._rental_format_datetime(entrega),
                self._rental_format_datetime(recoleccion),
            )
        )
        self._rental_send_notice(
            "sale_rental_fixed.mail_template_rental_rescheduled",
            self._rental_telegram_message("🗓️ Renta reprogramada", detalle),
        )

    def _rental_send_cancelled_notice(self):
        """Aviso único de cancelación, con el motivo si se capturó."""
        self.ensure_one()
        detalle = None
        if self.rental_cancel_reason:
            detalle = "Motivo: %s" % escape(self.rental_cancel_reason)
        detalle_y_calendario = (
            "%s\nSe quitaron del calendario la entrega, el evento y la "
            "recolección." % detalle
            if detalle
            else "Se quitaron del calendario la entrega, el evento y la "
            "recolección."
        )
        self._rental_send_notice(
            "sale_rental_fixed.mail_template_rental_cancelled",
            self._rental_telegram_message("❌ Renta cancelada", detalle_y_calendario),
        )

    # ------------------------------------------------------------------
    # Notificaciones
    # ------------------------------------------------------------------

    def _cron_rental_notifications(self):
        """Envía recordatorios de entrega y recolección y alertas de retraso.

        Cada aviso sale por correo y por Telegram una sola vez; al cambiar
        la fecha correspondiente se vuelven a habilitar (ver ``write``).
        """
        now = fields.Datetime.now()
        horizon = now + timedelta(days=1)
        orders = self.search(
            [
                ("is_rental", "=", True),
                ("state", "=", "sale"),
                ("rental_status", "in", ["pending", "active"]),
                ("recoleccion_dt", "!=", False),
            ]
        )
        reminder_template = self.env.ref(
            "sale_rental_fixed.mail_template_rental_return_reminder"
        )
        late_template = self.env.ref("sale_rental_fixed.mail_template_rental_late")
        delivery_template = self.env.ref(
            "sale_rental_fixed.mail_template_rental_delivery_reminder",
            raise_if_not_found=False,
        )
        for order in orders:
            emails = order._rental_notification_emails()
            # Recordatorio de entrega: mañana se entrega y sigue pendiente.
            if (
                order.rental_status == "pending"
                and delivery_template
                and order.entrega_dt
                and now <= order.entrega_dt <= horizon
                and not order.rental_entrega_reminder_sent
            ):
                if not emails or order._send_rental_notification(
                    delivery_template, emails
                ):
                    order.rental_entrega_reminder_sent = True
                    order.company_id._rental_telegram_send(
                        order._rental_telegram_message(
                            "📦 Recordatorio: entrega mañana"
                        )
                    )
            if order.recoleccion_dt < now and not order.rental_late_notified:
                if not emails or order._send_rental_notification(
                    late_template, emails
                ):
                    order.rental_late_notified = True
                    order.company_id._rental_telegram_send(
                        order._rental_telegram_message("⏰ Renta atrasada")
                    )
            elif (
                now <= order.recoleccion_dt <= horizon
                and not order.rental_reminder_sent
            ):
                if not emails or order._send_rental_notification(
                    reminder_template, emails
                ):
                    order.rental_reminder_sent = True
                    order.company_id._rental_telegram_send(
                        order._rental_telegram_message(
                            "📦 Recordatorio: recolección mañana"
                        )
                    )
        # El mismo cron diario avisa de las devoluciones pendientes al proveedor.
        self.env["sale.rental.subrental"]._cron_subrental_notifications()

    def _rental_notification_emails(self):
        """Correos del administrador de rentas y del creador/vendedor."""
        self.ensure_one()
        manager_group = self.env.ref("sale_rental_fixed.group_rental_manager")
        users = manager_group.user_ids | self.create_uid | self.user_id
        emails = []
        for user in users.filtered(lambda u: u.active and u.email):
            if user.email not in emails:
                emails.append(user.email)
        return emails

    def _send_rental_notification(self, template, emails):
        self.ensure_one()
        try:
            template.send_mail(
                self.id,
                email_values={"email_to": ", ".join(emails)},
            )
            return True
        except Exception as exc:  # pragma: no cover - defensivo
            _logger.warning(
                "No se pudo enviar la notificación de renta %s: %s",
                self.name,
                exc,
            )
            return False
