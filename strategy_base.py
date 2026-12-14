import config
import logging
import pandas as pd

class BaseStrategy:
    def __init__(self):
        self.cooldowns = {}

    def aplicar_regla_poc(self, direction, precio_entrada, precio_tp, last_row, poc_mode="off"):
        """
        Evalúa filtros o calibraciones basados en POC/VAH/VAL según poc_mode.
        Retorna (aprobado: bool, nuevo_tp: float, motivo: str).
        """
        if poc_mode == "off" or 'POC' not in last_row or pd.isna(last_row['POC']):
            return True, precio_tp, "POC_OFF"

        poc = float(last_row['POC'])
        vah = float(last_row['VAH']) if ('VAH' in last_row and not pd.isna(last_row['VAH'])) else poc
        val = float(last_row['VAL']) if ('VAL' in last_row and not pd.isna(last_row['VAL'])) else poc
        atr = float(last_row['ATR']) if ('ATR' in last_row and not pd.isna(last_row['ATR']) and last_row['ATR'] > 0) else (precio_entrada * 0.005)

        if direction == "BUY":
            dist_tp = precio_tp - precio_entrada
            if dist_tp <= 0:
                return False, precio_tp, "TP inválido"

            if poc_mode == "ceiling_filter":
                if precio_entrada < poc < precio_tp and (poc - precio_entrada) < (0.40 * dist_tp):
                    return False, precio_tp, "Bloqueado por POC muro cercano encima"

            elif poc_mode == "value_confluence":
                cerca_de_val = precio_entrada <= (val + atr * 0.35)
                rebote_en_poc = abs(precio_entrada - poc) <= (atr * 0.50) and precio_entrada >= poc
                if not (cerca_de_val or rebote_en_poc):
                    return False, precio_tp, "Fuera de zona de valor (VAL/POC)"

            elif poc_mode == "tp_poc":
                barreras = sorted(b for b in (poc, vah) if (precio_entrada + 0.65 * dist_tp) <= b < precio_tp)
                if barreras:
                    nuevo_tp = round(barreras[0] * 0.999, 5)
                    if nuevo_tp > precio_entrada:
                        return True, nuevo_tp, "TP calibrado a barrera POC/VAH"

        elif direction == "SELL":
            dist_tp = precio_entrada - precio_tp
            if dist_tp <= 0:
                return False, precio_tp, "TP inválido"

            if poc_mode == "ceiling_filter":
                if precio_tp < poc < precio_entrada and (precio_entrada - poc) < (0.40 * dist_tp):
                    return False, precio_tp, "Bloqueado por POC soporte cercano debajo"

            elif poc_mode == "value_confluence":
                cerca_de_vah = precio_entrada >= (vah - atr * 0.35)
                rechazo_en_poc = abs(precio_entrada - poc) <= (atr * 0.50) and precio_entrada <= poc
                if not (cerca_de_vah or rechazo_en_poc):
                    return False, precio_tp, "Fuera de zona de valor (VAH/POC)"

            elif poc_mode == "tp_poc":
                barreras = sorted((b for b in (poc, val) if precio_tp < b <= (precio_entrada - 0.65 * dist_tp)), reverse=True)
                if barreras:
                    nuevo_tp = round(barreras[0] * 1.001, 5)
                    if nuevo_tp < precio_entrada:
                        return True, nuevo_tp, "TP calibrado a barrera POC/VAL"

        return True, precio_tp, "OK"

    def calcular_lotaje(self, precio_entrada, precio_sl, ticker):
        try:
            dinero_en_riesgo = config.CAPITAL_TOTAL * (config.PORCENTAJE_RIESGO / 100.0)
            distancia_sl = abs(precio_entrada - precio_sl)
            
            if distancia_sl == 0: 
                return 0
            
            unidades = dinero_en_riesgo / distancia_sl
            
            # Convertimos a mayúsculas por seguridad si viene como string
            ticker_upper = str(ticker).upper()
            
            # --- ASIGNACIÓN DINÁMICA DE PRECISIÓN ---
            # Si yfinance nos pasa "Date", el nivel de precio del activo rescatará el cálculo
            if "BTC" in ticker_upper or precio_entrada > 20000: 
                lotes = round(unidades, 4)  # 4 decimales para BTC (ej. 0.0001)
            elif "ETH" in ticker_upper or precio_entrada > 1000:
                lotes = round(unidades, 3)  # 3 decimales para ETH (ej. 0.001)
            elif "SOL" in ticker_upper or (precio_entrada > 10 and precio_entrada <= 1000):
                lotes = round(unidades, 2)  # 2 decimales para SOL (ej. 0.01)
            elif "=X" in ticker_upper: 
                lotes = round(unidades, 1)
            else: 
                lotes = round(unidades, 2)
            
            # --- ESCUDO PROTECTOR ANTICERO ---
            # Si el redondeo mató la posición a 0.0 pero sí había capital para operar,
            # le asignamos el lote mínimo permitido por Binance.
            if lotes == 0.0 and unidades > 0:
                if "BTC" in ticker_upper or precio_entrada > 20000:
                    lotes = 0.0001
                elif "ETH" in ticker_upper or precio_entrada > 1000:
                    lotes = 0.001
                else:
                    lotes = 0.01
                    
            return lotes
                
        except Exception as e:
            logging.error(f"Error al calcular lotaje: {e}")
            return 0

    def registrar_stop_loss(self, ticker, fecha_evento):
        self.cooldowns[ticker] = fecha_evento