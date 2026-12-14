# backtester.py
import logging
import requests
import pandas as pd
import config
from data_loader import DataLoader
from indicators import TechnicalIndicators
from strategy import TradingStrategy
from strategy_scalping import ScalpingReversionStrategy

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


def cargar_historico_extendido(ticker: str, interval: str = "15m", target_candles: int = 3000) -> pd.DataFrame:
    """
    Descarga hasta `target_candles` velas nativas paginadas desde Binance API (~31 días en 15m)
    para obtener muestra estadística sólida en el A/B test. Hace fallback a DataLoader si falla.
    """
    loader = DataLoader()
    if not loader._es_activo_cripto(ticker):
        return loader.get_data(ticker, interval=interval, period=getattr(config, 'DATA_PERIOD', '30d'))

    symbol = loader._convertir_a_simbolo_binance(ticker)
    all_rows = []
    end_time = None

    try:
        while len(all_rows) < target_candles:
            batch = min(1000, target_candles - len(all_rows))
            params = {'symbol': symbol, 'interval': interval, 'limit': batch}
            if end_time is not None:
                params['endTime'] = end_time

            res = requests.get(loader.binance_klines_url, params=params, timeout=10)
            res.raise_for_status()
            data = res.json()
            if not data:
                break

            all_rows = data + all_rows
            end_time = int(data[0][0]) - 1
            if len(data) < batch:
                break

        if all_rows:
            df = pd.DataFrame(all_rows)[[0, 1, 2, 3, 4, 5]]
            df.columns = ['Time', 'Open', 'High', 'Low', 'Close', 'Volume']
            df['Time'] = pd.to_datetime(df['Time'], unit='ms')
            df.set_index('Time', inplace=True)
            df = df.astype(float)
            df = df[~df.index.duplicated(keep='last')]
            df.sort_index(inplace=True)
            df.index.name = ticker
            return df
    except Exception as exc:
        logging.warning(f"⚠️ No se pudo paginar histórico Binance para {ticker}: {exc}. Usando DataLoader.")

    return loader.get_data(ticker, interval=interval, period=getattr(config, 'DATA_PERIOD', '30d'))


def simular_estrategia(
    df: pd.DataFrame,
    ticker: str,
    interval: str,
    allowed_directions,
    poc_mode: str = "off",
    be_activation: float = 0.60,
    be_coverage: float = 0.0025,
    min_velas: int = 200,
):
    """Ejecuta la simulación sobre un DataFrame ya enriquecido con indicadores."""
    strategy_tendencia = TradingStrategy()
    strategy_scalping = ScalpingReversionStrategy()

    historial_operaciones = []
    trades_descartados_rb = 0
    trades_bloqueados_direccion = 0
    capital_flotante = config.CAPITAL_TOTAL
    ultima_semana_procesada = None
    is_tradfi = ticker in ["SPY", "QQQ", "GC=F", "SI=F"]

    i = min(min_velas, max(50, len(df) - 10))
    while i < len(df):
        # Las columnas de indicadores ya son causales; solo pasamos las últimas 30 velas para evaluate/cooldown
        df_historico_hasta_hoy = df.iloc[max(0, i - 30):i + 1]
        fecha_actual = df.index[i]

        semana_actual = fecha_actual.isocalendar()[1]
        if ultima_semana_procesada is not None and semana_actual != ultima_semana_procesada:
            pnl_acumulado = sum(op['PnL Neto'] for op in historial_operaciones)
            capital_flotante = config.CAPITAL_TOTAL + pnl_acumulado
        ultima_semana_procesada = semana_actual

        decision = strategy_tendencia.evaluate(df_historico_hasta_hoy, poc_mode=poc_mode)
        if decision['signal'] == 'None':
            decision = strategy_scalping.evaluate(df_historico_hasta_hoy, poc_mode=poc_mode)

        if decision['signal'] != 'None' and is_tradfi:
            hora = fecha_actual.hour
            minuto = fecha_actual.minute
            if hora < 10 or (hora >= 15 and minuto >= 30) or hora >= 16:
                decision['signal'] = 'None'

        if decision['signal'] != 'None':
            is_buy = "BUY" in decision['signal']
            is_sell = "SELL" in decision['signal']

            if (is_buy and "BUY" not in allowed_directions) or (is_sell and "SELL" not in allowed_directions):
                trades_bloqueados_direccion += 1
                i += 1
                continue

            precio_entrada = decision['price']
            sl = decision['sl']
            tp = decision['tp']
            tipo_senal = decision['signal']

            distancia_sl = abs(precio_entrada - sl)
            distancia_tp = abs(tp - precio_entrada)
            ratio_proyectado = (distancia_tp / distancia_sl) if distancia_sl > 0 else 0

            if ratio_proyectado < config.RATIO_RB_MINIMO:
                trades_descartados_rb += 1
                i += 1
                continue

            be_activado = False
            if "BUY" in tipo_senal:
                precio_activacion_be = precio_entrada + (distancia_tp * be_activation)
                precio_be_neto = precio_entrada * (1 + be_coverage)
            else:
                precio_activacion_be = precio_entrada - (distancia_tp * be_activation)
                precio_be_neto = precio_entrada * (1 - be_coverage)

            resultado = 'Abierta/Inconclusa'
            indice_salida = i + 1
            precio_cierre_forzado = None

            for j in range(i + 1, len(df)):
                futura_vela = df.iloc[j]
                fecha_futura = df.index[j]

                if is_tradfi and (fecha_futura.hour == 15 and fecha_futura.minute >= 45):
                    resultado = 'CIERRE DIARIO 🕒'
                    indice_salida = j
                    precio_cierre_forzado = futura_vela['Close']
                    break

                if "BUY" in tipo_senal:
                    if futura_vela['Low'] <= sl:
                        resultado = 'BREAK EVEN 🛡️' if be_activado else 'STOP LOSS 🛑'
                        indice_salida = j
                        break
                    elif futura_vela['High'] >= tp:
                        resultado = 'TAKE PROFIT 🎯'
                        indice_salida = j
                        break
                    elif not be_activado and futura_vela['High'] >= precio_activacion_be:
                        be_activado = True
                        sl = max(sl, precio_be_neto)
                elif "SELL" in tipo_senal:
                    if futura_vela['High'] >= sl:
                        resultado = 'BREAK EVEN 🛡️' if be_activado else 'STOP LOSS 🛑'
                        indice_salida = j
                        break
                    elif futura_vela['Low'] <= tp:
                        resultado = 'TAKE PROFIT 🎯'
                        indice_salida = j
                        break
                    elif not be_activado and futura_vela['Low'] <= precio_activacion_be:
                        be_activado = True
                        sl = min(sl, precio_be_neto)

            if resultado != 'Abierta/Inconclusa':
                dinero_riesgo_usd = capital_flotante * (config.PORCENTAJE_RIESGO / 100)

                if distancia_sl > 0:
                    unidades_lotaje = dinero_riesgo_usd / distancia_sl
                    if resultado == 'TAKE PROFIT 🎯':
                        precio_salida = tp
                        pnl_bruto = unidades_lotaje * distancia_tp
                    elif resultado == 'STOP LOSS 🛑':
                        precio_salida = sl
                        pnl_bruto = -dinero_riesgo_usd
                        fecha_sl = df.index[indice_salida]
                        strategy_tendencia.registrar_stop_loss(ticker, fecha_sl)
                        strategy_scalping.registrar_stop_loss(ticker, fecha_sl)
                    elif resultado == 'BREAK EVEN 🛡️':
                        precio_salida = sl
                        pnl_bruto = unidades_lotaje * (
                            (precio_salida - precio_entrada) if "BUY" in tipo_senal else (precio_entrada - precio_salida)
                        )
                    else:
                        precio_salida = precio_cierre_forzado
                        pnl_bruto = unidades_lotaje * (
                            (precio_salida - precio_entrada) if "BUY" in tipo_senal else (precio_entrada - precio_salida)
                        )
                else:
                    unidades_lotaje = 0
                    pnl_bruto = 0.0
                    precio_salida = precio_entrada

                tamaño_posicion_entrada_usd = unidades_lotaje * precio_entrada
                if tamaño_posicion_entrada_usd > capital_flotante:
                    unidades_lotaje = capital_flotante / precio_entrada
                    tamaño_posicion_entrada_usd = capital_flotante

                tamaño_posicion_salida_usd = unidades_lotaje * precio_salida
                comision_porcentual = getattr(config, 'COMISION_PORCENTUAL', 0.001)
                comision = (tamaño_posicion_entrada_usd * comision_porcentual) + (tamaño_posicion_salida_usd * comision_porcentual)
                pnl_neto = pnl_bruto - comision

                historial_operaciones.append({
                    'Fecha Entrada': fecha_actual,
                    'Ticker': ticker,
                    'Estrategia': tipo_senal,
                    'Resultado': resultado,
                    'PnL Bruto': pnl_bruto,
                    'Comisión': comision,
                    'PnL Neto': pnl_neto,
                })
                i = indice_salida + 1
            else:
                i += 1
        else:
            i += 1

    return historial_operaciones, trades_descartados_rb, trades_bloqueados_direccion


def resumir_metricas(operaciones):
    """Calcula métricas agregadas de rendimiento y drawdown."""
    if not operaciones:
        return {
            'ops': 0, 'tp': 0, 'be': 0, 'sl': 0,
            'win_rate_efectivo': 0.0, 'profit_factor': 0.0,
            'comisiones': 0.0, 'pnl_neto': 0.0, 'max_dd': 0.0,
        }

    df_ops = pd.DataFrame(operaciones).sort_values('Fecha Entrada')
    tp = int((df_ops['Resultado'] == 'TAKE PROFIT 🎯').sum())
    be = int((df_ops['Resultado'] == 'BREAK EVEN 🛡️').sum())
    sl = int((df_ops['Resultado'] == 'STOP LOSS 🛑').sum())
    ops = len(df_ops)

    ganancias_brutas = df_ops.loc[df_ops['PnL Neto'] > 0, 'PnL Neto'].sum()
    perdidas_brutas = abs(df_ops.loc[df_ops['PnL Neto'] < 0, 'PnL Neto'].sum())
    profit_factor = (ganancias_brutas / perdidas_brutas) if perdidas_brutas > 0 else (99.99 if ganancias_brutas > 0 else 0.0)

    equity = config.CAPITAL_TOTAL + df_ops['PnL Neto'].cumsum()
    peaks = equity.cummax()
    drawdowns = peaks - equity
    max_dd = float(drawdowns.max()) if not drawdowns.empty else 0.0

    return {
        'ops': ops,
        'tp': tp,
        'be': be,
        'sl': sl,
        'win_rate_efectivo': ((tp + be) / ops) * 100.0 if ops > 0 else 0.0,
        'profit_factor': float(profit_factor),
        'comisiones': float(df_ops['Comisión'].sum()),
        'pnl_neto': float(df_ops['PnL Neto'].sum()),
        'max_dd': max_dd,
    }


def run_backtest(ticker, interval, period, allowed_directions, poc_mode="off", poc_lookback=96):
    logging.info(f"====== BACKTESTING {ticker} ({interval} | POC={poc_mode} | W={poc_lookback}) ======")
    df_raw = cargar_historico_extendido(ticker, interval=interval, target_candles=3000)
    if df_raw is None or df_raw.empty:
        logging.error(f"No se pudieron descargar datos para {ticker}.")
        return []

    df = TechnicalIndicators().apply_ibt_logic(df_raw, poc_lookback=poc_lookback)
    historial, descartados, bloqueados = simular_estrategia(
        df, ticker, interval, allowed_directions, poc_mode=poc_mode
    )
    imprimir_reporte_semanal(historial, ticker, descartados, bloqueados, interval)
    return historial


def imprimir_reporte_semanal(operaciones, ticker, descartados, bloqueados, interval):
    if not operaciones:
        print(f"\n--- No hubo operaciones concluidas para {ticker} ---\n")
        return

    m = resumir_metricas(operaciones)
    balance_final = config.CAPITAL_TOTAL + m['pnl_neto']
    print(f"\n{'='*64}\n   📊 REPORTE ALINEADO ({interval.upper()}): {ticker}\n{'='*64}")
    print(f"Capital Final del Bot         : ${balance_final:.2f} USD")
    print(f"Desglose de Cierres           : {m['tp']} ✅ TP  |  {m['sl']} ❌ SL  |  {m['be']} 🛡️ BE")
    print(f"Win Rate Efectivo (TP+BE)     : {m['win_rate_efectivo']:.1f}% | Profit Factor: {m['profit_factor']:.2f}")
    print(f"Gasto Total en Comisiones     : -${m['comisiones']:.2f} USD | Max DD: -${m['max_dd']:.2f} USD")
    print(f"RESULTADO NETO DEL PERIODO    : {'+' if m['pnl_neto']>=0 else ''}${m['pnl_neto']:.2f} USD")
    print("="*64 + "\n")


def comparar_escenarios_poc(activos_a_probar):
    """Ejecuta comparativa A/B entre estrategia actual y las variantes POC en ventanas 96 (24h) y 192 (48h)."""
    indicators = TechnicalIndicators()
    datos_cache = {}

    for ticker, ajustes in activos_a_probar.items():
        interval = ajustes.get("interval", "15m")
        df_raw = cargar_historico_extendido(ticker, interval=interval, target_candles=3000)
        if df_raw is not None and not df_raw.empty:
            datos_cache[ticker] = (df_raw, interval, ajustes.get("directions", ["BUY"]))
            logging.info(f"📦 Histórico cargado para {ticker}: {len(df_raw)} velas ({df_raw.index[0]} -> {df_raw.index[-1]})")

    escenarios = [
        ("A: Baseline (Actual)", "off", 96),
        ("B1: Ceiling Filter (24h)", "ceiling_filter", 96),
        ("B2: Ceiling Filter (48h)", "ceiling_filter", 192),
        ("C1: Value Confluence (24h)", "value_confluence", 96),
        ("C2: Value Confluence (48h)", "value_confluence", 192),
        ("D1: TP Calibrado POC (24h)", "tp_poc", 96),
        ("D2: TP Calibrado POC (48h)", "tp_poc", 192),
    ]

    resultados_tabla = []
    por_lookback = {}

    for nombre, mode, lookback in escenarios:
        if lookback not in por_lookback:
            por_lookback[lookback] = {
                ticker: indicators.apply_ibt_logic(df_raw, poc_lookback=lookback)
                for ticker, (df_raw, _, _) in datos_cache.items()
            }

        ops_globales = []
        for ticker, (_, interval, dirs) in datos_cache.items():
            df_ind = por_lookback[lookback][ticker]
            ops, _, _ = simular_estrategia(df_ind, ticker, interval, dirs, poc_mode=mode)
            ops_globales.extend(ops)

        m = resumir_metricas(ops_globales)
        resultados_tabla.append((nombre, m))

    print("\n" + "=" * 96)
    print("🧪 BENCHMARK A/B CONSOLIDADO (BTC, SOL, ETH, BNB | SPOT BUY | BE 60% | ~31 DÍAS BINANCE)")
    print("=" * 96)
    print(f"{'Variante':<28} | {'Ops':>3} | {'TP':>2} | {'BE':>2} | {'SL':>2} | {'WR%':>6} | {'PF':>5} | {'MaxDD':>7} | {'PnL Neto':>10}")
    print("-" * 96)
    for nombre, m in resultados_tabla:
        print(
            f"{nombre:<28} | {m['ops']:>3} | {m['tp']:>2} | {m['be']:>2} | {m['sl']:>2} | "
            f"{m['win_rate_efectivo']:>5.1f}% | {m['profit_factor']:>5.2f} | "
            f"-${m['max_dd']:>5.2f} | {'+' if m['pnl_neto']>=0 else '-'}${abs(m['pnl_neto']):>7.2f}"
        )
    print("=" * 96 + "\n")
    return resultados_tabla


if __name__ == "__main__":
    activos_live = {
        ticker: {
            "interval": ajustes.get("interval", "15m"),
            "directions": ["BUY"],  # Spot solo compras
        }
        for ticker, ajustes in config.ASSET_SETTINGS.items()
    }
    comparar_escenarios_poc(activos_live)
