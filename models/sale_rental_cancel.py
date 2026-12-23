from odoo import _, fields, models
from odoo.exceptions import UserError


class SaleRentalCancel(models.TransientModel):
    _name = "sale.rental.cancel"
    _description = "Cancelar renta"

    order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Renta",
        required=True,
    )
    motivo = fields.Text(
        string="Motivo de cancelación",
        required=True,
        help="Se guarda en la cotización y viaja en los avisos al equipo.",
    )

    def action_cancel_rental(self):
        """Guarda el motivo y cancela la renta.

        El propio ``action_cancel`` de la renta elimina sus eventos del
        calendario y envía los avisos; aquí solo se captura el motivo.
        """
        self.ensure_one()
        order = self.order_id
        if not order.is_rental or order.state != "sale":
            raise UserError(
                _("Esta renta ya no se puede cancelar desde aquí.")
            )
        order.write({"rental_cancel_reason": self.motivo})
        order.action_cancel()
        return {"type": "ir.actions.act_window_close"}
