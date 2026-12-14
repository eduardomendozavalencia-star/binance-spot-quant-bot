from datetime import date
import logging
import config

class RiskManager:
    def __init__(self):
        self.operaciones_hoy = 0
        self.perdida_hoy = 0.0
        self.fecha_actual = date.today()

    def reset_diario(self):
        """Reinicia los contadores si cambiamos de día."""
        if self.fecha_actual != date.today():
            self.operaciones_hoy = 0
            self.perdida_hoy = 0.0
            self.fecha_actual = date.today()
            logging.info("🔄 Nuevo día detectado. Contadores de riesgo reiniciados.")

    def puede_operar(self):
        """Valida si el bot cumple las condiciones institucionales para abrir un trade."""
        self.reset_diario()
        
        # Límite de operaciones
        if self.operaciones_hoy >= config.MAX_OPERACIONES_DIARIAS:
            return False, f"Límite diario alcanzado ({self.operaciones_hoy}/{config.MAX_OPERACIONES_DIARIAS} operaciones)."
        
        # Límite de drawdown diario
        if self.perdida_hoy >= config.MAX_PERDIDA_DIARIA_USD:
            return False, f"Hard Stop diario alcanzado. Pérdida acumulada hoy: -${self.perdida_hoy:.2f} USD."
            
        return True, "OK"

    def registrar_resultado(self, pnl_neto):
        """Registra el PnL de una operación cerrada para el control diario."""
        self.operaciones_hoy += 1
        if pnl_neto < 0:
            self.perdida_hoy += abs(pnl_neto)
        
        logging.info(f"🛡️ RiskManager Actualizado -> Operaciones hoy: {self.operaciones_hoy} | Pérdida acumulada hoy: -${self.perdida_hoy:.2f} USD")