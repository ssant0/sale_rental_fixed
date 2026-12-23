import logging

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    rental_telegram_bot_token = fields.Char(
        related="company_id.rental_telegram_bot_token",
        string="Token del bot de Telegram",
        readonly=False,
        groups="sale_rental_fixed.group_rental_manager",
    )
    rental_telegram_chat_id = fields.Char(
        related="company_id.rental_telegram_chat_id",
        string="Id del grupo de Telegram",
        readonly=False,
        groups="sale_rental_fixed.group_rental_manager",
    )

    # ------------------------------------------------------------------
    # Botones de la configuración
    # ------------------------------------------------------------------

    def action_rental_telegram_detect_chat(self):
        """Detecta el grupo donde se habló con el bot y guarda su id.

        Para que el bot vea los mensajes del grupo, hay que agregarlo al
        grupo y enviar un mensaje mencionándolo (@nombrebot) o desactivar su
        modo privacidad en BotFather. Con eso ``getUpdates`` entrega el chat.
        """
        self.ensure_one()
        company = self.company_id.sudo()
        result = company._rental_telegram_api("getUpdates", {"limit": 100})
        chats = {}
        for update in reversed(result.get("result", [])):
            message = update.get("message") or update.get("channel_post") or {}
            chat = message.get("chat") or {}
            if chat.get("type") in ("group", "supergroup"):
                chats.setdefault(chat["id"], chat)
        if not chats:
            raise UserError(
                _(
                    "No se encontró ningún grupo. Agrega el bot al grupo del "
                    "equipo, envía un mensaje mencionándolo (@nombrebot) y "
                    "vuelve a intentar. Revisa también que el token sea el "
                    "correcto."
                )
            )
        chat_id, chat = next(iter(chats.items()))
        title = chat.get("title") or str(chat_id)
        company.write(
            {
                "rental_telegram_bot_token": self.rental_telegram_bot_token or False,
                "rental_telegram_chat_id": str(chat_id),
            }
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Grupo detectado"),
                "message": _(
                    "Se guardó el grupo «%(grupo)s» con el id %(id)s.",
                    grupo=title,
                    id=chat_id,
                ),
                "type": "success",
            },
        }

    def action_rental_telegram_test(self):
        """Envía un mensaje de prueba con los valores capturados."""
        self.ensure_one()
        company = self.company_id.sudo()
        if not self.rental_telegram_bot_token or not self.rental_telegram_chat_id:
            raise UserError(
                _(
                    "Captura el token del bot y el id del grupo antes de "
                    "enviar la prueba."
                )
            )
        # Se guardan primero para probar exactamente lo que quedó capturado,
        # aunque el usuario no haya pulsado Guardar todavía.
        company.write(
            {
                "rental_telegram_bot_token": self.rental_telegram_bot_token,
                "rental_telegram_chat_id": self.rental_telegram_chat_id,
            }
        )
        sent = company._rental_telegram_send(
            _("<b>Renta de Productos por Evento</b>\nPrueba de configuración: "
              "los avisos de rentas llegarán a este grupo.")
        )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Mensaje de prueba"),
                "message": _("Enviado al grupo.")
                if sent
                else _(
                    "No se pudo enviar. Revisa el registro de Odoo para ver "
                    "el detalle."
                ),
                "type": "success" if sent else "warning",
                "sticky": not sent,
            },
        }
