"""
IDALIA — brain/kernel.py
=========================
Núcleo central. El corazón que late siempre.

El kernel corre en un bucle infinito:
  1. Evalúa el estado del sistema.
  2. Si puede trabajar, toma la siguiente tarea de la cola.
  3. La manda al Ejecutor.
  4. Registra el resultado.
  5. Repite.

No duerme. Solo espera cuando no hay trabajo.
"""

import time
import threading
import logging
import signal
import sys
from datetime import datetime
from typing import Optional

from brain.estados  import GestorEstados, Estado
from brain.memoria  import Memoria, TipoMemoria
from brain.decisor  import Decisor
from tareas.cola    import Cola, Prioridad, FuenteTarea
from tareas.ejecutor import Ejecutor

log = logging.getLogger("kernel")


# ─────────────────────────────────────────────
#  CONFIGURACIÓN DEL BUCLE
# ─────────────────────────────────────────────
INTERVALO_IDLE_SEG      = 2.0    # Pausa entre ciclos cuando no hay tareas
INTERVALO_TRABAJO_SEG   = 0.3    # Pausa entre ciclos cuando hay tareas
INTERVALO_OVERLOADED_SEG= 5.0    # Pausa cuando está saturada
CICLOS_HASTA_LIMPIEZA   = 500    # Cada cuántos ciclos limpiar memoria antigua


# ─────────────────────────────────────────────
#  KERNEL
# ─────────────────────────────────────────────
class Kernel:
    """
    Núcleo operativo de IDALIA.
    Coordina todos los módulos en un bucle continuo.
    """

    def __init__(self, config: dict = None):
        self.config  = config or {}
        self._activo = False
        self._ciclos = 0
        self._inicio: Optional[datetime] = None
        self._hilo_principal: Optional[threading.Thread] = None

        # Inicializar módulos
        modelo = self.config.get("modelo", "llama3.2")

        self.estados  = GestorEstados()
        self.memoria  = Memoria(self.config.get("db_memoria", "idalia_memoria.db"))
        self.cola     = Cola(self.config.get("db_cola",    "idalia_cola.db"))
        self.decisor  = Decisor(modelo=modelo)
        self.ejecutor = Ejecutor(
            decisor=self.decisor,
            memoria=self.memoria,
            estados=self.estados,
            cola=self.cola,
        )

        # Estadísticas de sesión
        self._stats = {
            "tareas_completadas": 0,
            "tareas_fallidas":    0,
            "ciclos_total":       0,
            "errores_criticos":   0,
        }

        # Suscribir callbacks de la cola
        self.cola.al_completar(self._al_completar_tarea)
        self.cola.al_fallar(self._al_fallar_tarea)

        # Capturar Ctrl+C para apagado limpio
        signal.signal(signal.SIGINT,  self._apagado_limpio)
        signal.signal(signal.SIGTERM, self._apagado_limpio)

        log.info(f"Kernel iniciado | Modelo: {modelo}")

    # ── CICLO PRINCIPAL ────────────────────────────
    def iniciar(self, en_hilo: bool = False):
        """
        Arranca el bucle principal.

        Args:
            en_hilo: Si True, corre en background (no bloquea).
        """
        self._activo = True
        self._inicio = datetime.now()

        # Registrar inicio en memoria
        self.memoria.guardar(
            TipoMemoria.NOTA,
            "ultimo_inicio",
            datetime.now().isoformat(),
            importancia=2
        )

        if en_hilo:
            self._hilo_principal = threading.Thread(
                target=self._bucle, daemon=True, name="IDALIA-Kernel"
            )
            self._hilo_principal.start()
            log.info("Kernel corriendo en hilo background.")
        else:
            self._bucle()

    def _bucle(self):
        """El corazón. Corre hasta que _activo sea False."""
        log.info("Bucle principal iniciado.")

        while self._activo:
            try:
                self._ciclos += 1
                self._stats["ciclos_total"] += 1

                # 1. Evaluar estado del sistema
                tareas_pendientes = self.cola.estado().get("pendientes", 0)
                estado_actual = self.estados.evaluar(tareas_pendientes)

                # 2. Mantenimiento periódico
                if self._ciclos % CICLOS_HASTA_LIMPIEZA == 0:
                    self._mantenimiento()

                # 3. Decidir qué hacer según el estado
                if estado_actual == Estado.PAUSED:
                    time.sleep(1.0)
                    continue

                elif estado_actual == Estado.OVERLOADED:
                    log.warning("Sistema saturado. Reduciendo actividad.")
                    time.sleep(INTERVALO_OVERLOADED_SEG)
                    continue

                elif estado_actual == Estado.ERROR:
                    log.error("Kernel en estado ERROR. Esperando intervención.")
                    time.sleep(5.0)
                    continue

                # 4. Tomar siguiente tarea
                tarea = self.cola.siguiente()

                if tarea is None:
                    # Sin tareas: esperar en idle
                    if self.estados.actual != Estado.IDLE:
                        self.estados.a_idle()
                    time.sleep(INTERVALO_IDLE_SEG)
                    continue

                # 5. Procesar la tarea
                log.info(f"Tomando tarea: [{tarea.id}] {tarea.descripcion[:60]}")
                resultado = self.ejecutor.procesar(tarea)

                # 6. Registrar resultado en la cola
                if resultado.exitoso:
                    self.cola.completar(tarea, resultado.detalle)
                else:
                    self.cola.fallar(tarea, resultado.error)

                # 7. Volver a idle si no hay más tareas
                if not self.cola.hay_trabajo():
                    self.estados.a_idle("Cola vacía")

                time.sleep(INTERVALO_TRABAJO_SEG)

            except KeyboardInterrupt:
                break
            except Exception as e:
                log.error(f"Error crítico en bucle: {e}", exc_info=True)
                self._stats["errores_criticos"] += 1
                self.estados.a_error(str(e))
                time.sleep(3.0)
                # Intentar recuperarse
                self.estados.reanudar()

        log.info("Bucle principal terminado.")

    # ── CONTROL EXTERNO ────────────────────────────
    def pausar(self, razon: str = "Pausado por usuario"):
        """Pausa el procesamiento de tareas."""
        self.estados.a_paused(razon)
        log.info(f"Kernel pausado: {razon}")

    def reanudar(self):
        """Reanuda el procesamiento."""
        self.estados.reanudar()
        log.info("Kernel reanudado.")

    def detener(self):
        """Detiene el kernel de forma limpia."""
        log.info("Deteniendo kernel...")
        self._activo = False
        if self._hilo_principal and self._hilo_principal.is_alive():
            self._hilo_principal.join(timeout=5)

    def agregar_tarea(
        self,
        descripcion: str,
        prioridad: Prioridad = Prioridad.NORMAL,
        fuente: FuenteTarea  = FuenteTarea.USUARIO,
        urgente: bool        = False,
    ):
        """Atajo para agregar una tarea desde fuera del kernel."""
        if urgente:
            return self.cola.agregar_urgente(descripcion, fuente=fuente)
        return self.cola.agregar(descripcion, prioridad=prioridad, fuente=fuente)

    # ── ESTADO Y ESTADÍSTICAS ──────────────────────
    def estado(self) -> dict:
        """Resumen completo del estado actual del kernel."""
        uptime = 0
        if self._inicio:
            uptime = int((datetime.now() - self._inicio).total_seconds())

        return {
            "activo":       self._activo,
            "estado":       str(self.estados),
            "uptime_seg":   uptime,
            "ciclos":       self._ciclos,
            "cola":         self.cola.estado(),
            "stats":        self._stats,
            "snapshot":     str(self.estados.snapshot) if self.estados.snapshot else "N/A",
        }

    # ── MANTENIMIENTO ──────────────────────────────
    def _mantenimiento(self):
        """Tareas de limpieza periódica que IDALIA hace en segundo plano."""
        log.info(f"Mantenimiento en ciclo {self._ciclos}")
        try:
            borradas_cola = self.cola.limpiar_historial(dias=7)
            borradas_mem  = self.memoria.limpiar_triviales(dias=30)
            log.info(
                f"Mantenimiento: {borradas_cola} tareas y "
                f"{borradas_mem} recuerdos eliminados"
            )
        except Exception as e:
            log.warning(f"Error en mantenimiento: {e}")

    # ── CALLBACKS ──────────────────────────────────
    def _al_completar_tarea(self, tarea):
        self._stats["tareas_completadas"] += 1
        log.info(f"✅ Completada: [{tarea.id}] {tarea.descripcion[:40]}")

    def _al_fallar_tarea(self, tarea):
        self._stats["tareas_fallidas"] += 1
        log.warning(f"❌ Fallida: [{tarea.id}] {tarea.descripcion[:40]}")

    # ── APAGADO LIMPIO ─────────────────────────────
    def _apagado_limpio(self, sig, frame):
        print("\n\n🌸 IDALIA apagándose limpiamente...")
        self.memoria.guardar(
            TipoMemoria.NOTA,
            "ultimo_apagado",
            datetime.now().isoformat(),
            importancia=2
        )
        self.detener()
        sys.exit(0)


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA
# ─────────────────────────────────────────────
if __name__ == "__main__":
    from rich.console import Console
    from rich.panel   import Panel
    from rich.table   import Table
    import json

    console = Console()
    console.print(Panel("🌸 IDALIA — Kernel | Prueba de 10 segundos", style="bold magenta"))

    # Cargar config
    try:
        with open("config.json") as f:
            config = json.load(f)
    except FileNotFoundError:
        config = {"modelo": "llama3.2"}

    kernel = Kernel(config)

    # Agregar tareas de prueba
    kernel.agregar_tarea("Toma un screenshot de la pantalla actual")
    kernel.agregar_tarea("Mueve el cursor al centro de la pantalla")
    kernel.agregar_tarea("Abre el Bloc de notas")

    console.print(f"  Tareas en cola: {kernel.cola.estado()['pendientes']}")

    # Correr en hilo por 10 segundos
    kernel.iniciar(en_hilo=True)

    for i in range(10):
        time.sleep(1)
        est = kernel.estado()
        console.print(
            f"  [{i+1:02d}s] {est['estado']} | "
            f"Completadas: {est['stats']['tareas_completadas']} | "
            f"Pendientes: {est['cola']['pendientes']}"
        )

    kernel.detener()

    # Resumen final
    estado_final = kernel.estado()
    console.print("\n[cyan]Resumen de sesión:[/cyan]")
    tabla = Table()
    tabla.add_column("Métrica", style="cyan")
    tabla.add_column("Valor",   style="green")
    for k, v in estado_final["stats"].items():
        tabla.add_row(k, str(v))
    tabla.add_row("uptime", f"{estado_final['uptime_seg']}s")
    tabla.add_row("ciclos", str(estado_final["ciclos"]))
    console.print(tabla)

    console.print("\n[bold green]Kernel OK.[/bold green]")