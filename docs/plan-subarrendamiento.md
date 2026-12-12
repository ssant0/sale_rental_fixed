# Plan: Subarrendamiento en `sale_rental_fixed`

Plan de trabajo de la función de subarrendamiento. Documentación interna del
desarrollo; no es código del módulo.

## Objetivo

Cuando el inventario propio no alcanza para una renta, se subarrendan bienes a
un proveedor. El módulo debe:

1. Avisar en la cotización de renta que posiblemente hace falta subarrendar.
2. Ofrecer una sección **Subarrendamiento** dentro del menú **Rentas** con
   órdenes de subarrendamiento que actualizan el inventario.
3. Llevar la fecha de devolución al proveedor y enviar correos para no olvidarla.
4. Registrar el costo y el pago al subarrendador para que entre a contabilidad.

## Regla de oro: manejo interno

El cliente nunca debe enterarse de que algo se subarrendó.

- No se toca `report/rental_report.xml` ni ningún PDF.
- No se publica nada sobre subarrendamiento en el chatter de `sale.order`
  (el cliente puede ser seguidor).
- Los movimientos de inventario de subarrendamiento no se ligan a la orden de
  venta (`sale_id` y `sale_line_id` vacíos), así no aparecen en sus entregas ni
  en el portal.

## Flujo de trabajo

1. **Cotización de renta:** alerta interna "Posible necesidad de subarrendar"
   con el faltante por producto.
2. **Desde la alerta:** botón "Crear orden de subarrendamiento" abre una orden
   nueva vinculada a la cotización y con las líneas faltantes.
3. **Orden:** proveedor, fechas y costo por línea.
   Estados: Borrador → Recibido → Devuelto, o Cancelada.
4. **Recibir:** entra el bien al inventario y la alerta de la cotización se
   actualiza.
5. **Entregar y devolver la renta:** igual que hoy, con inventario propio que
   ahora incluye lo subarrendado.
6. **Devolver al proveedor:** saca el bien del inventario; la orden queda
   Devuelta.
7. **Correos:** aviso el día antes de la fecha de devolución y otro si se
   vence sin devolver.

## Fases

### Fase 1 — Alerta de disponibilidad (terminada)

- Campos internos en `sale.order.line`: `rental_disponible`, `rental_faltante`.
- Faltante = cantidad pedida
  − existencia del almacén de la cotización
  − cantidad comprometida en otras rentas confirmadas con fechas que se
    traslapan
  − reservado para ventas normales.
- Alerta amarilla en el formulario de la cotización, solo para rentas.
- Columnas Disponible y Faltante en las líneas de la cotización.
- Solo aplica a productos almacenables.

### Fase 2 — Orden de subarrendamiento (terminada)

- Modelo nuevo `sale.rental.subrental` con líneas.
- Campos: proveedor, renta de origen, fecha de recepción, fecha de devolución
  al proveedor, estado, notas, movimientos.
- Costo por línea: costo por día × días × cantidad. Los días se calculan con
  las fechas de la orden; al venir de una renta se toman sus fechas.
- Costo total en la orden.
- Campo "Costo de subarrendamiento (por día)" en el producto como valor inicial.
- Botón "Crear orden de subarrendamiento" en la alerta de la cotización.
- Numeración propia (SUB-00001), lista, búsqueda y formulario.
- Menú Rentas → Órdenes de subarrendamiento.

### Fase 3 — Inventario (terminada)

- "Recibir" crea y valida una entrada Proveedores → almacén.
- "Devolver al proveedor" crea y valida una salida almacén → Proveedores.
- Si la validación automática falla, el movimiento queda pendiente en
  Inventario y la orden se actualiza al validarlo a mano.
- La existencia pedida en órdenes de subarrendamiento vinculadas se suma a la
  disponibilidad de la cotización.

### Fase 4 — Costo, factura y pago (terminada)

- Botón "Crear factura de proveedor" genera una factura de gasto a nombre del
  subarrendador con el detalle y costo de la orden.
- Factura de proveedor normal de Odoo: entra al libro de compras, al pasivo por
  pagar y como gasto.
- Impuestos: los de compra del producto, editables en la factura.
- Cuenta de gasto: la del producto, salvo que el producto tenga "Cuenta de
  gasto de subarrendamiento".
- La factura se puede crear en cualquier estado excepto Cancelada, también en
  borrador, para cubrir un anticipo antes de recibir el bien. Toma una copia
  del costo: si después cambia la orden, la factura no se actualiza.

> Ajuste durante la implementación: la factura se crea directamente desde la
> orden, sin orden de compra, porque el bien se regresa al proveedor sin nota
> de crédito.
- La orden muestra la factura ligada y su estado de pago.
- El pago se registra con el botón nativo "Registrar pago" de la factura.
- El usuario que crea la factura necesita permiso de Contabilidad
  (facturación de proveedores).

Decisión: factura directa desde la orden, sin orden de compra. Un
subarrendamiento es un gasto por uso temporal, no una compra: el bien se
regresa al proveedor sin nota de crédito, lo cual no cuadra con la contabilidad
de compras de Odoo. El inventario solo controla cantidades.

### Fase 5 — Correos y cambios en acciones existentes (terminada)

- Plantilla "Subarrendamiento por devolver" enviada por el cron diario de
  rentas a los administradores de rentas y al creador de la orden.
- Cada aviso se envía una vez y se reinicia al cambiar la fecha de devolución.
- "Entregar" se bloquea si algún artículo del movimiento no se puede reservar
  con existencia, para no dejar inventario en negativo. No se bloquea cuando el
  faltante de la alerta es solo una estimación por fechas y sí hay existencia.
- Al devolver una renta con subarrendamientos recibidos, aviso para no
  olvidar la devolución al proveedor (no bloquea).

### Fase 6 — Documentación y versión (terminada)

- `README.md`, `README.es.md`, `__manifest__.py`.

## Pendientes

### Pruebas en Odoo (no hechas)

Las fases 1 a 5 se escribieron sin una instancia de Odoo: solo se comprobó
que el Python compila y que el XML es válido. Antes de depender de la
función, actualizar el módulo y recorrer la verificación manual de arriba.

Puntos que no se pudieron comprobar, del más al menos riesgoso:

1. Que Entregar funcione: depende de un campo de Odoo
   (`stock.move.product_qty`) que no se pudo confirmar en la versión 19.
2. Que el cron envíe los dos correos de devolución al proveedor: la orden de
   subarrendamiento no tiene chatter.
3. Crear la factura de proveedor: líneas, impuestos, cuenta de gasto y estado
   de pago; con la contabilidad mexicana, que valide normalmente.
4. Que un usuario de rentas sin permisos de Inventario pueda recibir y
   devolver; mismo permiso que ya exige el botón Entregar.
5. Almacenes con recepción o entrega en varios pasos, y el nombre de los
   movimientos (la devolución al proveedor se numera como una recepción).
6. Productos con número de serie: el movimiento queda pendiente y la orden
   debe pasar a Recibido al validarlo en Inventario.
7. El cálculo del faltante con reservas y rentas con fechas que se cruzan, y
   la colocación del aviso y de las columnas en el formulario.
8. Que los PDF de la renta no muestren nada de subarrendamiento.

### Otros pendientes

- Publicar `develop`: los merges están solo en local.
- Devoluciones parciales al proveedor: hoy siempre se devuelve todo.
- Solo cuentan para la disponibilidad las órdenes de subarrendamiento
  ligadas a la renta.
- No hay reporte de margen (ingreso de renta contra costo de subarrendamiento),
  aunque los datos ya existen.

## Archivos previstos

| Archivo | Cambio |
|---|---|
| `models/subrental.py` (nuevo) | Orden de subarrendamiento y sus líneas |
| `models/account_move.py` (nuevo) | Enlace factura ↔ orden de subarrendamiento |
| `models/sale_order_line.py` | Disponible y faltante |
| `models/sale_order.py` | Cálculo de disponibilidad, botón, bloqueo en Entregar, cron |
| `models/stock_picking.py` | Actualizar la orden al validar sus movimientos |
| `models/product.py` | Costo de subarrendamiento por día y cuenta de gasto |
| `views/subrental_views.xml` (nuevo) | Lista, formulario y búsqueda |
| `views/sale_order_views.xml` | Alerta, botón y columnas |
| `views/product_views.xml` | Campos de costo y cuenta de gasto |
| `views/menus.xml` | Menú y acción de subarrendamiento |
| `security/ir.model.access.csv` (nuevo) | Permisos del modelo nuevo |
| `data/` (archivo nuevo) | Numeración de órdenes |
| `data/rental_mail_templates.xml` | Plantilla de correo nueva |

## Decisiones tomadas por defecto

- El bien pasa por el almacén propio (proveedor → almacén → cliente).
- La alerta descuenta lo comprometido en otras rentas con fechas traslapadas.
- Se usa el almacén de la cotización.
- Al devolver la renta con subarrendamientos pendientes solo se avisa.

## Verificación manual

1. Cotización de renta con más cantidad de la que hay: alerta con el faltante.
2. Crear la orden desde la alerta, recibir y comprobar que la alerta
   desaparece y que el inventario subió.
3. Crear la factura de proveedor, registrar el pago y comprobar en contabilidad
   el gasto, el pasivo y la salida bancaria.
4. Entregar y devolver la renta; devolver al proveedor y comprobar que el
   inventario vuelve al valor inicial.
5. Cambiar la fecha de devolución a ayer y ejecutar el cron desde la consola
   de Odoo: debe llegar un solo correo.
6. Imprimir cotización y Confirmación de renta: nada de subarrendamiento.

Cada fase se verifica con `odoo -d <db> -u sale_rental_fixed --stop-after-init`.
