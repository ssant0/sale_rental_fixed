import logging

import requests

from odoo import _, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


class ResCompany(models.Model):
    _inherit = "res.company"

    rental_telegram_bot_token = fields.Char(
        string="Token del bot de Telegram",
        help="Token que entrega BotFather al crear el bot. Se guarda solo en "
        "esta base de datos: nunca va en el código ni en el repositorio.",
    )
    rental_telegram_chat_id = fields.Char(
        string="Id del grupo de Telegram",
        help="Identificador numérico del grupo del equipo (un número "
        "negativo). Usa el botón Detectar grupo después de agregar el bot "
        "al grupo y enviar un mensaje ahí.",
    )

    def _rental_telegram_api(self, method, payload):
        """Llama a la API del bot y regresa su respuesta como diccionario.

        Lanza ``UserError`` si falta el token o si Telegram rechaza la
        llamada: lo usan los botones de configuración, donde el usuario debe
        ver el problema de inmediato. El envío de avisos no llama aquí
        directamente: pasa por ``_rental_telegram_send``, que nunca bloquea.
        """
        self.ensure_one()
        token = (self.rental_telegram_bot_token or "").strip()
        if not token:
            raise UserError(
                _("Captura el token del bot de Telegram en la configuración.")
            )
        try:
            response = requests.post(
                "%s/bot%s/%s" % (TELEGRAM_API, token, method),
                json=payload,
                timeout=10,
            )
            response.raise_for_status()
            result = response.json()
        except Exception as exc:
            raise UserError(
                _(
                    "No se pudo contactar a Telegram. Revisa el token y la "
                    "conexión a internet del servidor. Detalle: %s",
                    exc,
                )
            )
        if not result.get("ok"):
            raise UserError(
                _(
                    "Telegram rechazó la llamada %(método)s: %(detalle)s",
                    método=method,
                    detalle=result.get("description", "sin detalle"),
                )
            )
        return result

    def _rental_telegram_send(self, message):
        """Envía ``message`` (HTML) al grupo de Telegram de la empresa.

        Nunca bloquea la operación: si falta configuración o Telegram
        rechaza el mensaje, lo anota en el registro y regresa ``False``.
        Los avisos de renta no deben detener una confirmación ni un cron.
        """
        self.ensure_one()
        chat_id = (self.rental_telegram_chat_id or "").strip()
        if not self.rental_telegram_bot_token or not chat_id:
            _logger.debug(
                "Renta: Telegram sin configurar para %s; se omite el aviso.",
                self.display_name,
            )
            return False
        try:
            self._rental_telegram_api(
                "sendMessage",
                {
                    "chat_id": chat_id,
                    # Telegram acepta mensajes de 4096 caracteres; se recorta
                    # para no rechazar avisos con muchos artículos.
                    "text": message[:4096],
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
            )
            return True
        except Exception as exc:
            _logger.warning(
                "No se pudo enviar el aviso de Telegram de %s: %s",
                self.display_name,
                exc,
            )
            return False
