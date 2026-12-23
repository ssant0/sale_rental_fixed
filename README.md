# 🎪 Renta de Productos por Evento

**English** · **[Español](README.es.md)**

Per-day product rentals for events in Odoo 19, kept separate from regular sales quotations.

![Odoo](https://img.shields.io/badge/Odoo-19.0-875A7B?logo=odoo&logoColor=white)
![Version](https://img.shields.io/badge/version-19.0.1.14.0-green)
![Python](https://img.shields.io/badge/python-3.10%2B-blue?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-LGPL--3-blue)
![Tests](https://img.shields.io/badge/tests-manual-lightgrey)

## Description

`sale_rental_fixed` adds a rental mode to Odoo's sales flow for businesses that rent products per event — party gear, audio equipment, furniture, tools — charging a per-day tariff multiplied by the number of rental days. A quotation is either a sale or a rental, never both, and rentals live in their own **Rentas** menu with their own lifecycle, PDF confirmation and reports. A single product can be sold and rented at the same time, with a separate rental tariff and an optional dedicated rental income account.

## Table of Contents

- [Description](#description)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Environment Variables](#environment-variables)
- [Usage](#usage)
- [Development](#development)
- [Available Commands](#available-commands)
- [Configuration](#configuration)
- [Rental Lifecycle](#rental-lifecycle)
- [Module Structure](#module-structure)
- [Reports and Automations](#reports-and-automations)
- [Scope and Limitations](#scope-and-limitations)
- [Contributing](#contributing)
- [License](#license)

## Tech Stack

- **Platform:** Odoo 19.0 Community
- **Language:** Python 3
- **Framework:** Odoo ORM, QWeb reports, XML data and views
- **Dependencies:** `sale`, `sale_stock`, `stock`, `account`, `mail`, `calendar` (standard Odoo only)
- **Database:** PostgreSQL
- **Interface language:** Spanish (es_MX)

## Prerequisites

- **Odoo 19.0 Community** with the `sale`, `sale_stock`, `stock`, `account`, `mail` and `calendar` modules available (they ship with Odoo). In Odoo 19, `sale` no longer installs `sale_stock` on its own; the addon requires it explicitly. The `calendar` dependency installs the **Calendar** app.
- **Python 3.10 or newer**, matching the interpreter of your Odoo 19 installation.
- **PostgreSQL** at the version supported by your Odoo 19 deployment.
- The module folder placed **one level below** a directory listed in `addons_path`, keeping the folder name `sale_rental_fixed`.

## Installation

1. Clone the repository into an addons directory:

   ```bash
   git clone <repository-url> /path/to/custom-addons/sale_rental_fixed
   ```

   > [!IMPORTANT]
   > Odoo scans one level under each `addons_path` entry. Do not nest the module deeper than `/path/to/custom-addons/sale_rental_fixed`.

2. Add the parent directory to `addons_path` in your `odoo.conf`:

   ```ini
   [options]
   addons_path = /path/to/odoo/addons,/path/to/custom-addons
   ```

3. Install the module (the technical name equals the folder name):

   ```bash
   odoo -d <db> -i sale_rental_fixed --stop-after-init
   ```

   If you run Odoo from source, use `odoo-bin` instead of `odoo`.

4. Restart Odoo and open **Apps**, then search for **Renta de Productos por Evento**.

## Environment Variables

The module reads **no environment variables** of its own.

| Variable | Description | Environment | Required |
|---|---|---|---|
| — | The module has no configuration through environment variables | All | — |

Deployment settings come from the standard Odoo configuration file:

| Option | Description | Environment | Required |
|---|---|---|---|
| `addons_path` | Directory that contains `sale_rental_fixed` | All | Yes |
| `db_name` | Database where the module is installed | All | Yes |
| `db_user` / `db_password` | PostgreSQL credentials | All | Per deployment |

> [!NOTE]
> Never commit `odoo.conf`, database dumps, or credentials to this repository.

## Usage

1. **Enable a product for rental.** Go to **Sales → Products**, open a product and use the **Renta** tab:
   - Check **Se puede rentar**.
   - Set **Tarifa de renta (por día)**.
   - Optionally set **Cuenta de ingreso de renta** (visible to accounting users).

2. **Create a rental quotation.** Go to **Rentas → Cotizaciones de renta → New**. The order opens with **Es renta** enabled; pick the customer, fill **Fecha del evento**, **Entrega**, **Recolección** and **Domicilio de entrega**, and add products. Only products with *Se puede rentar* are accepted. The rental quotation list shows **Fecha del evento**, **Entrega** and **Recolección** as columns visible by default; the column selector (the gear icon) hides them or shows the delivery address, salesperson, rental days and statuses.

3. **Confirm the order.** Confirmation requires the three dates and the delivery address, and the collection must not precede delivery. The rental days (**Días de renta**) are computed as the calendar-day difference between Entrega and Recolección, minimum 1, and stay editable on the order form; each line's price is the per-day tariff multiplied by those days, and remains editable. Confirming creates three events in the **Calendar** (delivery, event day and collection, with the team invited) and sends a single notice by email and to the Telegram group.

   While the quotation is a draft — and until a confirmed rental is delivered — the order shows an internal warning **Posible necesidad de subarrendar** when a line asks for more units than the estimated stock for the rental dates. Each line shows *Disponible* (estimated stock) and *Faltante* (shortage). The estimate is the on-hand quantity of the order's warehouse, minus the quantity committed in other confirmed rentals whose dates overlap this one and the quantity reserved for regular sales, plus the quantity on draft subrental orders linked to the quotation. It covers storable products only, is informational (nothing is blocked) and never appears on PDFs or reaches the customer.

4. **Run the rental** from the order header:
   - **Entregar** — validates the outgoing stock pickings and moves the rental to *Activo*. It is blocked when some product cannot be reserved with on-hand stock; receive a subrental order or adjust the quantities first.
   - **Devolver** — creates and validates the return picking, moving the rental to *Devuelto*, and reminds the user when subleased goods still have to go back to the supplier.
   - **Cerrar renta** — closes a returned rental.
   - **Confirmación de renta** — prints the rental PDF.
   - **Crear eventos en el calendario** — visible only on confirmed rentals without events; meant for rentals confirmed before this feature was installed.
   - **Cancelar renta** — asks for the reason (required), stores it on the order, removes the three calendar events and notifies the team. It replaces the native cancel button on confirmed rentals; cancelling an unconfirmed quotation uses the native button and sends no notices.

   Changing any of the three dates of a confirmed rental updates the events and sends a single *Renta reprogramada* notice with the previous and the new dates; changing the delivery address or the customer only updates the events. Delivered, returned or closed rentals keep their events on the calendar as history and raise no notices.

5. **Review the reports.** Go to **Rentas → Reportes** for active rentals, late rentals, and a rent-vs-sale income pivot/graph.

> [!NOTE]
> Deliveries and returns can also be validated from **Inventory**. The module syncs the rental status when a picking is validated, but closing a rental is always a manual step on the order.

## Development

There is **no test suite, linter or formatter** in this repository; verification is manual. After changing any Python, XML or data file, update the module — restarting Odoo alone does not reload them:

```bash
odoo -d <db> -u sale_rental_fixed --stop-after-init
```

To exercise the scheduled notification logic from an Odoo shell:

```bash
odoo shell -d <db>
```

```python
env['sale.order']._cron_rental_notifications()
```

Manual acceptance check:

1. Product → **Renta** tab: `Se puede rentar` on, tariff set.
2. Rental quotation with the three dates, the delivery address and a rentable product, confirmed.
3. **Entregar** → *Activo*; **Devolver** → *Devuelto*; **Cerrar renta** → *Cerrado*.
4. **Rentas → Reportes**: active rentals, late rentals, income.
5. Rental quotation asking for more units than in stock: the stock-shortage warning shows the shortage, and **Crear orden de subarrendamiento** opens a subrental order with the rental dates and the missing products.
6. On the subrental order: **Recibir** raises the stock and clears the warning, **Crear factura de proveedor** creates the vendor bill, and **Devolver al proveedor** lowers the stock back.
7. Confirm a rental: three **Calendar** events with the **Renta** tag and the team invited, one *Renta confirmada* email and one Telegram message. Changing a date updates the events and notifies once; **Cancelar renta** asks for the reason, leaves zero events and notifies once.

> [!WARNING]
> `data/ir_cron.xml` and `data/rental_mail_templates.xml` are loaded with `noupdate="1"`. A module update will **not** overwrite records that already exist in the database; edit them through the UI or add a migration.

## Available Commands

| Command | What it does |
|---|---|
| `odoo -d <db> -i sale_rental_fixed --stop-after-init` | Installs the module and exits |
| `odoo -d <db> -u sale_rental_fixed --stop-after-init` | Upgrades the module after code, view or data changes |
| `odoo shell -d <db>` | Opens an interactive shell for debugging and cron testing |
| `odoo-bin ...` | Same commands when running Odoo from source |

## Configuration

**Access rights.** Assign users in **Settings → Users** under the **Rentas** section:

| Group | Grants |
|---|---|
| **Usuario de rentas** | Access to the **Rentas** menu, own rental quotations (implies *Sales / User*) |
| **Administrador de rentas** | All rental quotations, sales and rental configuration (implies *Usuario de rentas* and *Sales / Administrator*) |

Administrators (`base.user_root`, `base.user_admin`) are added to **Administrador de rentas** on install.

**Accounting.** Rental invoice lines use **Cuenta de ingreso de renta** when the product defines one; otherwise the product or category income account is used. The field is company-dependent and cannot point to receivable, payable, cash, credit card or off-balance accounts.

**Subleasing costs.** The **Crear factura de proveedor** button on a subrental order (**Rentas → Órdenes de subarrendamiento**) creates a vendor bill for the sublessor with one expense line per product, priced at the order's cost per day multiplied by its days. The bill takes the product's purchase taxes and expense account, unless the product defines **Cuenta de gasto de subarrendamiento**; both can be adjusted on the bill. Creating the bill and registering its payment with the native **Registrar pago** button require accounting access rights. The order shows its bills and their payment status, and nothing about them reaches the customer.

**Telegram.** Rental notices reach the Telegram group configured in **Sales → Settings → Avisos de renta por Telegram** (rental managers only, per company):

1. Create the bot with **@BotFather** (`/newbot`) and paste its token.
2. Add the bot to the team group and post a message mentioning it (`@botname`); if it does not show up, disable the bot's **privacy mode** in BotFather and try again.
3. Click **Detectar grupo**: the module queries the bot API and stores the group id.
4. Click **Enviar mensaje de prueba** to check the setup.

The token and the group id are stored only in the database, never in the repository. Without configuration the module works the same and simply skips Telegram notices; delivery errors are logged. For the links to open the quotation from a phone, the public Odoo address must be set in Settings.

**Notifications.** Notices are internal: one Telegram message and one email per rental and per action, with no calendar invitation emails.

- On **confirmation**: dates, delivery address, products, total and a link to the quotation.
- On **rescheduling** (any of the three dates changed): previous and new dates. Changing dates in two separate saves sends two notices, one per change.
- On **cancellation**: the captured reason (when **Cancelar renta** was used) and confirmation that the calendar events were removed.

The daily cron **Rentas: recordatorios y retrasos** sends, once per event:

- a delivery reminder when the delivery datetime falls within the next 24 hours and the rental is still *Por entregar*;
- a collection reminder when the collection datetime falls within the next 24 hours;
- a late alert when the collection datetime has passed and the rental is still *Por entregar* or *Activo*.

Email recipients are the active users of **Administrador de rentas** plus the order's creator and salesperson, with duplicate addresses removed; the Telegram message goes to the configured group. Changing **Entrega** re-arms the delivery reminder; changing **Recolección** re-arms the collection reminder and the late alert. Email delivery requires the outgoing mail server configured in Odoo; without it, emails stay in Odoo with a delivery error.

> [!WARNING]
> The **Rentas: alerta de retraso** template is loaded with `noupdate="1"`. Installs made before its wording was fixed keep the old text ("sigue sin devolverse"): fix it by hand in **Settings → Technical → Mail Templates**.

The same cron covers subrental orders, once per event:

- a return reminder when **Fecha de devolución al proveedor** is today or tomorrow;
- an overdue alert once that date has passed and the order is not yet *Devuelto*.

Recipients are the active users of **Administrador de rentas** plus the order's creator. Changing the return date re-arms both notifications.

## Rental Lifecycle

```
pending (Por entregar) ──Entregar──> active (Activo) ──Devolver──> returned (Devuelto) ──Cerrar renta──> closed (Cerrado)
```

Rules enforced by the module:

- A quotation is **sale XOR rental**. Once confirmed, `is_rental` cannot be changed: cancel and return the order to quotation first.
- Rental quotations only accept products marked as rentable; confirmation requires event, delivery and collection dates plus the delivery address.
- The delivery address (`domicilio_entrega`) is typed on each quotation because the same customer may receive rentals at different addresses; it is independent from the contact's address and from invoicing.
- Rental PDFs (quotation and confirmed order) print only the customer's name and RFC, never the contact's address; the operational address is the delivery address.
- Subleasing is internal. When own stock is not enough, a **subrental order** (**Rentas → Órdenes de subarrendamiento**, or the **Crear orden de subarrendamiento** button on the stock-shortage warning) records the supplier, the receipt and return dates and a cost per day for each product. **Recibir** brings the goods into the order's warehouse as a real stock move, and **Devolver al proveedor** takes them back out once the rental has returned them. If a transfer cannot be validated automatically (for example, it needs serial numbers or there is no stock to return), it stays pending in **Inventory** and the order updates when it is validated there. Subarrendamiento data never appears on PDFs, in the order chatter or in the customer portal.
- Collection cannot be earlier than delivery.
- The price is the product's **per-day tariff** (`rental_price`) multiplied by the rental days (`rental_dias`), converted to the order currency when they differ. `rental_dias` is the calendar-day difference between Entrega and Recolección, minimum 1; it is editable on the order form, is recomputed whenever the dates change, and never appears on PDFs. Line prices remain editable and are recalculated whenever the days or the dates change.
- Deliver and return create **real stock moves** (outgoing and incoming).
- Confirming a rental creates three **Calendar** events —delivery, event day and collection— with the rental groups' users as attendees and the **Renta** tag. The quotation rules the calendar: every save corrects differences, refreshes attendees and recreates an event deleted by hand. Events are created with Odoo's invitation emails suppressed: the module's notices are the only ones.
- Cancelling a confirmed rental asks for the reason, removes its three calendar events and notifies the team with a single email and Telegram notice.
- Rental lines show an estimated *Disponible* and a *Faltante* against own stock, as an internal hint to sublease what is missing. The estimate is recomputed on every read and is never printed.
- `rental_is_late` is a non-stored computed field with a hand-written search method, so it works in filters and report domains.
- Only the exact lifecycle transitions above are accepted; the form buttons are hidden when the action is not applicable.

## Module Structure

| Path | What it contains |
|---|---|
| `__manifest__.py` | Manifest: metadata, dependencies and ordered data files (also holds the long description) |
| `models/product.py` | `rental_ok`, `rental_price`, `rental_income_account_id` |
| `models/sale_order.py` | `is_rental`, event dates, `rental_dias`, `rental_status` lifecycle, constraints, stock availability estimate for rental lines, calendar events, email and Telegram notices, cron notifications, `write()` overrides |
| `models/sale_order_line.py` | `rental_disponible` / `rental_faltante`, rental tariff in `_get_display_price`, rental account in `_prepare_invoice_line` |
| `models/subrental.py` | `sale.rental.subrental` order and lines: supplier, dates, cost per day × days × quantity, receipt and return stock moves, vendor bill creation |
| `models/account_move.py` | `account.move.line.subrental_line_id` links vendor bill lines to the subrental order |
| `models/res_company.py` | Per-company Telegram bot token and group id, with the message sender (never blocks the operation) |
| `models/res_config_settings.py` | *Avisos de renta por Telegram* section in the sales settings, with Detect group and test-message buttons |
| `models/sale_rental_cancel.py` | Wizard that asks for the cancellation reason on confirmed rentals |
| `models/stock_picking.py` | `_action_done` syncs the rental status and the subrental order state when a picking is validated natively |
| `models/stock_picking.py` | `_action_done` → `_sync_rental_status` keeps status aligned when a picking is validated natively |
| `views/sale_order_views.xml` | Rental fields, stock shortage warning, lifecycle buttons, **Crear eventos en el calendario** and **Cancelar renta** on the sale order form |
| `views/sale_rental_cancel_views.xml` | Cancellation reason wizard |
| `views/res_config_settings_views.xml` | **Avisos de renta por Telegram** section in the sales settings |
| `views/product_views.xml` | **Renta** tab on the product form |
| `views/rental_active_views.xml` | "Artículos en renta" list and search |
| `views/rental_report_views.xml` | Active/late rental lists, income pivot and graph, report actions |
| `views/menus.xml` | **Rentas** menu and its actions |
| `views/subrental_views.xml` | Subrental order list, form and search |
| `security/rental_security.xml` | Rental user and manager groups (Odoo 19 privilege-based) |
| `security/ir.model.access.csv` | Access rights of the subrental models and the cancellation wizard |
| `report/rental_report.xml` | Sale order PDF extension and the **Confirmación de renta** report |
| `data/ir_cron.xml` | Daily notification cron (`noupdate="1"`) |
| `data/subrental_sequence.xml` | Subrental order numbering (`noupdate="1"`) |
| `data/calendar_event_type.xml` | **Renta** tag for calendar events (`noupdate="1"`) |
| `data/rental_mail_templates.xml` | Confirmed, rescheduled and cancelled rental templates, delivery and collection reminders, late alert, and subrental notices (`noupdate="1"`) |
| `i18n/es.po` | Translation header only — source strings are already Spanish |

## Reports and Automations

- **Confirmación de renta** — PDF built on `sale.report_saleorder_document`, adding event, delivery and collection dates, the delivery address and replacing the document title for confirmed rentals. Only this report closes with a blank signature line, placed at the bottom of the last page so the customer can sign the printed copy by hand; quotations and the standard sale-order PDF do not include it. Print it from the order header.
- **Customer block on rental PDFs** — the standard quotation, the confirmed order and the rental confirmation show the customer name and RFC only; the contact's billing and shipping addresses are suppressed because the relevant address is the one typed on the rental.
- **Rentas activas** — confirmed rentals in *Activo*, with partner, dates, status and amount.
- **Retrasos** — confirmed rentals past their collection datetime that are still *Por entregar* or *Activo*; late rows are highlighted in red in the rental list.
- **Ingresos (renta vs venta)** — pivot and bar graph comparing rental and sales revenue on confirmed orders.
- **Artículos en renta** — line-level view of everything currently rented, groupable by product or order.
- **Rental calendar** — three events per confirmed rental (delivery, event day and collection) in the **Calendar** app, with the rental team invited, the delivery address as location, the product list in the description and the **Renta** tag for filtering.
- **Internal notices** — one Telegram message and one email per rental and per action on confirmation, rescheduling or cancellation, plus the daily cron reminders and alerts. Nothing about subleasing in the notices, and no customer emails.

## Scope and Limitations

Out of scope for this version:

- Partial returns (returns validate the full delivered quantity).
- Damage or late-return charges.
- Recurring billing, hourly rates or partial-day proration; pricing is the per-day tariff multiplied by whole rental days.
- Deposits (`CFDI de anticipo`) and other localization-specific invoicing flows.
- Automated closing: a returned rental stays *Devuelto* until someone clicks **Cerrar renta**.
- Internal notes on the calendar or the quotation: the order's **Términos y condiciones** field prints on the PDF, so it is not a place for internal notes.
- Synchronization with Google Calendar or other external calendars.
- Notices on delivering, returning or closing a rental, and no customer emails.

Operational notes about the notices:

- Without a Telegram token or group configured, the module works the same and skips those notices; delivery errors are logged. A notice never blocks confirming, rescheduling or cancelling.
- Users added later to the rental groups show up as attendees of a rental's events the next time that rental is saved.

The module ships **no customer data, domains or credentials**: each deployment lives in its own repository.

## Contributing

This is a small, single-maintainer addon with no enforced branch model or commit convention. If you send a change:

- Keep the technical name `sale_rental_fixed`; it is embedded in XML IDs, `env.ref` calls, report names and the manifest.
- Bump `version` in `__manifest__.py` (keep the `19.0.x.y.z` format) when behavior changes, and add new XML files to the `data` list in load order.
- Preserve the business field names (`fecha_evento`, `entrega_dt`, `recoleccion_dt`, `domicilio_entrega`) and technical switches (`is_rental`, `rental_status`); views, reports and translations depend on them.
- Keep dependencies to standard Odoo modules; do not add OCA or custom addons.
- Write user-facing Python errors with `_()`; XML labels and help texts stay in Spanish.
- Verify manually following the acceptance check above — there are no automated tests.
- Never add client names, domains, emails, credentials or deployment data.
- Keep [`README.es.md`](README.es.md) in sync with this file when behavior changes.

## License

This module is free and open-source software, released for anyone to use, study, modify and redistribute under the **GNU Lesser General Public License v3.0 (LGPL-3)**. The full text is in [`LICENSE`](LICENSE) and is declared as `LGPL-3` in [`__manifest__.py`](__manifest__.py).
