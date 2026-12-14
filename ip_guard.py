# ip_guard.py
import requests
import os
import logging
from dotenv import load_dotenv
from notifier import install_telegram_log_filter, send_telegram_request

load_dotenv()

IP_FILE = "last_known_ip.txt"
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
install_telegram_log_filter()

def obtener_ip_publica():
    """Consulta la IP pública actual utilizando servicios confiables y rápidos."""
    servicios = [
        ("https://api.ipify.org?format=json", lambda r: r.json().get("ip")),
        ("https://ifconfig.me/ip", lambda r: r.text.strip()),
        ("https://icanhazip.com", lambda r: r.text.strip())
    ]
    
    for url, parser in servicios:
        try:
            res = requests.get(url, timeout=5)
            if res.status_code == 200:
                ip = parser(res)
                if ip and len(ip.split('.')) == 4:
                    return ip
        except Exception:
            continue
            
    logging.warning("⚠️ No se pudo determinar la IP pública actual a través de los servicios.")
    return None

def notificar_telegram(mensaje):
    """Envía notificación directa usando credenciales de .env con reintentos y enmascaramiento."""
    send_telegram_request(
        endpoint="sendMessage",
        payload={"text": mensaje, "parse_mode": "HTML"},
        timeout=20,
        max_retries=3,
        retry_delay=5,
    )

def verificar_cambio_ip(notificar=True):
    """
    Compara la IP pública actual con la última registrada.
    Si cambió, actualiza el archivo local y envía alerta a Telegram.
    Retorna (ha_cambiado: bool, ip_actual: str)
    """
    ip_actual = obtener_ip_publica()
    if not ip_actual:
        return False, None
        
    ip_previa = None
    if os.path.exists(IP_FILE):
        try:
            with open(IP_FILE, "r") as f:
                ip_previa = f.read().strip()
        except Exception as e:
            logging.error(f"Error al leer {IP_FILE}: {e}")

    # Si es la primera vez que se ejecuta
    if not ip_previa:
        with open(IP_FILE, "w") as f:
            f.write(ip_actual)
        logging.info(f"🌐 IP Pública inicial registrada: {ip_actual}")
        return False, ip_actual

    # Si la IP ha cambiado
    if ip_actual != ip_previa:
        with open(IP_FILE, "w") as f:
            f.write(ip_actual)
            
        logging.warning(f"🚨 CAMBIO DE IP DETECTADO: {ip_previa} -> {ip_actual}")
        
        if notificar:
            msg = (
                "🌐 <b>ALERTA PROACTIVA: Cambio de IP Pública</b> 🌐\n\n"
                f"🔴 <b>IP Anterior:</b> <code>{ip_previa}</code>\n"
                f"🟢 <b>Nueva IP Actual:</b> <code>{ip_actual}</code>\n\n"
                "👉 <i>Copia la nueva IP y actualízala en la API de Binance para prevenir el error -2015.</i>\n"
                "🔗 <a href='https://www.binance.com/es/my/settings/api-management'>Gestión de API Binance</a>"
            )
            notificar_telegram(msg)
            
        return True, ip_actual

    return False, ip_actual

if __name__ == "__main__":
    print("Probando módulo IP Guard...")
    cambio, ip = verificar_cambio_ip(notificar=True)
    print(f"Resultado -> Cambio detectado: {cambio} | IP Actual: {ip}")
