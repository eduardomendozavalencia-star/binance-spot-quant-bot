import logging
import os
import re
import time
import requests
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN_PATTERN = re.compile(r"bot\d+:[A-Za-z0-9_-]+")
TELEGRAM_REDACTED = "bot***REDACTED***"


def mask_telegram_token(text) -> str:
    """Enmascara cualquier token de Telegram (bot<numeros>:<token>) en textos o excepciones."""
    if text is None:
        return ""
    return TELEGRAM_TOKEN_PATTERN.sub(TELEGRAM_REDACTED, str(text))


class TelegramTokenMaskFilter(logging.Filter):
    """Filtro de logging que sanea automáticamente tokens de Telegram en mensajes y argumentos."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_telegram_token(record.msg)
        elif record.msg is not None:
            record.msg = mask_telegram_token(record.msg)

        if isinstance(record.args, dict):
            record.args = {
                k: mask_telegram_token(v) if isinstance(v, (str, BaseException)) else v
                for k, v in record.args.items()
            }
        elif isinstance(record.args, tuple):
            record.args = tuple(
                mask_telegram_token(a) if isinstance(a, (str, BaseException)) else a
                for a in record.args
            )

        if getattr(record, "exc_text", None):
            record.exc_text = mask_telegram_token(record.exc_text)

        return True


def install_telegram_log_filter(logger: logging.Logger = None) -> None:
    """Instala TelegramTokenMaskFilter en el logger principal y en todos sus handlers."""
    target_logger = logger or logging.getLogger()

    if not any(isinstance(f, TelegramTokenMaskFilter) for f in target_logger.filters):
        target_logger.addFilter(TelegramTokenMaskFilter())

    for handler in target_logger.handlers:
        if not any(isinstance(f, TelegramTokenMaskFilter) for f in handler.filters):
            handler.addFilter(TelegramTokenMaskFilter())


def _resolve_telegram_credentials(token: str = None, chat_id: str = None):
    """Obtiene token y chat_id priorizando variables de entorno (.env)."""
    resolved_token = token or os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("TELEGRAM_TOKEN")
    resolved_chat_id = chat_id or os.getenv("TELEGRAM_CHAT_ID")
    return resolved_token, resolved_chat_id


def send_telegram_request(
    endpoint: str,
    payload: dict = None,
    data: dict = None,
    file_path: str = None,
    file_field: str = "photo",
    token: str = None,
    chat_id: str = None,
    timeout: int = 20,
    max_retries: int = 3,
    retry_delay: int = 5,
):
    """
    Envía una petición a la API de Telegram con reintentos, timeout de 20s y
    enmascaramiento de tokens en cualquier excepción registrada en logs.
    """
    resolved_token, resolved_chat_id = _resolve_telegram_credentials(token, chat_id)
    if not resolved_token or not resolved_chat_id:
        logging.warning("⚠️ No se configuraron TELEGRAM_BOT_TOKEN o TELEGRAM_CHAT_ID en .env.")
        return None

    url = f"https://api.telegram.org/bot{resolved_token}/{endpoint}"

    for intento in range(1, max_retries + 1):
        try:
            if file_path:
                if not os.path.exists(file_path):
                    logging.warning(f"⚠️ Archivo no encontrado para enviar a Telegram: {file_path}")
                    return None
                form_data = dict(data or {})
                form_data.setdefault("chat_id", resolved_chat_id)
                with open(file_path, "rb") as file_obj:
                    response = requests.post(
                        url,
                        files={file_field: file_obj},
                        data=form_data,
                        timeout=timeout,
                    )
            else:
                json_payload = dict(payload or {})
                json_payload.setdefault("chat_id", resolved_chat_id)
                response = requests.post(url, json=json_payload, timeout=timeout)

            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            safe_exc = mask_telegram_token(exc)
            if intento < max_retries:
                logging.warning(
                    f"⚠️ Error temporal enviando a Telegram ({endpoint}, intento {intento}/{max_retries}): "
                    f"{safe_exc}. Reintentando en {retry_delay}s..."
                )
                time.sleep(retry_delay)
            else:
                logging.error(
                    f"❌ Falló el envío a Telegram tras {max_retries} intentos ({endpoint}): {safe_exc}"
                )
        except Exception as exc:
            logging.error(f"❌ Error inesperado al enviar a Telegram ({endpoint}): {mask_telegram_token(exc)}")
            break

    return None


def send_telegram_message(
    message: str,
    parse_mode: str = "HTML",
    token: str = None,
    chat_id: str = None,
) -> bool:
    """Envía un mensaje de texto a Telegram leyendo credenciales de .env con 3 reintentos."""
    payload = {"text": message}
    if parse_mode:
        payload["parse_mode"] = parse_mode

    response = send_telegram_request(
        endpoint="sendMessage",
        payload=payload,
        token=token,
        chat_id=chat_id,
        timeout=20,
        max_retries=3,
        retry_delay=5,
    )
    return response is not None


class TelegramNotifier:
    def __init__(self, token=None, chat_id=None):
        self.token = token
        self.chat_id = chat_id

    def send_message(self, message, parse_mode="Markdown"):
        payload = {"text": message}
        if parse_mode:
            payload["parse_mode"] = parse_mode

        response = send_telegram_request(
            endpoint="sendMessage",
            payload=payload,
            token=self.token,
            chat_id=self.chat_id,
            timeout=20,
            max_retries=3,
            retry_delay=5,
        )
        if response is not None:
            return response.json()
        return {"ok": False, "error": "Failed to send Telegram message after retries"}
