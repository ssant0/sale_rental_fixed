from odoo import fields, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    subrental_line_id = fields.Many2one(
        comodel_name="sale.rental.subrental.line",
        string="Artículo subarrendado",
        ondelete="set null",
        copy=False,
        index=True,
        readonly=True,
        help="Artículo de la orden de subarrendamiento que originó esta "
        "línea de gasto. Es de uso interno.",
    )
