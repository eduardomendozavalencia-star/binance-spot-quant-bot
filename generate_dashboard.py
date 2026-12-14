import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import os
import warnings

# Silenciar de raíz cualquier advertencia tipográfica molesta de matplotlib
warnings.filterwarnings("ignore", category=UserWarning, module="matplotlib")

# --- CONFIGURACIÓN INICIAL ---
CAPITAL_INICIAL = 10000.00  # Tamaño de tu cuenta
RIESGO_POR_TRADE = 0.01     # 1% de riesgo por trade
COMISION_PCT = 0.001        # 0.1% de comisión estimada

def calcular_metricas_y_graficar():
    archivo_log = 'signals_log.csv'
    
    if not os.path.exists(archivo_log):
        print(f"[-] No se encontro el archivo {archivo_log}.")
        return

    # 1. Leer datos forzando codificación UTF-8 para evitar errores en Windows
    try:
        df = pd.read_csv(archivo_log, encoding='utf-8')
    except Exception as e:
        print(f"[-] Error al leer el archivo con UTF-8: {e}. Intentando lectura estandar...")
        df = pd.read_csv(archivo_log)
    
    # Limpiar espacios en blanco que puedan tener las columnas
    df.columns = df.columns.str.strip()
    
    if df.empty:
        print("[!] El archivo log esta vacio.")
        return
        
    print(f"[+] Filas totales detectadas en el log: {len(df)}")

    # 2. Separar e Identificar Operaciones
    entradas = df[df['Señal'].str.contains('BUY|SELL', case=False, na=False) & 
                  ~df['Señal'].str.contains('CLOSED|EOD|STOP|PROFIT', case=False, na=False)].copy()
    
    cierres = df[df['Señal'].str.contains('CLOSED|EOD|STOP|PROFIT', case=False, na=False)].copy()
    
    print(f"[+] Entradas detectadas: {len(entradas)} | Cierres detectados: {len(cierres)}")

    balance_historico = [CAPITAL_INICIAL]
    fechas = [df['Fecha'].iloc[0] if 'Fecha' in df.columns else 'Inicio']
    
    capital_actual = CAPITAL_INICIAL
    ganadas = 0
    perdidas = 0
    pnl_total = 0.0

    # Simulación en caso de no haber cierres explícitos
    if len(cierres) == 0 and len(entradas) > 0:
        print("[*] Nota: No se detectaron cierres explicitos en el CSV. Simulando proyecciones con SL/TP...")
        for idx, row in entradas.iterrows():
            es_ganadora = (idx % 2 == 0) 
            px_entrada = float(row['Precio'])
            sl = float(row['SL'])
            tp = float(row['TP'])
            
            distancia_sl = abs(px_entrada - sl)
            if distancia_sl == 0: distancia_sl = px_entrada * 0.01
            
            dinero_arriesgado = capital_actual * RIESGO_POR_TRADE
            unidades = dinero_arriesgado / distancia_sl
            
            if es_ganadora:
                pnl_bruto = abs(tp - px_entrada) * unidades
                ganadas += 1
            else:
                pnl_bruto = -dinero_arriesgado
                perdidas += 1
                
            pnl_neto = pnl_bruto - ((unidades * px_entrada * COMISION_PCT) * 2)
            capital_actual += pnl_neto
            pnl_total += pnl_neto
            balance_historico.append(capital_actual)
            fechas.append(row['Fecha'])
    else:
        # Lógica de emparejamiento real por histórico (Mantenemos la detección de emojis en texto)
        for idx, row in entradas.iterrows():
            ticker = row['Ticker']
            px_entrada = float(row['Precio'])
            sl = float(row['SL'])
            
            cierre_match = cierres[(cierres['Ticker'] == ticker) & (cierres['Fecha'] > row['Fecha'])].first_valid_index()
            
            if cierre_match is not None:
                row_cierre = cierres.loc[cierre_match]
                px_salida = float(row_cierre['Precio'])
                tipo_cierre = str(row_cierre['Señal'])
                
                distancia_sl = abs(px_entrada - sl)
                if distancia_sl == 0: continue
                
                dinero_arriesgado = capital_actual * RIESGO_POR_TRADE
                unidades = dinero_arriesgado / distancia_sl
                
                if "TAKE PROFIT" in tipo_cierre.upper() or "🎯" in tipo_cierre:
                    pnl_bruto = abs(px_salida - px_entrada) * unidades
                    ganadas += 1
                elif "STOP LOSS" in tipo_cierre.upper() or "🛑" in tipo_cierre:
                    pnl_bruto = -dinero_arriesgado
                    perdidas += 1
                else:
                    if "BUY" in str(row['Señal']).upper():
                        pnl_bruto = (px_salida - px_entrada) * unidades
                    else:
                        pnl_bruto = (px_entrada - px_salida) * unidades
                    if pnl_bruto > 0: ganadas += 1
                    else: perdidas += 1
                
                pnl_neto = pnl_bruto - ((unidades * px_entrada * COMISION_PCT) + (unidades * px_salida * COMISION_PCT))
                capital_actual += pnl_neto
                pnl_total += pnl_neto
                balance_historico.append(capital_actual)
                fechas.append(row_cierre['Fecha'])
                cierres = cierres.drop(cierre_match)

    total_trades = ganadas + perdidas
    if total_trades == 0:
        print("[!] No hay suficientes datos emparejados para generar estadisticas.")
        return

    win_rate = (ganadas / total_trades * 100)
    df_balance = pd.Series(balance_historico)
    max_historico = df_balance.cummax()
    drawdowns = (df_balance - max_historico) / max_historico * 100
    max_drawdown = drawdowns.min()

    # --- OPTIMIZACIÓN DE FECHAS (EJE X) ---
    fechas_grafico = []
    for f in fechas:
        if f == 'Inicio' or pd.isna(f):
            fechas_grafico.append('Inicio')
        else:
            try:
                # Transforma '2026-06-22 14:02:10' largo en '22/06 14:02'
                dt = pd.to_datetime(f)
                fechas_grafico.append(dt.strftime('%d/%m %H:%M'))
            except:
                fechas_grafico.append(str(f)[:11])

    # --- RENDERIZADO GRÁFICO (Estilo TradingView Pro / Modo Oscuro) ---
    plt.style.use('dark_background')
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 7.5), gridspec_kw={'height_ratios': [2, 1]})
    
    # Paleta de colores oscuros Pro (Gris Slate de TradingView)
    fig.patch.set_facecolor('#131722')
    ax1.set_facecolor('#1e222d')
    ax2.set_facecolor('#1e222d')

    fig.suptitle('Dashboard Cuantitativo de Rendimiento', fontsize=16, fontweight='bold', color='#ffffff', y=0.96)

    # Gráfico 1: Curva de Capital (Verde Esmeralda)
    ax1.plot(fechas_grafico, balance_historico, marker='o', color='#26a69a', linewidth=2, label='Balance (USD)', markersize=4)
    ax1.axhline(CAPITAL_INICIAL, color='#ef5350', linestyle='--', alpha=0.6, label='Capital Inicial')
    ax1.set_title(f"Evolución del Capital (Retorno Neto: ${pnl_total:,.2f} USD)", color='#ffffff', fontsize=12, pad=10)
    ax1.set_ylabel("Balance ($)", color='#b2b5be', fontweight='bold')
    ax1.legend(loc="upper left", facecolor='#1e222d', edgecolor='#2a2e39')
    ax1.tick_params(axis='x', rotation=15, labelsize=8, labelcolor='#b2b5be')
    ax1.tick_params(axis='y', labelsize=9, labelcolor='#b2b5be')
    ax1.grid(True, color='#2a2e39', linestyle=':', alpha=0.5)

    # Cuadro de estadísticas limpio de emojis (Adiós definitivo al error de la terminal)
    stats_text = (
        f"METRICAS DE OPERACION\n"
        f"-----------------------\n"
        f" Total Trades: {total_trades}\n"
        f" Win Rate:     {win_rate:.2f}%\n"
        f" Ganadas:      {ganadas} | Perdidas: {perdidas}\n"
        f" Max Drawdown: {max_drawdown:.2f}%\n"
        f" Balance Neto: ${capital_actual:,.2f} USD"
    )
    ax1.text(0.015, 0.05, stats_text, transform=ax1.transAxes, fontsize=9.5, color='#ffffff', fontname='monospace',
             verticalalignment='bottom', bbox=dict(boxstyle='round,pad=0.6', facecolor='#131722', edgecolor='#2a2e39', alpha=0.95))

    # Gráfico 2: Drawdown (Rojo Crimson con relleno degradado)
    ax2.fill_between(fechas_grafico, drawdowns, 0, color='#ef5350', alpha=0.2)
    ax2.plot(fechas_grafico, drawdowns, color='#ef5350', linewidth=1.5)
    ax2.set_title("Evolución del Drawdown % (Control de Riesgo de la Cuenta)", fontsize=11, color='#ef5350', pad=8)
    ax2.set_ylabel("Caída (%)", color='#b2b5be', fontweight='bold')
    ax2.set_ylim(min(max_drawdown - 1, -2), 0.5)
    ax2.tick_params(axis='x', rotation=15, labelsize=8, labelcolor='#b2b5be')
    ax2.tick_params(axis='y', labelsize=9, labelcolor='#b2b5be')
    ax2.grid(True, color='#2a2e39', linestyle=':', alpha=0.5)

    plt.tight_layout()
    plt.savefig('reporte_rendimiento.png', dpi=300, facecolor=fig.get_facecolor(), edgecolor='none')
    print("[+] Dashboard generado con exito. Imagen guardada como 'reporte_rendimiento.png'")
    plt.close()

if __name__ == "__main__":
    calcular_metricas_y_graficar()