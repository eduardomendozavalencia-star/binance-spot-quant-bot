import os
from dotenv import load_dotenv

# 1. Cargar el archivo .env
load_dotenv()

api_key = os.getenv("BINANCE_API_KEY")
secret_key = os.getenv("BINANCE_SECRET_KEY")

print("=========================================")
print("🤖 DIAGNÓSTICO DE CREDENCIALES BINANCE 🤖")
print("=========================================")

if not api_key or not secret_key:
    print("❌ ERROR: No se pudieron cargar las llaves. Verifica que el archivo .env tenga los nombres correctos.")
else:
    # Mostramos solo los primeros 5 caracteres por seguridad
    print(f"✅ API Key cargada con éxito: {api_key[:5]}...")
    print(f"✅ Secret Key cargada con éxito: {secret_key[:5]}...")
    print("\n¡Todo listo para conectar los motores del bot!")

print("=========================================")