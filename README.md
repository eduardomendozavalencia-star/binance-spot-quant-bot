# 🤖 EDU Trading Bot — Arquitectura Algorítmica para Binance Spot

Bot de trading algorítmico automatizado para el mercado **Binance Spot**, diseñado bajo una arquitectura modular en Python. Combina ingesta nativa de velas en tiempo real vía REST API de Binance, análisis técnico cuantitativo (EMA 200, Bandas de Bollinger, ATR y **Volume Profile / Point of Control causal**), gestión estricta de riesgo institucional, **Break Even dinámico** y notificaciones en tiempo real vía Telegram.

---

## 🧭 Arquitectura del Sistema

![Flujo Maestro del Bot](Diagrama%20Bot_EduT.drawio.png)

El sistema se organiza en módulos desacoplados:

| Módulo | Responsabilidad |
| :--- | :--- |
| `executor.py` *(privado)* | Motor principal en tiempo real: escaneo multi-activo, política de **Slot Único**, validación de dirección Spot, ejecución `MARKET`, Break Even dinámico, recuperación de estado (`bot_status.json`) y manejo de errores API (`-2015`). |
| `config.py` *(privado)* | Configuración de activos monitoreados (`BTC-USD`, `SOL-USD`, `ETH-USD`, `BNB-USD`), gestión de capital, límites diarios y modo del motor POC (`POC_MODE`). |
| `data_loader.py` | Descarga nativa de velas (`klines`) desde Binance `/api/v3/klines` con **3 reintentos rápidos** (pausa de 2s) y fallback automático seguro a `yfinance` (`period="30d"`). |
| `indicators.py` | Cálculo nativo (Pandas/NumPy) de `EMA_200`, Bandas de Bollinger, `Vol_Avg`, `ATR` y **Volume Profile causal vectorizado** (`POC`, `VAH`, `VAL` sin *look-ahead bias*). |
| `strategy_base.py` | Clase base compartida: cálculo dinámico de lotaje con truncado estricto y motor de reglas configurables de **POC** (`off`, `ceiling_filter`, `value_confluence`, `tp_poc`). |
| `strategy.py` / `strategy_scalping.py` *(privados)* | Estrategias de tendencia y reversión a la media con filtros anti-ruido (*Anti-Whipsaw*), validación de volumen institucional, filtro *Anti-Doji* y cooldown tras Stop Loss. |
| `risk_manager.py` | Control diario de riesgo institucional: límite máximo de operaciones diarias, *Hard Stop* de pérdida máxima diaria y reinicio automático por cambio de fecha. |
| `notifier.py` | Alertas de Telegram con `timeout=20s`, **3 reintentos** (pausa de 5s) y filtro de seguridad **`TelegramTokenMaskFilter`** que enmascara tokens (`bot***REDACTED***`) en todos los logs y excepciones. |
| `ip_guard.py` | Centinela de IP pública: detecta cambios de IP externa y envía alerta proactiva a Telegram para actualizar la lista blanca en Binance antes de que ocurra un error `-2015`. |
| `backtester.py` | Banco de pruebas históricas y comparativa **A/B** paginada sobre velas nativas de Binance, alineado con el Break Even y comisiones de producción. |
| `generate_dashboard.py` | Generación visual de reportes y métricas de rendimiento desde la bitácora de operaciones. |
| `emergency_close.py` | Script de contingencia para cierre manual de emergencia. |

---

## ⚙️ Capacidades Clave Implementadas

* **Escaneo Multi-Activo en Slot Único:** Monitorea simultáneamente pares Spot de alta liquidez (`BTC-USD`, `SOL-USD`, `ETH-USD`, `BNB-USD` en velas de `15m`) permitiendo **1 sola posición abierta a la vez** para evitar exposición correlacionada simultánea.
* **Protección Spot (`-2010` Guard):** Valida las direcciones permitidas por activo (`["BUY"]`) antes de enviar órdenes al exchange, bloqueando señales de venta en corto en cuentas Spot.
* **Break Even Automático Calibrado:** Al alcanzar el umbral de avance hacia el Take Profit, mueve automáticamente el Stop Loss por encima del precio de entrada cubriendo comisiones ida/vuelta y *slippage*.
* **Volume Profile / POC Causal:** Calcula el *Point of Control* (`POC`) y el Área de Valor (`VAH` / `VAL` al 70% del volumen) sobre ventanas móviles (24h/48h) para calibrar objetivos de Take Profit (`tp_poc`) o filtrar zonas de resistencia.
* **Failsafe de Estado:** Persiste la posición activa en `bot_status.json` para retomar el monitoreo del SL/TP/BE tras un reinicio sin quedar a ciegas.

---

## 🔒 Seguridad e Infraestructura

* **Aislamiento de Secretos:** Credenciales cargadas únicamente desde variables de entorno (`.env` mediante `python-dotenv`).
* **Protección en `.gitignore`:** Las credenciales (`.env`), bitácoras (`*.csv`, `*.json`), archivos privados de configuración (`config.py`) y núcleo propietario (`executor.py`, `strategy.py`, `strategy_scalping.py`) están excluidos del control de versiones público.
* **Enmascaramiento Automático de Logs:** `TelegramTokenMaskFilter` sanea mensajes y trazas de error de `requests` / `urllib3` para que el token de Telegram jamás quede expuesto en consola ni archivos de log.
* **Centinela de IP & Soporte Testnet/Real:** Conmutación limpia entre **Binance Spot Testnet** y **Producción Real** mediante `.env`, con monitoreo continuo de IP pública (`ip_guard.py`).

---

## 🚀 Instalación y Despliegue (Local o VPS / Oracle Cloud VM)

### 1. Requisitos e Instalación
* **Python:** `3.11+`
* Instalar dependencias desde [requirements.txt](requirements.txt):

```bash
pip install -r requirements.txt
```

### 2. Configuración de Variables de Entorno (`.env`)
Crea un archivo `.env` en la raíz del proyecto (nunca lo subas a Git):

```env
BINANCE_API_KEY=tu_api_key_de_binance
BINANCE_SECRET_KEY=tu_secret_key_de_binance
BINANCE_IS_TESTNET=True

TELEGRAM_BOT_TOKEN=tu_token_de_botfather
TELEGRAM_CHAT_ID=tu_chat_id_numerico
```

> **Recomendación para VPS / Oracle VM:** Registra la IP pública fija de tu máquina virtual en *API Management* de Binance (habilitando solo Lectura y Trading Spot, **nunca Retiros**) y protege el archivo en Linux con `chmod 600 .env`.

### 3. Ejecución del Bot
```bash
# En Windows (Git Bash)
winpty python -u executor.py

# En Linux / Oracle Cloud VM (dentro de tmux o screen para ejecución 24/7)
python3 -u executor.py
```

### 4. Backtesting y Benchmark A/B
Para evaluar el rendimiento histórico y comparar variantes del motor POC contra la estrategia base sobre velas nativas de Binance:

```bash
python backtester.py
```
