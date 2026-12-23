# AGENTS.md — sale_rental_fixed

Standalone Odoo **19.0 Community** addon `sale_rental_fixed`, listed in Apps as
**Renta de Productos por Evento**: fixed-price product rentals per event, kept
separate from regular sales quotations. LGPL-3. UI, field labels, help texts
and comments are in Spanish (es_MX).

This repository **is** the addon: `__manifest__.py` sits at the repo root. It
has no dev stack, Makefile, CI, tests, linter or formatter.

## Run and verify

Put the repo folder in an Odoo 19 `addons_path` and install or update it with
the Odoo CLI:

```bash
odoo -d <db> -i sale_rental_fixed --stop-after-init
odoo -d <db> -u sale_rental_fixed --stop-after-init
```

Local test stack used in Dec 2026 (throwaway, isolated from any real stack):

```bash
docker network create rental-test-net
docker run -d --name rental-test-db --network rental-test-net \
  -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo -e POSTGRES_DB=postgres postgres:16-alpine
# install into a new DB with demo data (mount this repo read-write)
docker run --rm --network rental-test-net \
  -v "$PWD:/mnt/extra-addons/sale_rental_fixed" -v rental-test_odoo-data:/var/lib/odoo \
  -e HOST=rental-test-db -e USER=odoo -e PASSWORD=odoo odoo:19.0 \
  -d rental_test -i sale_rental_fixed --with-demo --load-language=es_MX --stop-after-init --no-http
# server on http://127.0.0.1:8069 (db rental_test, admin/admin)
docker run -d --name rental-test-odoo --network rental-test-net -p 127.0.0.1:8069:8069 \
  -v "$PWD:/mnt/extra-addons/sale_rental_fixed" -v rental-test_odoo-data:/var/lib/odoo \
  -e HOST=rental-test-db -e USER=odoo -e PASSWORD=odoo odoo:19.0 \
  -d rental_test --db-filter=^rental_test
```

`odoo shell` in that image needs `--entrypoint odoo` plus
`--db_host=rental-test-db --db_user=odoo --db_password=odoo`, `docker run -i`,
and the script on stdin. Do not use the `odoo-base_*` containers or volumes
for tests: they hold real data. The Community image has no `l10n_mx_edi`.

The technical module name is the folder name, `sale_rental_fixed`; the Apps
listing shows **Renta de Productos por Evento** from the manifest `name`. A
module update is required after Python, XML or data changes; restarting Odoo
alone does not reload them.

There are no automated tests. Verify manually:

1. Product → **Renta** tab: enable **Se puede rentar** and set the tariff.
2. Create a rental quotation with the three dates and the delivery address,
   add a rentable product, confirm it.
3. **Entregar** → Activo; **Devolver** → Devuelto; **Cerrar renta**.
4. Review the Rentas reports (activas, retrasos, ingresos).

## Naming and publishing

The technical name `sale_rental_fixed` is the folder name and is embedded in
XML IDs and `env.ref` calls. If it ever changes, update all of these together:

- `views/sale_order_views.xml` — `%(<module>.action_report_rental_order)d`
- `report/rental_report.xml` — `report_name` and `report_file`
- `models/sale_order.py` — `env.ref("<module>.mail_template_rental_*")` and
  `env.ref("<module>.group_rental_manager")`
- `i18n/es.po` — module header
- `__manifest__.py` — `version` (keep `19.0.x.y.z`)
- the folder and GitHub repository name

Keep the repo root as the addon root: Odoo scans one level under an addons
path, so do not nest the module in a subfolder.

`.agents/` and `skills-lock.json` are local agent-tooling artifacts, not module
code; both are ignored by `.gitignore` and must not be packaged with the addon.
`__pycache__/`, `.codegraph/`, local Odoo configs, logs and database dumps are
ignored too; `.gitignore` is the source of truth for what stays out of the
repository.

## Module layout

| Path | What matters |
|---|---|
| `models/sale_order.py` | `is_rental`, event dates, `rental_dias` (per-day pricing), `rental_status` lifecycle, internal stock-shortage estimate, calendar-event sync, email/Telegram notices, cron notifications, `write()` overrides |
| `models/subrental.py` | `sale.rental.subrental` order and lines: supplier, dates, cost per day × days × quantity, receipt and return stock moves, vendor bill creation (internal subleasing) |
| `models/account_move.py` | `account.move.line.subrental_line_id` links vendor bill lines to the subrental order (the bill is created directly, without `purchase`) |
| `models/sale_order_line.py` | `rental_disponible` / `rental_faltante` (internal stock estimate), `_get_display_price` (rental tariff) and `_prepare_invoice_line` (rental income account) |
| `models/product.py` | `rental_ok`, `rental_price`, `subrental_cost`, `subrental_expense_account_id`, `rental_income_account_id` |
| `models/res_company.py` | Per-company Telegram bot token and group id; `_rental_telegram_send()` never blocks the operation |
| `models/res_config_settings.py` | "Avisos de renta por Telegram" settings section: related company fields, Detect group (getUpdates) and test-message buttons |
| `models/sale_rental_cancel.py` | `sale.rental.cancel` transient wizard that captures the cancellation reason |
| `models/stock_picking.py` | `_action_done` keeps the rental status and the subrental order state consistent when a picking is validated from the native UI |
| `views/` | order form/header buttons, product "Renta" tab, subrental order views, active-rental list, reports, menus, Telegram settings section, cancel-reason wizard |
| `security/rental_security.xml` | rental user/manager groups |
| `security/ir.model.access.csv` | access rights of the subrental models (the other models inherit access from `sale`) |
| `report/rental_report.xml` | sale-order PDF inheritance + "Confirmación de renta" report |
| `data/` | daily cron, mail templates (confirmed, rescheduled, cancelled, reminders, late) and the calendar "Renta" event tag, all `noupdate="1"`; subrental sequence |
| `i18n/es.po` | header only: source strings are already Spanish |
| `README.md` | public documentation: install, usage, lifecycle, scope |
| `LICENSE` | GNU LGPL-3 full text |
| `.gitignore` | excludes Python/Odoo artifacts, secrets and local agent tooling |
| `docs/plan-subarrendamiento.md` | internal development plan of the subarrendamiento feature, by phase |
| `docs/plan-notificaciones-calendario.md` | internal development plan of the Telegram/email notices and the rental calendar, by phase |

## Rental rules to preserve

- A quotation is **sale XOR rental**. Changing `is_rental` is blocked once the
  order is confirmed; the user must cancel and return to quotation.
- Rental orders only accept products with `rental_ok`; confirmation requires
  `fecha_evento`, `entrega_dt`, `recoleccion_dt` and `domicilio_entrega`, and
  return must not precede delivery.
- `domicilio_entrega` is typed on each quotation instead of using the contact
  address: the same customer may receive rentals at different addresses, and
  the field must stay out of the invoicing address.
- Rental PDFs (standard quotation/order and "Confirmación de renta") print only
  the customer name and RFC: the contact's billing and shipping addresses are
  suppressed in `report/rental_report.xml`. Do not re-add them; the operational
  address is `domicilio_entrega`.
- Price is the product's **per-day tariff** (`rental_price`) multiplied by
  `rental_dias`. `rental_dias` is a stored, editable computed field on
  `sale.order`: the calendar-day difference between `entrega_dt` and
  `recoleccion_dt`, minimum 1, recomputed whenever either date changes.
  `write()` forces a full line-price recomputation whenever `is_rental`,
  `rental_dias`, `entrega_dt` or `recoleccion_dt` change — do not remove that
  trigger. Line prices stay manually editable afterwards. `rental_dias` is
  form-only: it never appears on printed PDFs.
- Lifecycle is `pending → active → returned → closed`, enforced by
  `_check_rental_action`. The form buttons use matching `invisible` conditions;
  keep model and view conditions in sync.
- Deliveries/returns create real stock moves. Partial returns, damage charges,
  recurring invoicing and CFDI de anticipo are out of scope for v1.
- Subarrendamiento (subleasing) is internal only: the customer must never see
  it. Subrental stock moves carry `subrental_id` on the picking and never
  `sale_id` / `sale_line_id`, nothing about it goes into the PDFs or the
  `sale.order` chatter, and the stock-shortage estimate
  (`_rental_disponible_por_producto`) adds draft subrental orders linked to
  the rental. The sublease cost is paid through a vendor bill created from the
  order (`action_crear_factura`), never through a `purchase.order`: the goods
  go back to the supplier with no credit note, which does not fit purchase
  accounting.
- Only the report **Confirmación de renta** carries the blank black signature
  line; quotations and the standard sale-order PDF never show it. A spacer in
  normal flow (not absolute positioning or flexbox, which wkhtmltopdf does not
  support reliably) pushes the line to the bottom of the last page. Its height
  comes from `sale.order._rental_signature_layout()`, which estimates the
  content and reads the report paperformat; if the signature does not fit at
  the bottom of the current page, a forced page break puts it at the bottom of
  a new page. It is print layout only:
  no field is added and nothing is stored, so the signature is captured by hand
  on the printed copy.
- Rental invoice lines use `rental_income_account_id` when set; otherwise the
  native product/category income account.
- Notifications are sent once, one notice per rental and per action (confirm,
  reschedule, cancel): one Telegram message and one email, never one per
  calendar event. `write()` resets `rental_late_notified`,
  `rental_reminder_sent` and `rental_entrega_reminder_sent` whenever their
  date changes; do not remove that without providing another re-arm
  mechanism. Notices never block: if Telegram or the email fails, the
  operation goes through and the failure is logged.
- Calendar events are created and updated with the `no_mail_to_attendees`
  context so Odoo does not send its own invitation/date-change emails (three
  events per confirmation would mean three emails per attendee). Do not
  remove it. The quotation rules the calendar: `_rental_sync_events()` runs
  on every save of a confirmed rental, corrects differences and recreates
  hand-deleted events.
- Telegram configuration lives on `res.company` (token + group id, captured
  in the sales settings). The token must never be committed to the repository.
- Cancelling a confirmed rental goes through "Cancelar renta" (wizard
  `sale.rental.cancel`, reason required, stored in `rental_cancel_reason`)
  or a direct `action_cancel()` from lists; both paths delete the three
  calendar events and notify once. Cancelling an unconfirmed quotation sends
  nothing.
- Subrental orders follow the same pattern with `devolucion_recordatorio_enviado`
  and `devolucion_retraso_notificado`, reset when `fecha_devolucion` changes.
  Their cron method `_cron_subrental_notifications()` is called from
  `sale.order._cron_rental_notifications()` because the cron record is
  `noupdate="1"` and still points to the sale order model.
- `action_rental_deliver` blocks on moves that cannot be reserved
  (`_rental_faltantes_de_entrega`) before forcing quantities. Do not force the
  quantity of a move that is not assigned: it drives the stock negative.

## Odoo 19 gotchas in this module

- `rental_is_late` is a **non-stored computed field** with a hand-written
  `_search_rental_is_late`. Any domain using it depends on that method — update
  both when changing late logic.
- Security groups use `res.groups.privilege` + `privilege_id`, **not**
  `category_id` (Odoo 19 changed this).
- Views use Odoo 19 tags: `<list>`, `<pivot>`, `<graph>` (not `<tree>`).
- `sale.report_saleorder_document` builds the customer block in
  `t-set="address"` (contact widget) and the billing/shipping addresses in
  `t-set="information_block"`. `report/rental_report.xml` overrides those nodes
  by XPath, so re-check the selectors when upgrading Odoo.
- `data/ir_cron.xml` and `data/rental_mail_templates.xml` use
  `noupdate="1"`: a module update will not overwrite records already in the
  database. New records can be added to the same files; changes to existing
  records need a manual edit via UI/shell or a migration (the reworded late
  template needs this on databases installed before the fix). Editing the XML
  only affects fresh installs.
- The cron calls `model._cron_rental_notifications()`; the method is on
  `sale.order`. To test it, run `env['sale.order']._cron_rental_notifications()`
  from an Odoo shell.
- New XML files must be added to the `data` list in `__manifest__.py`; the list
  order is the load order.

## Known pending items

Documented minor findings from the Nov 2026 documentation-vs-code audit.
None block current use; fix them when the related area is touched.

- **"Own rental quotations" scoping is inherited, not implemented.**
  `README.md` / `README.es.md` and the comment in
  `security/rental_security.xml` say **Usuario de rentas** sees only its own
  rental quotations, but the module defines no `ir.rule`; that scoping comes
  indirectly from the standard sales rules of the implied
  `sales_team.group_sale_salesman`. Either add a rental-specific record rule
  or reword the docs to credit the implied sales group.
- **Late-alert email wording.** Fixed for fresh installs in Dec 2026: the body
  of `mail_template_rental_late` now covers rentals never delivered and not
  returned. Databases installed before the fix keep the old text (the template
  is `noupdate="1"`): correct it by hand in the UI.
- **`rental_cancel_reason` is set by the cancel wizard.** The wizard
  `sale.rental.cancel` ("Cancelar renta") requires the reason and writes it
  before cancelling; cancellations from other paths (e.g. the list view)
  leave it empty, and the cancel notice then goes out without it.
- **Subarrendamiento: tested by script, not yet by hand in the UI (Dec
  2026).** A 34-step scripted run on `odoo:19.0` Community (Docker, demo data)
  passed the whole flow through Rentas: shortage warning, overlapping rentals,
  Entregar blocked, order prefill, receipt, vendor bill, native payment,
  deliver/return, return to supplier, pending return without stock, serial
  numbers, both cron emails and the report templates. That run fixed real
  defects (missing `fields` import, `sale_stock` dependency, `product_uom_id`,
  reserved quantity read from `stock.move.quantity`, `stock.move` without
  `name`). Still open:
  - Nobody has clicked through the forms in a browser: warning placement,
    the two line columns, buttons and the subrental list/form.
  - Mexican CFDI (`l10n_mx_edi`) is not in the Community image, so the vendor
    bill was not validated under it.
  - Warehouses with multi-step receipt or delivery were not tested; subrental
    pickings use explicit locations (vendor ↔ `lot_stock_id`) on the receipt
    operation type, so the return to the supplier is numbered like a receipt.
  - Emails were checked up to the outgoing mail record, not delivery (no SMTP
    in the test stack).
- **Subarrendamiento is not published.** `develop` has not been pushed to
  `origin`.
- **Subarrendamiento limitations not built yet.** The return to the supplier
  always moves the full quantity; only subrental orders linked to the rental
  count towards its availability; there is no rental-income vs sublease-cost
  margin report although the data is there.

## Conventions

- Keep `version` in `__manifest__.py` at `19.0.x.y.z`; bump it when behavior
  changes.
- Dependencies are standard Odoo only: `sale`, `sale_stock`, `stock`,
  `account`, `mail`. Do not add OCA or other custom-addon dependencies.
  `sale_stock` is required explicitly: in Odoo 19 `sale` does not install it,
  and the addon uses its fields (`picking_ids`, `sale_line_id` on moves).
- Match existing naming: business fields in Spanish (`fecha_evento`,
  `entrega_dt`, `recoleccion_dt`, `domicilio_entrega`), technical switches in
  English (`is_rental`, `rental_status`). Do not rename them casually — views,
  reports and translation keys depend on them.
- Use `_()` for user-facing Python errors; XML strings and labels are written
  directly in Spanish.
- Never add client names, domains, emails, credentials or deployment data.
- `README.md` and `LICENSE` are public-facing: keep the README accurate when
  behavior changes, and keep the license LGPL-3. `docs/plan-subarrendamiento.md`
  is the internal development plan of the subarrendamiento feature; keep its
  phase status current.
