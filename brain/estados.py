"""
IDALIA — brain/estados.py
=========================
Gestión de estados operativos. IDALIA no siempre trabaja igual,
su comportamiento cambia según la carga del sistema y las tareas activas.

Estados:
  IDLE       → Sin tareas. En espera activa.
  THINKING   → Consultando al modelo, procesando decisión.
  WORKING    → Ejecutando una acción en la PC.
  OVERLOADED → Saturada. Reduce razonamiento, prioriza estabilidad.
  PAUSED     → Pausada manualmente por el usuario.
  ERROR      → Algo salió muy mal. Requiere atención.
"""

import time
import psutil
import threading
import logging
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

log = logging.getLogger("estados")


# ─────────────────────────────────────────────
#  ENUM DE ESTADOS
# ─────────────────────────────────────────────
class Estado(str, Enum):
    IDLE       = "idle"
    THINKING   = "thinking"
    WORKING    = "working"
    OVERLOADED = "overloaded"
    PAUSED     = "paused"
    ERROR      = "error"

# Icono visual por estado
ICONOS = {
    Estado.IDLE:       "💤",
    Estado.THINKING:   "🧠",
    Estado.WORKING:    "⚙️ ",
    Estado.OVERLOADED: "🔴",
    Estado.PAUSED:     "⏸️ ",
    Estado.ERROR:      "💥",
}

# Límites para transición automática
UMBRAL_CPU_OVERLOADED   = 85.0   # % CPU para entrar en overloaded
UMBRAL_RAM_OVERLOADED   = 90.0   # % RAM para entrar en overloaded
UMBRAL_TAREAS_SATURADO  = 10     # Tareas pendientes para overloaded
UMBRAL_CPU_RECUPERACION = 65.0   # % CPU para salir de overloaded


# ─────────────────────────────────────────────
#  SNAPSHOT DEL SISTEMA
# ─────────────────────────────────────────────
@dataclass
class SnapshotSistema:
    cpu_pct: float         = 0.0
    ram_pct: float         = 0.0
    ram_libre_mb: float    = 0.0
    disco_pct: float       = 0.0
    disco_libre_gb: float  = 0.0
    tareas_pendientes: int = 0
    temperatura: float     = 0.0   # Si el hardware lo reporta
    timestamp: str         = field(default_factory=lambda: datetime.now().isoformat())

    @classmethod
    def capturar(cls, tareas_pendientes: int = 0) -> "SnapshotSistema":
        mem   = psutil.virtual_memory()
        disco = psutil.disk_usage("/")
        temp  = 0.0
        try:
            temps = psutil.sensors_temperatures()
            if temps:
                primero = next(iter(temps.values()))
                if primero:
                    temp = primero[0].current
        except Exception:
            pass

        return cls(
            cpu_pct=psutil.cpu_percent(interval=0.3),
            ram_pct=mem.percent,
            ram_libre_mb=mem.available / 1024 / 1024,
            disco_pct=disco.percent,
            disco_libre_gb=disco.free / 1024 / 1024 / 1024,
            tareas_pendientes=tareas_pendientes,
            temperatura=temp,
        )

    def __str__(self) -> str:
        return (
            f"CPU {self.cpu_pct:.1f}% | "
            f"RAM {self.ram_pct:.1f}% ({self.ram_libre_mb:.0f}MB libre) | "
            f"Disco {self.disco_libre_gb:.1f}GB libre | "
            f"Tareas: {self.tareas_pendientes}"
        )


# ─────────────────────────────────────────────
#  GESTOR DE ESTADOS
# ─────────────────────────────────────────────
class GestorEstados:
    """
    Controla en qué estado está IDALIA y gestiona las transiciones.

    El kernel consulta esto en cada ciclo del bucle principal para
    saber cómo debe comportarse.
    """

    def __init__(self):
        self._estado: Estado           = Estado.IDLE
        self._estado_anterior: Estado  = Estado.IDLE
        self._desde: datetime          = datetime.now()
        self._snapshot: Optional[SnapshotSistema] = None
        self._lock = threading.Lock()

        # Historial de transiciones (últimas 50)
        self._historial: list[dict]    = []

        # Callbacks por cambio de estado
        self._callbacks: dict[Estado, list[Callable]] = {e: [] for e in Estado}
        self._callbacks_cualquier: list[Callable]     = []

        log.info("GestorEstados iniciado. Estado inicial: IDLE")

    # ── PROPIEDADES ────────────────────────────────
    @property
    def actual(self) -> Estado:
        return self._estado

    @property
    def anterior(self) -> Estado:
        return self._estado_anterior

    @property
    def tiempo_en_estado(self) -> float:
        """Segundos que lleva en el estado actual."""
        return (datetime.now() - self._desde).total_seconds()

    @property
    def snapshot(self) -> Optional[SnapshotSistema]:
        return self._snapshot

    @property
    def icono(self) -> str:
        return ICONOS.get(self._estado, "❓")

    # ── TRANSICIONES ───────────────────────────────
    def _transicionar(self, nuevo: Estado, razon: str = ""):
        if nuevo == self._estado:
            return

        anterior = self._estado
        with self._lock:
            self._estado_anterior = anterior
            self._estado          = nuevo
            self._desde           = datetime.now()

        entrada = {
            "de":     anterior.value,
            "a":      nuevo.value,
            "razon":  razon,
            "cuando": datetime.now().isoformat(),
        }
        self._historial.append(entrada)
        if len(self._historial) > 50:
            self._historial.pop(0)

        log.info(f"Estado: {anterior.value} → {nuevo.value} | {razon}")

        # Disparar callbacks
        for cb in self._callbacks.get(nuevo, []):
            try: cb(anterior, nuevo)
            except Exception: pass
        for cb in self._callbacks_cualquier:
            try: cb(anterior, nuevo)
            except Exception: pass

    def a_idle(self, razon: str = "Sin tareas pendientes"):
        if self._estado not in (Estado.PAUSED, Estado.ERROR):
            self._transicionar(Estado.IDLE, razon)

    def a_thinking(self, razon: str = "Consultando modelo"):
        if self._estado not in (Estado.PAUSED, Estado.ERROR, Estado.OVERLOADED):
            self._transicionar(Estado.THINKING, razon)

    def a_working(self, razon: str = "Ejecutando acción"):
        if self._estado not in (Estado.PAUSED, Estado.ERROR, Estado.OVERLOADED):
            self._transicionar(Estado.WORKING, razon)

    def a_overloaded(self, razon: str = "Sistema saturado"):
        self._transicionar(Estado.OVERLOADED, razon)

    def a_paused(self, razon: str = "Pausado por usuario"):
        self._transicionar(Estado.PAUSED, razon)

    def a_error(self, razon: str = "Error crítico"):
        self._transicionar(Estado.ERROR, razon)

    def reanudar(self):
        """Sale de PAUSED o ERROR y vuelve a IDLE."""
        if self._estado in (Estado.PAUSED, Estado.ERROR):
            self._transicionar(Estado.IDLE, "Reanudado")

    # ── EVALUACIÓN AUTOMÁTICA ──────────────────────
    def evaluar(self, tareas_pendientes: int = 0) -> Estado:
        """
        Evalúa el estado del sistema y transiciona automáticamente
        si los recursos lo requieren.

        El kernel llama esto en cada ciclo.
        """
        if self._estado in (Estado.PAUSED, Estado.ERROR):
            return self._estado

        snap = SnapshotSistema.capturar(tareas_pendientes)
        self._snapshot = snap

        # ¿Saturado?
        if (snap.cpu_pct > UMBRAL_CPU_OVERLOADED or
                snap.ram_pct > UMBRAL_RAM_OVERLOADED or
                snap.tareas_pendientes > UMBRAL_TAREAS_SATURADO):
            if self._estado != Estado.OVERLOADED:
                self.a_overloaded(
                    f"CPU {snap.cpu_pct:.0f}% | "
                    f"RAM {snap.ram_pct:.0f}% | "
                    f"Tareas: {snap.tareas_pendientes}"
                )
            return self._estado

        # ¿Recuperándose de overloaded?
        if (self._estado == Estado.OVERLOADED and
                snap.cpu_pct < UMBRAL_CPU_RECUPERACION and
                snap.ram_pct < UMBRAL_RAM_OVERLOADED):
            self.a_idle("Sistema recuperado")

        # Si no hay tareas y no está trabajando, volver a idle
        if (self._estado == Estado.WORKING and
                snap.tareas_pendientes == 0 and
                self.tiempo_en_estado > 30):
            self.a_idle("Sin tareas activas")

        return self._estado

    # ── CONSULTAS ──────────────────────────────────
    def puede_trabajar(self) -> bool:
        return self._estado in (Estado.IDLE, Estado.WORKING, Estado.THINKING)

    def puede_pensar(self) -> bool:
        """En OVERLOADED, IDALIA evita consultar al modelo (caro en recursos)."""
        return self._estado not in (Estado.OVERLOADED, Estado.PAUSED, Estado.ERROR)

    def esta_libre(self) -> bool:
        return self._estado == Estado.IDLE

    def historial(self, limite: int = 10) -> list[dict]:
        return self._historial[-limite:]

    def resumen(self) -> dict:
        return {
            "estado":           self._estado.value,
            "icono":            self.icono,
            "tiempo_en_estado": round(self.tiempo_en_estado, 1),
            "puede_trabajar":   self.puede_trabajar(),
            "puede_pensar":     self.puede_pensar(),
            "snapshot":         str(self._snapshot) if self._snapshot else "no medido",
        }

    # ── CALLBACKS ──────────────────────────────────
    def al_entrar_en(self, estado: Estado, fn: Callable):
        """Ejecuta fn(estado_anterior, estado_nuevo) cuando IDALIA entra en ese estado."""
        self._callbacks[estado].append(fn)

    def en_cualquier_cambio(self, fn: Callable):
        """Ejecuta fn en cualquier transición de estado."""
        self._callbacks_cualquier.append(fn)

    def __str__(self) -> str:
        t = self.tiempo_en_estado
        mins = int(t // 60)
        segs = int(t % 60)
        return f"{self.icono} {self._estado.value.upper()} ({mins}m {segs}s)"


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA
# ─────────────────────────────────────────────
if __name__ == "__main__":
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()
    console.print(Panel("🌸 IDALIA — Estados | Prueba", style="bold magenta"))

    gestor = GestorEstados()

    # Suscribir callback de ejemplo
    def al_cambiar(anterior, nuevo):
        console.print(f"  [dim]Callback: {anterior.value} → {nuevo.value}[/dim]")

    gestor.en_cualquier_cambio(al_cambiar)

    # Simular ciclo de vida
    pasos = [
        ("Esperando tareas...",          lambda: gestor.a_idle()),
        ("Nueva tarea recibida",         lambda: gestor.a_thinking("Analizando tarea")),
        ("Acción decidida, ejecutando",  lambda: gestor.a_working("Abriendo navegador")),
        ("Tarea completada",             lambda: gestor.a_idle("Tarea terminada")),
        ("CPU al 90%, saturando...",     lambda: gestor.a_overloaded("CPU 90%")),
        ("CPU bajó, recuperando",        lambda: gestor.a_idle("Sistema recuperado")),
        ("Usuario pausó",                lambda: gestor.a_paused("Ctrl+P")),
        ("Usuario reanudó",              lambda: gestor.reanudar()),
    ]

    for desc, accion in pasos:
        console.print(f"\n[cyan]→ {desc}[/cyan]")
        accion()
        time.sleep(0.2)
        console.print(f"  Estado: {gestor}")

    # Snapshot del sistema real
    console.print("\n[cyan]Snapshot del sistema:[/cyan]")
    snap = SnapshotSistema.capturar()
    console.print(f"  {snap}")

    # Resumen
    console.print("\n[cyan]Resumen final:[/cyan]")
    resumen = gestor.resumen()
    tabla = Table()
    tabla.add_column("Clave",  style="cyan")
    tabla.add_column("Valor",  style="green")
    for k, v in resumen.items():
        tabla.add_row(k, str(v))
    console.print(tabla)

    console.print("\n[bold green]Estados OK.[/bold green]")