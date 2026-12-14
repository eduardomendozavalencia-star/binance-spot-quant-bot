# data_loader.py
import os
import time
import requests
import pandas as pd
import logging

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

class DataLoader:
    """
    Clase para descargar y procesar datos financieros.
    Para pares cripto (BTC, SOL, etc.), utiliza directamente el endpoint nativo de klines
    de Binance API (/api/v3/klines) para máxima velocidad y cero latencia.
    Mantiene yfinance como respaldo de contingencia y para activos tradicionales/Forex.
    """
    def __init__(self, client=None):
        self.client = client
        self.binance_klines_url = "https://api.binance.com/api/v3/klines"

    def _convertir_a_simbolo_binance(self, ticker: str) -> str:
        """Convierte formatos como 'BTC-USD' o 'SOL-USD' al formato Binance 'BTCUSDT'."""
        simbolo = ticker.upper().replace("-USD", "USDT").replace("/", "").replace("-", "")
        if simbolo.endswith("USD") and not simbolo.endswith("USDT"):
            simbolo = simbolo[:-3] + "USDT"
        return simbolo

    def _es_activo_cripto(self, ticker: str) -> bool:
        """Determina si el ticker corresponde a un par de criptomonedas Binance."""
        ticker_up = ticker.upper()
        if "=X" in ticker_up or "^" in ticker_up:
            return False
        return any(c in ticker_up for c in ["BTC", "SOL", "ETH", "USDT", "BNB"]) or "-USD" in ticker_up

    def _obtener_klines_binance(self, symbol: str, interval: str = "15m", limit: int = 1000) -> pd.DataFrame:
        """
        Descarga klines en tiempo real directamente desde Binance.
        Formato de salida idéntico a yfinance: ['Open', 'High', 'Low', 'Close', 'Volume']
        con índice DatetimeIndex ordenado cronológicamente.
        """
        try:
            # 1. Si tenemos cliente autenticado de binance, podemos usarlo
            raw_klines = None
            if self.client:
                try:
                    raw_klines = self.client.get_klines(symbol=symbol, interval=interval, limit=limit)
                except Exception:
                    raw_klines = None

            # 2. Si no hay cliente o falló, usamos el endpoint público directo (sin firma ni overhead)
            if not raw_klines:
                params = {
                    'symbol': symbol,
                    'interval': interval,
                    'limit': limit
                }
                res = requests.get(self.binance_klines_url, params=params, timeout=10)
                res.raise_for_status()
                raw_klines = res.json()

            if not raw_klines or not isinstance(raw_klines, list):
                logging.warning(f"Respuesta vacía de Binance para {symbol}.")
                return pd.DataFrame()

            # Estructura Binance: [0:OpenTime, 1:Open, 2:High, 3:Low, 4:Close, 5:Volume, ...]
            df = pd.DataFrame(raw_klines)[[0, 1, 2, 3, 4, 5]]
            df.columns = ['Time', 'Open', 'High', 'Low', 'Close', 'Volume']

            # Normalizar índice de tiempo
            df['Time'] = pd.to_datetime(df['Time'], unit='ms')
            df.set_index('Time', inplace=True)

            # Convertir precios y volumen a tipo numérico float
            df = df.astype(float)

            # Limpieza básica
            df.dropna(subset=['Open', 'High', 'Low', 'Close', 'Volume'], inplace=True)
            df.sort_index(inplace=True)

            logging.info(f"⚡ [Binance API] {len(df)} velas nativas obtenidas para {symbol} ({interval}).")
            return df

        except Exception as e:
            logging.error(f"Error al consultar klines de Binance para {symbol}: {e}")
            return pd.DataFrame()

    def get_data(self, ticker: str, interval: str = "15m", period: str = "30d") -> pd.DataFrame:
        """
        Descarga datos limpios listos para análisis técnico.
        
        Args:
            ticker: Símbolo (ej. 'BTC-USD', 'SOL-USD', 'EURUSD=X').
            interval: Intervalo de velas (ej. '15m', '1h').
            period: Período histórico (usado en el fallback yfinance, por defecto 30d).
            
        Returns:
            pd.DataFrame: DataFrame con columnas ['Open', 'High', 'Low', 'Close', 'Volume'].
        """
        # Asegurar que no se supere el límite de Yahoo Finance (60d) para velas intradía
        periodo_fallback = "30d" if period == "60d" and ("m" in interval or "h" in interval) else period

        # Ruta 1: Binance API nativa para Cripto con 3 reintentos rápidos
        if self._es_activo_cripto(ticker):
            simbolo_binance = self._convertir_a_simbolo_binance(ticker)
            max_reintentos = 3
            for intento in range(1, max_reintentos + 1):
                df_binance = self._obtener_klines_binance(simbolo_binance, interval=interval, limit=1000)
                if not df_binance.empty:
                    df_binance.index.name = ticker
                    return df_binance
                if intento < max_reintentos:
                    logging.warning(f"⚠️ Micro-corte/timeout en Binance para {ticker} (intento {intento}/{max_reintentos}). Reintentando en 2s...")
                    time.sleep(2)
            logging.warning(f"⚠️ Fallaron los {max_reintentos} intentos en Binance para {ticker}. Activando fallback yfinance con period='{periodo_fallback}'...")

        # Ruta 2: Fallback yfinance para Forex / TradFi o contingencias
        return self._get_data_yfinance(ticker, interval=interval, period=periodo_fallback)

    def _get_data_yfinance(self, ticker: str, interval: str = "1h", period: str = "30d") -> pd.DataFrame:
        """Descarga de respaldo usando yfinance."""
        try:
            import yfinance as yf
            # Salvaguarda adicional: velas intradía de yfinance no toleran period="60d"
            if period == "60d" and ("m" in interval or "h" in interval):
                period = "30d"

            logging.info(f"🌐 [yfinance Fallback] Descargando {ticker} (Interval: {interval}, Period: {period})...")
            df = yf.download(ticker, interval=interval, period=period, progress=False)

            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)

            if df.empty:
                logging.warning(f"No se obtuvieron datos para {ticker} en yfinance.")
                return pd.DataFrame()

            df = self._clean_data(df)
            df.index.name = ticker
            logging.info(f"Successfully downloaded {len(df)} rows for {ticker} vía yfinance.")
            return df

        except Exception as e:
            logging.error(f"Error downloading data vía yfinance for {ticker}: {e}")
            return pd.DataFrame()

    def _clean_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """Limpia NaNs y asegura índice temporal ordenado."""
        df.dropna(subset=['Open', 'High', 'Low', 'Close'], inplace=True)
        df.index = pd.to_datetime(df.index)
        df.sort_index(inplace=True)
        return df

if __name__ == "__main__":
    loader = DataLoader()
    print("--- Probando descarga cripto con Binance API ---")
    df_btc = loader.get_data("BTC-USD", interval="15m")
    if not df_btc.empty:
        print(f"Columnas obtenidas: {list(df_btc.columns)}")
        print(f"Última vela:\n{df_btc.tail(1)}")
    else:
        print("Error en descarga BTC.")
