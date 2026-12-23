{
    "name": "Renta de Productos por Evento",
    "version": "19.0.1.15.0",
    "summary": "Renta de productos por evento, con cotizaciones separadas de venta.",
    "description": """
Renta de Productos por Evento
=============================

Módulo genérico para rentar productos con una tarifa **por día** multiplicada
por los días de renta del evento. Un mismo producto puede venderse y rentarse.

- Una cotización es de **venta o de renta**, nunca las dos.
- Menú **Rentas** separado de Ventas, reutilizando el flujo de `sale.order`.
- Productos con tarifa de renta diaria propia y cuenta de ingreso de renta
  separada.
- Fechas del evento, entrega y recolección a nivel de cotización.
- Días de renta calculados de Entrega/Recolección (días naturales, mínimo 1),
  editables en la cotización y nunca impresos en el PDF.
- Domicilio de entrega capturado manualmente en cada cotización de renta.
- Movimientos reales de inventario al entregar y devolver.
- PDF de renta con nombre y RFC del cliente, sin su domicilio.
- PDF de confirmación propio con línea de firma manual al pie de la página.
- Reportes de rentas activas y retrasos.
- Aviso interno de posible subarrendamiento cuando el inventario propio no
  alcanza, con órdenes de subarrendamiento que mueven inventario, registran
  el costo y generan la factura de proveedor. El cliente nunca los ve.

Este módulo no incluye datos, dominios ni credenciales de ningún cliente: cada
despliegue vive en su propio repositorio.
""",
    "author": "ssant0",
    "website": "https://github.com/ssant0/sale_rental_fixed",
    "license": "LGPL-3",
    "category": "Sales/Sales",
    "depends": ["sale", "sale_stock", "stock", "account", "mail", "calendar"],
    "data": [
        "security/rental_security.xml",
        "security/ir.model.access.csv",
        "views/product_views.xml",
        "report/rental_report.xml",
        "views/sale_order_views.xml",
        "views/sale_rental_cancel_views.xml",
        "views/subrental_views.xml",
        "views/rental_active_views.xml",
        "views/rental_report_views.xml",
        "views/menus.xml",
        "views/res_config_settings_views.xml",
        "data/subrental_sequence.xml",
        "data/calendar_event_type.xml",
        "data/rental_mail_templates.xml",
        "data/ir_cron.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}
