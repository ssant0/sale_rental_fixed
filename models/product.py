from odoo import fields, models

ACCOUNT_DOMAIN = (
    "[('account_type', 'not in', ('asset_receivable','liability_payable',"
    "'asset_cash','liability_credit_card','off_balance'))]"
)


class ProductTemplate(models.Model):
    _inherit = "product.template"

    rental_ok = fields.Boolean(
        string="Se puede rentar",
        default=False,
        help="Permite usar este producto en cotizaciones de renta. "
        "Un producto rentable también puede venderse.",
    )
    rental_price = fields.Monetary(
        string="Tarifa de renta (por día)",
        currency_field="currency_id",
        help="Precio por cada día natural de renta. En cada cotización se "
        "multiplica por los días de renta y puede ajustarse manualmente.",
    )
    subrental_cost = fields.Monetary(
        string="Costo de subarrendamiento (por día)",
        currency_field="currency_id",
        help="Costo por día de rentar este bien a un proveedor cuando no hay "
        "inventario suficiente. Se propone como costo de las órdenes de "
        "subarrendamiento.",
    )
    subrental_expense_account_id = fields.Many2one(
        comodel_name="account.account",
        string="Cuenta de gasto de subarrendamiento",
        company_dependent=True,
        ondelete="restrict",
        domain=ACCOUNT_DOMAIN,
        help="Cuenta de gasto para las facturas de proveedor de "
        "subarrendamiento. Si se deja vacía, se usa la cuenta de gasto del "
        "producto o de su categoría.",
    )
    rental_income_account_id = fields.Many2one(
        comodel_name="account.account",
        string="Cuenta de ingreso de renta",
        company_dependent=True,
        ondelete="restrict",
        domain=ACCOUNT_DOMAIN,
        help="Cuenta de ingreso para las líneas de renta. Si se deja vacía, se "
        "usa la cuenta de ingreso del producto o de su categoría.",
    )
