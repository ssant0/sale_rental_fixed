# Plan: Avisos y calendario en `sale_rental_fixed`

Plan de trabajo de los avisos internos y del calendario de rentas.
Documentación interna del desarrollo; no es código del módulo.

Estado: **implementado** (dic 2026). Pendiente la prueba manual en el
navegador y la configuración del despliegue (correo saliente, bot y
URL pública).

## Objetivo

Que el equipo vea las rentas confirmadas en el calendario de Odoo y se entere
de los cambios sin revisar las cotizaciones una por una. El módulo debe:

1. Crear tres eventos en el calendario al confirmar una renta: entrega, evento
   y recolección.
2. Avisar una sola vez por acción al grupo de Telegram y por correo cuando se
   confirma o se cancela una renta.
3. Mantener el calendario al día: si cambian las fechas o el domicilio de una
   renta confirmada, los eventos se actualizan; si se cancela, se eliminan.
4. Avisar una sola vez cuando se reprograma una renta confirmada.
5. Mandar por Telegram las alertas diarias que hoy solo llegan por correo, y
   agregar un recordatorio el día antes de la entrega.

## Decisiones acordadas

Estas decisiones se tomaron con el equipo antes de escribir el plan. No se
cambian sin volver a consultarlo.

| Tema | Decisión |
|---|---|
| Eventos | Tres por renta: **Entrega** (fecha y hora), **Evento** (día completo) y **Recolección** (fecha y hora). La entrega puede caer uno o varios días antes del evento. |
| Quién los ve | Los usuarios de los grupos *Usuario de rentas* y *Administrador de rentas*, todos como invitados del mismo evento. |
| Dónde se consulta | La app Calendario de Odoo, desde el navegador. No se sincroniza con Google Calendar. |
| Avisos de Telegram | Un solo grupo del equipo, con un bot nuevo. El token y el grupo se configuran en Ajustes de Odoo, por empresa. |
| Avisos por correo | A los destinatarios que ya usa el módulo: administradores de rentas, creador de la cotización y vendedor. |
| Cantidad de avisos | **Uno por acción.** Confirmar o cancelar una renta produce un solo mensaje de Telegram y un solo correo, nunca uno por evento. |
| Reprogramación | Al cambiar cualquiera de las tres fechas de una renta confirmada se envía un solo mensaje de Telegram y un solo correo, con las fechas anteriores y las nuevas. Cambiar el domicilio o el cliente solo actualiza los eventos, sin aviso. |
| Cancelación | Odoo pide el motivo, que se guarda en la cotización y va en los dos avisos. |
| Al terminar la renta | Al entregar, devolver y cerrar no se avisa. Los eventos se quedan en el calendario como historial. |
| Notas | Sin cambios por ahora (ver "Fuera de alcance"). |

## Reglas que se deben cumplir

- **Un aviso por acción.** Odoo envía por su cuenta un correo de invitación a
  cada invitado cada vez que se crea o se mueve un evento del calendario. Con
  tres eventos por renta, cada persona recibiría tres correos al confirmar y
  tres más al mover fechas. El módulo crea y actualiza sus eventos con esa
  opción apagada: los únicos avisos son los del módulo.
- **Un aviso nunca bloquea la operación.** Si Telegram o el correo fallan, la
  renta se confirma o se cancela igual y el fallo queda en el registro de Odoo.
  Es la misma conducta que ya tienen los avisos del cron.
- **El cliente no ve nada de esto.** Los eventos y los avisos son internos. El
  domicilio de entrega y los artículos sí van, porque son datos de operación.
- **Manejo interno del subarrendamiento.** Los eventos, los mensajes de
  Telegram y los correos nunca mencionan órdenes de subarrendamiento ni el
  faltante de inventario. Sigue aplicando la regla de oro del plan de
  subarrendamiento.
- **La cotización manda sobre el calendario.** Si alguien mueve un evento a
  mano en el calendario, el cambio dura hasta la próxima modificación de la
  cotización, que lo vuelve a poner como está la cotización.
- **Sin datos de despliegue en el repositorio.** El token del bot, el
  identificador del grupo, los correos y el dominio se capturan en Odoo, nunca
  en el código ni en la documentación.

## Flujo de trabajo

1. **Confirmar una renta:** Odoo valida los datos como hasta hoy, crea los tres
   eventos con el equipo invitado y envía un mensaje de Telegram y un correo.
2. **Reprogramar una renta confirmada** (cambiar la fecha del evento, la
   entrega o la recolección): los tres eventos se actualizan y se envía un
   mensaje de Telegram y un correo con las fechas anteriores y las nuevas.
3. **Cambiar el domicilio o el cliente de una renta confirmada:** los tres
   eventos se actualizan sin enviar avisos.
4. **Cancelar una renta confirmada:** Odoo pide el motivo, elimina los tres
   eventos, cancela la cotización y envía un mensaje de Telegram y un correo.
5. **Volver a confirmar una renta cancelada:** los eventos se crean de nuevo,
   sin duplicar los anteriores.
6. **Cada día (cron):** recordatorio el día antes de la entrega, recordatorio
   el día antes de la recolección y alerta de retraso. Los tres por correo y
   por Telegram.

## Fases

### Fase 1 — Configuración de Telegram (terminada)

- Dos campos en la empresa: **Token del bot de Telegram** e **Id del grupo de
  Telegram**.
- Se capturan en Ventas → Configuración, en una sección *Rentas*, visible solo
  para administradores de rentas.
- Botón **Enviar mensaje de prueba** para comprobar que el token y el grupo
  funcionan.
- Función única para enviar mensajes de Telegram. Si no hay token o grupo
  configurado, no envía nada y no marca error; si Telegram rechaza el mensaje,
  queda anotado en el registro de Odoo.
- Si el mensaje es más largo de lo que acepta Telegram, se recorta la lista de
  artículos.

### Fase 2 — Eventos del calendario (terminada)

- Se agrega `calendar` a las dependencias del módulo. Es un módulo estándar de
  Odoo; hoy no queda instalado por las dependencias actuales, así que al
  actualizar el módulo aparecerá la app **Calendario**.
- Al confirmar una renta se crean tres eventos ligados a la cotización:
  - **Entrega:** empieza a la hora de entrega y dura una hora. Lugar: el
    domicilio de entrega.
  - **Evento:** día completo en la fecha del evento.
  - **Recolección:** empieza a la hora de recolección y dura una hora. Lugar:
    el domicilio de entrega.
- Título de cada evento: tipo, número de cotización y nombre del cliente
  (por ejemplo `Entrega · S00123 · Cliente`).
- Descripción de los tres: enlace a la cotización, cliente, las tres fechas,
  domicilio de entrega y la lista de artículos con cantidad.
- Invitados: los contactos de todos los usuarios de los grupos de rentas, con
  asistencia ya aceptada para que Odoo no les pregunte si asistirán.
- Etiqueta **Renta** en los tres eventos, para filtrarlos o darles color.
- La cotización guarda cuáles son sus tres eventos, de modo que nunca se
  crean dos veces.
- Si una renta confirmada cambia de fechas, de cliente o de domicilio, los
  eventos se actualizan. Si alguien borró uno en el calendario, se vuelve a
  crear.
- Cada vez que se guarda una renta confirmada se actualiza la lista de
  invitados, de modo que incluya a los usuarios que hayan entrado al equipo.
- Botón **Crear eventos en el calendario** en las rentas confirmadas que no
  tienen eventos, para las rentas que ya estén confirmadas cuando se instale
  esta función.

### Fase 3 — Avisos al confirmar, reprogramar y cancelar (terminada)

- Plantillas de correo nuevas: *Renta confirmada*, *Renta reprogramada* y
  *Renta cancelada*, con el mismo estilo de las que ya existen.
- Mensaje de Telegram con el mismo contenido: número, cliente, las tres
  fechas, domicilio, total y un enlace para abrir la cotización en el
  navegador.
- En las fechas y horas se usa la zona horaria de la empresa.
- **Reprogramar:** si al guardar una renta confirmada cambió alguna de las tres
  fechas, los eventos se actualizan y se envía un solo mensaje de Telegram y un
  solo correo de *Renta reprogramada*, con las fechas anteriores y las nuevas.
  No se avisa si solo cambió el domicilio o el cliente.
- Si las fechas se cambian en dos guardados distintos, llegan dos avisos, uno
  por cada cambio.
- **Cancelar renta:** botón nuevo en las rentas confirmadas. Abre una ventana
  que pide el motivo (obligatorio), lo guarda en *Motivo de cancelación*,
  elimina los tres eventos y cancela la cotización. En ese caso el botón
  *Cancelar* de Odoo se oculta.
- Si una renta confirmada se cancela por otro camino (por ejemplo, desde la
  lista de cotizaciones), el módulo hace lo mismo pero sin motivo.
- Las cotizaciones de renta que aún no se confirman se cancelan con el botón
  de siempre: no tienen eventos ni generan avisos.
- El mensaje de cancelación aclara que la entrega, el evento y la recolección
  se quitaron del calendario.

### Fase 4 — Alertas diarias (terminada)

- Las dos alertas que ya existen (recordatorio de recolección y renta
  atrasada) se envían también por Telegram.
- Nueva alerta *Recordatorio de entrega*, el día antes de la fecha de entrega,
  por correo y por Telegram. Hoy no existe ningún aviso antes de la entrega.
- Cada alerta se envía una sola vez. Al cambiar la fecha de entrega se vuelve
  a habilitar su recordatorio, igual que ya pasa con la recolección.
- Se aprovecha el cron diario que ya existe; no se agrega otro.
- Se corrige el texto del correo de renta atrasada, que hoy dice "sigue sin
  devolverse" aunque también se envía cuando la renta nunca se entregó. Es un
  pendiente de la auditoría.

### Fase 5 — Documentación y versión (terminada)

- `README.md`, `README.es.md`, `__manifest__.py` y `AGENTS.md`.
- El README explica cómo crear el bot, agregarlo al grupo y obtener el
  identificador del grupo, sin incluir datos de ningún despliegue.

## Requisitos del despliegue

Son tareas de configuración en el Odoo de la empresa, fuera del repositorio:

1. Servidor de correo saliente configurado en Odoo y correo de la empresa en
   Ajustes. Sin esto, los correos se quedan en Odoo con error de envío.
2. Bot creado con BotFather y agregado al grupo del equipo.
3. Dirección pública de Odoo guardada en Ajustes, para que los enlaces de los
   mensajes de Telegram abran la cotización.

## Limitaciones conocidas

- **Usuarios que entran al equipo después.** Los eventos ya creados no se
  actualizan al dar de alta a un usuario en los grupos de rentas; se actualiza
  cada renta cuando se vuelva a guardar.

## Fuera de alcance

- Notas en el calendario o en la cotización. El campo de la derecha de la
  cotización es *Términos y condiciones*: se imprime en el PDF de confirmación,
  así que no se debe usar para notas internas y no se copia a los eventos.
- Sincronización con Google Calendar u otros calendarios externos.
- Avisos al entregar, devolver o cerrar una renta.
- Avisos de Telegram para las devoluciones a proveedores del subarrendamiento.
- Correos al cliente.

## Archivos previstos

| Archivo | Cambio |
|---|---|
| `__manifest__.py` | Dependencia `calendar`, archivos nuevos y versión |
| `models/sale_order.py` | Eventos de la renta, su creación y actualización, avisos al confirmar, reprogramar y cancelar, envío por Telegram, recordatorio de entrega en el cron |
| `models/sale_rental_cancel.py` (nuevo) | Ventana que pide el motivo de cancelación |
| `models/res_company.py` (nuevo) | Token del bot e identificador del grupo |
| `models/res_config_settings.py` (nuevo) | Los dos campos en Ventas → Configuración |
| `views/sale_order_views.xml` | Botones *Cancelar renta* y *Crear eventos en el calendario* |
| `views/sale_rental_cancel_views.xml` (nuevo) | Ventana del motivo |
| `views/res_config_settings_views.xml` (nuevo) | Sección *Rentas* en Configuración |
| `data/rental_mail_templates.xml` | Plantillas de renta confirmada, renta reprogramada, renta cancelada y recordatorio de entrega |
| `data/calendar_event_type.xml` (nuevo) | Etiqueta *Renta* |
| `README.md`, `README.es.md` | Uso de avisos, calendario y configuración de Telegram |

## Archivos que se deben seguir respetando

- `models/stock_picking.py` y `models/subrental.py` no cambian. La entrega, la
  devolución y el subarrendamiento siguen igual.
- `report/rental_report.xml` no cambia. Los PDF de renta no llevan nada de
  esto.
- `data/ir_cron.xml` no cambia. El cron ya llama al método del módulo y las
  alertas nuevas van dentro de ese método.
- `data/rental_mail_templates.xml` es `noupdate="1"`: las plantillas nuevas se
  pueden agregar ahí, pero editar las existentes solo aplica en instalaciones
  nuevas. El cambio al texto de renta atrasada necesita un ajuste directo en
  la base de datos.

## Verificación manual

**Hecho (dic 2026):** instalación limpia en `odoo:19.0` Community (Docker) y

corrida automatizada de 26 comprobaciones por `odoo shell`: confirmación con
tres eventos y un solo correo, sin correos de invitación, reprogramación con
un aviso y eventos reubicados, cambio de domicilio sin aviso, cancelación con
motivo y cero eventos, reconfirmación sin duplicados, recordatorio de entrega
del cron una sola vez y Telegram omitido sin error (sin configurar y con
token inválido). Pendiente: los pasos del navegador y los del Odoo de la
empresa con el bot y el correo configurados.

Entorno de pruebas local (Docker, sin servidor de correo ni bot real):

1. Confirmar una renta: aparecen tres eventos en Calendario, con el equipo
   invitado y la etiqueta *Renta*, y no se generan correos de invitación.
2. Revisar Correo saliente: un solo correo de *Renta confirmada*.
3. Cambiar la fecha de entrega de una renta confirmada: el evento de entrega
   se mueve, no se duplica ninguno y Correo saliente tiene un solo correo de
   *Renta reprogramada* con la fecha anterior y la nueva.
4. Cambiar solo el domicilio de una renta confirmada: los eventos se actualizan
   y no se genera ningún aviso.
5. Borrar a mano el evento de recolección y volver a guardar la cotización:
   el evento reaparece.
6. Cancelar con *Cancelar renta*: pide el motivo, quedan cero eventos en el
   calendario, la cotización queda cancelada con su motivo y hay un solo
   correo de *Renta cancelada*.
7. Cancelar desde la lista de cotizaciones: mismo resultado, sin motivo.
8. Cancelar una cotización sin confirmar: no hay eventos ni avisos.
9. Volver a borrador una renta cancelada y confirmarla: hay tres eventos
   nuevos.
10. Sin token configurado, confirmar una renta: todo funciona y el registro
   indica que no se envió el aviso de Telegram.
11. Poner la entrega en mañana y ejecutar el cron desde la consola de Odoo:
    llega un solo recordatorio de entrega.
12. Imprimir cotización y Confirmación de renta: nada de avisos ni de
    subarrendamiento.

En el Odoo de la empresa, con el bot y el correo configurados:

13. *Enviar mensaje de prueba* desde Configuración llega al grupo.
14. Confirmar, reprogramar y cancelar una renta de prueba: llega un mensaje y
    un correo en cada caso, y el enlace abre la cotización en el navegador del
    celular.
15. Abrir Calendario con un usuario de rentas y con el administrador: ambos
    ven los tres eventos.

Cada fase se verifica con `odoo -d <db> -u sale_rental_fixed --stop-after-init`.
