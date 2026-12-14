import numpy as np
import pandas as pd
import config

class TechnicalIndicators:
    """
    Clase para calcular indicadores técnicos usando Pandas/NumPy nativo
    para evitar conflictos de compatibilidad (Error 1099).
    """
    def __init__(self):
        pass

    def _calcular_perfil_ventana(self, lows, highs, closes, volumes, bins=24, va_pct=0.70):
        """Calcula (POC, VAH, VAL) de una ventana OHLCV usando distribución triangular vectorizada."""
        min_p = float(lows.min())
        max_p = float(highs.max())
        if max_p <= min_p:
            mid = float(closes[-1])
            return mid, mid, mid

        edges = np.linspace(min_p, max_p, bins + 1)
        mids = 0.5 * (edges[:-1] + edges[1:])
        step = (max_p - min_p) / bins

        tp = (highs + lows + closes) / 3.0
        lo_bin = np.clip(((lows - min_p) / step).astype(int), 0, bins - 1)[:, None]
        hi_bin = np.clip(((highs - min_p) / step).astype(int), 0, bins - 1)[:, None]
        bin_idx = np.arange(bins)[None, :]
        in_range = (bin_idx >= lo_bin) & (bin_idx <= hi_bin)

        denom = np.maximum(highs - lows, step)[:, None]
        raw_w = np.where(
            in_range,
            np.maximum(0.1, 1.0 - np.abs(mids[None, :] - tp[:, None]) / denom),
            0.0,
        )
        w_sum = raw_w.sum(axis=1, keepdims=True)
        norm_w = np.divide(raw_w, w_sum, out=np.zeros_like(raw_w), where=w_sum > 0)
        hist = (norm_w * np.maximum(volumes, 0.0)[:, None]).sum(axis=0)

        poc_idx = int(np.argmax(hist))
        poc = float(mids[poc_idx])

        total_vol = float(hist.sum())
        if total_vol <= 0:
            return poc, poc, poc

        target_vol = total_vol * va_pct
        acc_vol = float(hist[poc_idx])
        left, right = poc_idx, poc_idx

        while acc_vol < target_vol and (left > 0 or right < bins - 1):
            vol_left = float(hist[left - 1]) if left > 0 else -1.0
            vol_right = float(hist[right + 1]) if right < bins - 1 else -1.0
            if vol_right >= vol_left:
                right += 1
                acc_vol += float(hist[right])
            else:
                left -= 1
                acc_vol += float(hist[left])

        return poc, float(edges[right + 1]), float(edges[left])

    def _aplicar_volume_profile_causal(
        self, df: pd.DataFrame, lookback: int, bins: int, va_pct: float, only_tail: bool = False
    ) -> pd.DataFrame:
        """Calcula POC, VAH y VAL de forma estrictamente causal (sin look-ahead bias)."""
        n = len(df)
        poc_arr = np.full(n, np.nan, dtype=float)
        vah_arr = np.full(n, np.nan, dtype=float)
        val_arr = np.full(n, np.nan, dtype=float)

        lows = df['Low'].to_numpy(dtype=float)
        highs = df['High'].to_numpy(dtype=float)
        closes = df['Close'].to_numpy(dtype=float)
        volumes = df['Volume'].to_numpy(dtype=float)

        min_hist = min(20, lookback)
        start_idx = max(min_hist - 1, n - 2) if only_tail else (min_hist - 1)
        for idx in range(start_idx, n):
            start = max(0, idx - lookback + 1)
            poc, vah, val = self._calcular_perfil_ventana(
                lows[start:idx + 1],
                highs[start:idx + 1],
                closes[start:idx + 1],
                volumes[start:idx + 1],
                bins=bins,
                va_pct=va_pct,
            )
            poc_arr[idx] = poc
            vah_arr[idx] = vah
            val_arr[idx] = val

        df['POC'] = poc_arr
        df['VAH'] = vah_arr
        df['VAL'] = val_arr
        return df

    def apply_ibt_logic(
        self,
        df: pd.DataFrame,
        poc_lookback: int = None,
        poc_bins: int = None,
        poc_va_pct: float = None,
        poc_only_tail: bool = None,
    ) -> pd.DataFrame:
        if df.empty:
            return df

        df = df.copy()

        # 1. EMA 200 (Filtro de Tendencia Maestro)
        df['EMA_200'] = df['Close'].ewm(span=config.EMA_PERIOD, adjust=False).mean()

        # 1 si el precio está arriba de la EMA (Alcista), 0 si está abajo (Bajista)
        df['trend'] = (df['Close'] > df['EMA_200']).astype(int)

        # 2. Bandas de Bollinger (Nombres corregidos para hacer match con la estrategia)
        sma = df['Close'].rolling(window=config.BB_LENGTH).mean()
        std = df['Close'].rolling(window=config.BB_LENGTH).std()
        
        # Guardamos las bandas con las etiquetas exactas que la estrategia busca
        df['Lower_BB'] = sma - (config.BB_STD * std)
        df['Upper_BB'] = sma + (config.BB_STD * std)

        # 3. FILTRO IBT: Volumen Promedio (Últimas 20 velas)
        df['Vol_Avg'] = df['Volume'].rolling(window=20).mean()

        # 4. Cálculo del ATR oficial (Average True Range) de 14 períodos
        tr1 = df['High'] - df['Low']
        tr2 = abs(df['High'] - df['Close'].shift(1))
        tr3 = abs(df['Low'] - df['Close'].shift(1))
        df['ATR'] = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1).rolling(window=14).mean()

        # 5. Volume Profile causal (POC, VAH, VAL)
        # En ejecución en vivo con POC_MODE="off" (y sin lookback forzado), solo calculamos la cola si hace falta
        if poc_only_tail is None:
            poc_only_tail = (poc_lookback is None and getattr(config, 'POC_MODE', 'off') == 'off')

        if poc_lookback is not None or getattr(config, 'POC_MODE', 'off') != 'off':
            lookback = poc_lookback or getattr(config, 'POC_LOOKBACK', 96)
            bins = poc_bins or getattr(config, 'POC_BINS', 24)
            va_pct = poc_va_pct or getattr(config, 'POC_VALUE_AREA_PCT', 0.70)
            df = self._aplicar_volume_profile_causal(
                df, lookback=lookback, bins=bins, va_pct=va_pct, only_tail=poc_only_tail
            )

        return df

if __name__ == "__main__":
    from data_loader import DataLoader
    
    loader = DataLoader()
    df = loader.get_data("EURUSD=X")
    
    indicators = TechnicalIndicators()
    # Usamos la función lógica correcta aquí también
    df = indicators.apply_ibt_logic(df)
    
    print(df.tail())
    print("\nColumnas de indicadores generadas:")
    print([col for col in df.columns if col not in ['Open', 'High', 'Low', 'Close', 'Adj Close', 'Volume']])