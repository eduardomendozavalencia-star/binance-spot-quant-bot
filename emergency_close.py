import os
from dotenv import load_dotenv
from binance.client import Client

# Cargamos las credenciales de tu archivo .env
load_dotenv()

api_key = os.getenv("BINANCE_API_KEY")
secret_key = os.getenv("BINANCE_SECRET_KEY")
is_testnet = os.getenv("BINANCE_IS_TESTNET") == "True"

# Inicializamos el cliente de Binance
client = Client(api_key, secret_key, testnet=is_testnet)

try:
    # 1. Consultamos cuánto BTC libre tienes en la billetera de pruebas
    balance = client.get_asset_balance(asset='BTC')
    cantidad_btc = float(balance['free']) if balance else 0.0
    
    print(f"💰 Saldo actual en Testnet: {cantidad_btc} BTC")
    
    # Ponemos un mínimo pequeño para evitar ejecutar órdenes vacías
    if cantidad_btc > 0.0001:
        # Ajustamos a 4 decimales exactos que es lo que acepta Binance para BTC
        cantidad_a_vender = round(cantidad_btc, 4)
        print(f"🛒 Vendiendo {cantidad_a_vender} BTC a precio de mercado...")
        
        # 2. Enviamos la orden de venta directa
        order = client.create_order(
            symbol='BTCUSDT',
            side=Client.SIDE_SELL,
            type=Client.ORDER_TYPE_MARKET,
            quantity=cantidad_a_vender
        )
        print("🎉 ¡Operación cerrada con éxito! Tu saldo volvió a USDT.")
    else:
        print("❌ No tienes suficiente BTC en la cuenta para realizar una venta.")

except Exception as e:
    print(f"❌ Ocurrió un error al intentar cerrar la operación: {e}")