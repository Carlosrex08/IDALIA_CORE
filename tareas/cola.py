"""
IDALIA — tareas/cola.py
========================
Sistema de cola de tareas. IDALIA no trabaja sobre demanda directa,
trabaja sobre una cola ordenada, priorizada y persistente.

Funciona como una bandeja de entrada inteligente:
- Las tareas entran, se validan, se priorizan y se encolan.
- El núcleo las consume una a una (o en paralelo si se configura).
- Todo queda registrado en SQLite para no perder nada entre sesiones.

No requiere servidor externo. Vive en la PC de IDALIA.
"""

import sqlite3
import json
import uuid
import time
import threading
import logging
from datetime import datetime
from enum import Enum
from typing import Optional, Callable
from dataclasses import dataclass, field, asdict

# ─────────────────────────────────────────────
#  LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    filename="idalia_cola.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("cola")


# ─────────────────────────────────────────────
#  CONSTANTES
# ─────────────────────────────────────────────
DB_COLA = "idalia_cola.db"

MAX_TAREAS_SIMULTANEAS = 1      # IDALIA trabaja de una en una por defecto
MAX_COLA               = 50     # Límite de tareas pendientes antes de rechazar
TIEMPO_REINTENTO_SEG   = 30     # Espera antes de reintentar una tarea fallida
MAX_REINTENTOS_TAREA   = 3      # Veces que se reintenta antes de marcar como fallida


# ─────────────────────────────────────────────
#  ENUMS
# ─────────────────────────────────────────────
class Prioridad(int, Enum):
    CRITICA  = 1   # Se ejecuta antes que todo
    ALTA     = 2
    NORMAL   = 3   # Default
    BAJA     = 4
    MINIMA   = 5   # Solo si no hay nada más importante


class EstadoTarea(str, Enum):
    PENDIENTE  = "pendiente"   # En cola, esperando
    EN_PROCESO = "en_proceso"  # Siendo ejecutada ahora
    COMPLETADA = "completada"  # Terminó bien
    FALLIDA    = "fallida"     # Falló y agotó reintentos
    CANCELADA  = "cancelada"   # Cancelada manualmente
    EN_ESPERA  = "en_espera"   # Pausada, esperando confirmación


class FuenteTarea(str, Enum):
    USUARIO    = "usuario"     # El usuario la pidió directamente
    SISTEMA    = "sistema"     # El sistema la generó (ej: mantenimiento)
    IA_INTERNA = "ia_interna"  # IDALIA la generó para sí misma
    WEB        = "web"         # Llegó desde la página web (clientes)
    SCHEDULER  = "scheduler"   # Programada por horario


# ─────────────────────────────────────────────
#  ESTRUCTURA DE TAREA
# ─────────────────────────────────────────────
@dataclass
class Tarea:
    descripcion: str
    prioridad: Prioridad         = Prioridad.NORMAL
    fuente: FuenteTarea          = FuenteTarea.USUARIO
    id: str                      = field(default_factory=lambda: str(uuid.uuid4())[:8])
    estado: EstadoTarea          = EstadoTarea.PENDIENTE
    metadatos: dict              = field(default_factory=dict)
    creada_en: str               = field(default_factory=lambda: datetime.now().isoformat())
    iniciada_en: Optional[str]   = None
    completada_en: Optional[str] = None
    intentos: int                = 0
    resultado: str               = ""
    error: str                   = ""
    requiere_confirmacion: bool  = False
    cliente_id: Optional[str]    = None   # Para tareas de clientes externos

    def a_dict(self) -> dict:
        d = asdict(self)
        d["prioridad"] = self.prioridad.value
        d["estado"]    = self.estado.value
        d["fuente"]    = self.fuente.value
        d["metadatos"] = json.dumps(self.metadatos)
        return d

    @classmethod
    def desde_dict(cls, d: dict) -> "Tarea":
        d = dict(d)
        d["prioridad"] = Prioridad(d["prioridad"])
        d["estado"]    = EstadoTarea(d["estado"])
        d["fuente"]    = FuenteTarea(d["fuente"])
        d["metadatos"] = json.loads(d.get("metadatos", "{}"))
        return cls(**d)

    def __str__(self) -> str:
        iconos = {
            EstadoTarea.PENDIENTE:  "⏳",
            EstadoTarea.EN_PROCESO: "⚙️ ",
            EstadoTarea.COMPLETADA: "✅",
            EstadoTarea.FALLIDA:    "❌",
            EstadoTarea.CANCELADA:  "🚫",
            EstadoTarea.EN_ESPERA:  "⚠️ ",
        }
        icono = iconos.get(self.estado, "?")
        prio  = f"P{self.prioridad.value}"
        desc  = self.descripcion[:55] + "..." if len(self.descripcion) > 55 else self.descripcion
        return f"{icono} [{self.id}] {prio} | {self.fuente.value:10} | {desc}"


# ─────────────────────────────────────────────
#  BASE DE DATOS
# ─────────────────────────────────────────────
class ColaBD:
    """Capa de persistencia SQLite para la cola de tareas."""

    def __init__(self, ruta_db: str = DB_COLA):
        self.ruta = ruta_db
        self._init_tabla()

    def _conectar(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.ruta, check_same_thread=False)
        con.row_factory = sqlite3.Row
        return con

    def _init_tabla(self):
        with self._conectar() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS tareas (
                    id                  TEXT PRIMARY KEY,
                    descripcion         TEXT NOT NULL,
                    prioridad           INTEGER NOT NULL DEFAULT 3,
                    fuente              TEXT NOT NULL DEFAULT 'usuario',
                    estado              TEXT NOT NULL DEFAULT 'pendiente',
                    metadatos           TEXT DEFAULT '{}',
                    creada_en           TEXT,
                    iniciada_en         TEXT,
                    completada_en       TEXT,
                    intentos            INTEGER DEFAULT 0,
                    resultado           TEXT DEFAULT '',
                    error               TEXT DEFAULT '',
                    requiere_confirmacion INTEGER DEFAULT 0,
                    cliente_id          TEXT
                )
            """)
            con.execute("CREATE INDEX IF NOT EXISTS idx_estado    ON tareas(estado)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_prioridad ON tareas(prioridad)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_creada    ON tareas(creada_en)")
        log.info(f"Base de datos inicializada: {self.ruta}")

    def insertar(self, tarea: Tarea) -> bool:
        try:
            d = tarea.a_dict()
            with self._conectar() as con:
                con.execute("""
                    INSERT INTO tareas
                    (id, descripcion, prioridad, fuente, estado, metadatos,
                     creada_en, iniciada_en, completada_en, intentos,
                     resultado, error, requiere_confirmacion, cliente_id)
                    VALUES
                    (:id, :descripcion, :prioridad, :fuente, :estado, :metadatos,
                     :creada_en, :iniciada_en, :completada_en, :intentos,
                     :resultado, :error, :requiere_confirmacion, :cliente_id)
                """, d)
            log.info(f"Tarea insertada: {tarea.id}")
            return True
        except sqlite3.IntegrityError:
            log.warning(f"Tarea duplicada: {tarea.id}")
            return False
        except Exception as e:
            log.error(f"Error insertando tarea: {e}")
            return False

    def actualizar(self, tarea: Tarea):
        d = tarea.a_dict()
        with self._conectar() as con:
            con.execute("""
                UPDATE tareas SET
                    estado=:estado, intentos=:intentos, resultado=:resultado,
                    error=:error, iniciada_en=:iniciada_en,
                    completada_en=:completada_en
                WHERE id=:id
            """, d)

    def siguiente_pendiente(self) -> Optional[Tarea]:
        """Devuelve la próxima tarea a ejecutar (mayor prioridad + más antigua)."""
        with self._conectar() as con:
            row = con.execute("""
                SELECT * FROM tareas
                WHERE estado = 'pendiente'
                ORDER BY prioridad ASC, creada_en ASC
                LIMIT 1
            """).fetchone()
        return Tarea.desde_dict(dict(row)) if row else None

    def contar_por_estado(self) -> dict:
        with self._conectar() as con:
            rows = con.execute("""
                SELECT estado, COUNT(*) as total
                FROM tareas GROUP BY estado
            """).fetchall()
        return {row["estado"]: row["total"] for row in rows}

    def listar(
        self,
        estado: Optional[str] = None,
        limite: int = 20,
        offset: int = 0
    ) -> list[Tarea]:
        with self._conectar() as con:
            if estado:
                rows = con.execute(
                    "SELECT * FROM tareas WHERE estado=? ORDER BY prioridad, creada_en LIMIT ? OFFSET ?",
                    (estado, limite, offset)
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM tareas ORDER BY prioridad, creada_en LIMIT ? OFFSET ?",
                    (limite, offset)
                ).fetchall()
        return [Tarea.desde_dict(dict(r)) for r in rows]

    def obtener(self, tarea_id: str) -> Optional[Tarea]:
        with self._conectar() as con:
            row = con.execute(
                "SELECT * FROM tareas WHERE id=?", (tarea_id,)
            ).fetchone()
        return Tarea.desde_dict(dict(row)) if row else None

    def tareas_para_reintentar(self) -> list[Tarea]:
        """Tareas fallidas que todavía tienen reintentos disponibles."""
        with self._conectar() as con:
            rows = con.execute("""
                SELECT * FROM tareas
                WHERE estado = 'fallida' AND intentos < ?
                ORDER BY prioridad ASC
            """, (MAX_REINTENTOS_TAREA,)).fetchall()
        return [Tarea.desde_dict(dict(r)) for r in rows]

    def limpiar_completadas(self, dias: int = 7) -> int:
        """Borra tareas completadas más viejas de N días."""
        limite = datetime.now().replace(
            day=datetime.now().day - dias
        ).isoformat()
        with self._conectar() as con:
            cursor = con.execute(
                "DELETE FROM tareas WHERE estado='completada' AND completada_en < ?",
                (limite,)
            )
        return cursor.rowcount

    def cancelar_en_proceso(self):
        """Al arrancar, pasa tareas 'en_proceso' a 'pendiente' (crash recovery)."""
        with self._conectar() as con:
            con.execute("""
                UPDATE tareas SET estado='pendiente'
                WHERE estado='en_proceso'
            """)
        log.info("Crash recovery: tareas 'en_proceso' regresadas a 'pendiente'")


# ─────────────────────────────────────────────
#  COLA PRINCIPAL
# ─────────────────────────────────────────────
class Cola:
    """
    Gestiona el ciclo de vida completo de las tareas de IDALIA.

    - Recibe tareas de cualquier fuente.
    - Las valida, prioriza y persiste.
    - Expone la siguiente tarea a ejecutar al núcleo (kernel.py).
    - Registra resultados y errores.
    - Maneja reintentos automáticos.
    """

    def __init__(self, db: str = DB_COLA):
        self.bd = ColaBD(db)
        self._lock = threading.Lock()
        self._callbacks_nueva: list[Callable] = []
        self._callbacks_completada: list[Callable] = []
        self._callbacks_fallida: list[Callable] = []

        # Recuperar estado ante posible crash previo
        self.bd.cancelar_en_proceso()
        log.info("Cola iniciada.")

    # ── AGREGAR TAREAS ─────────────────────────────
    def agregar(
        self,
        descripcion: str,
        prioridad: Prioridad = Prioridad.NORMAL,
        fuente: FuenteTarea = FuenteTarea.USUARIO,
        metadatos: dict = None,
        requiere_confirmacion: bool = False,
        cliente_id: str = None,
    ) -> Optional[Tarea]:
        """
        Agrega una nueva tarea a la cola.

        Returns:
            La Tarea creada, o None si la cola está llena.
        """
        with self._lock:
            conteos = self.bd.contar_por_estado()
            pendientes = conteos.get("pendiente", 0) + conteos.get("en_proceso", 0)

            if pendientes >= MAX_COLA:
                log.warning(f"Cola llena ({pendientes}/{MAX_COLA}). Tarea rechazada: '{descripcion[:50]}'")
                return None

            tarea = Tarea(
                descripcion=descripcion,
                prioridad=prioridad,
                fuente=fuente,
                metadatos=metadatos or {},
                requiere_confirmacion=requiere_confirmacion,
                cliente_id=cliente_id,
            )
            self.bd.insertar(tarea)
            log.info(f"Tarea agregada: [{tarea.id}] '{descripcion[:60]}'")

            # Notificar a suscriptores
            for cb in self._callbacks_nueva:
                try:
                    cb(tarea)
                except Exception:
                    pass

            return tarea

    def agregar_urgente(self, descripcion: str, **kwargs) -> Optional[Tarea]:
        """Atajo para agregar con prioridad CRÍTICA."""
        return self.agregar(descripcion, prioridad=Prioridad.CRITICA, **kwargs)

    def agregar_lote(self, descripciones: list[str], **kwargs) -> list[Tarea]:
        """Agrega múltiples tareas de una vez."""
        tareas = []
        for desc in descripciones:
            t = self.agregar(desc, **kwargs)
            if t:
                tareas.append(t)
        return tareas

    # ── CONSUMIR TAREAS ────────────────────────────
    def siguiente(self) -> Optional[Tarea]:
        """
        Devuelve la próxima tarea a ejecutar y la marca como EN_PROCESO.
        El kernel llama esto en su bucle principal.
        """
        with self._lock:
            tarea = self.bd.siguiente_pendiente()
            if tarea:
                tarea.estado     = EstadoTarea.EN_PROCESO
                tarea.iniciada_en = datetime.now().isoformat()
                tarea.intentos  += 1
                self.bd.actualizar(tarea)
                log.info(f"Tarea iniciada: [{tarea.id}] intento {tarea.intentos}")
            return tarea

    def completar(self, tarea: Tarea, resultado: str = "") -> Tarea:
        """Marca una tarea como completada exitosamente."""
        tarea.estado        = EstadoTarea.COMPLETADA
        tarea.completada_en = datetime.now().isoformat()
        tarea.resultado     = resultado
        tarea.error         = ""
        self.bd.actualizar(tarea)
        log.info(f"Tarea completada: [{tarea.id}]")

        for cb in self._callbacks_completada:
            try:
                cb(tarea)
            except Exception:
                pass
        return tarea

    def fallar(self, tarea: Tarea, error: str = "") -> Tarea:
        """
        Registra un fallo. Si quedan reintentos, vuelve a PENDIENTE.
        Si agotó reintentos, queda como FALLIDA.
        """
        tarea.error = error

        if tarea.intentos < MAX_REINTENTOS_TAREA:
            tarea.estado = EstadoTarea.PENDIENTE
            log.warning(f"Tarea fallida, reintento {tarea.intentos}/{MAX_REINTENTOS_TAREA}: [{tarea.id}]")
        else:
            tarea.estado        = EstadoTarea.FALLIDA
            tarea.completada_en = datetime.now().isoformat()
            log.error(f"Tarea definitivamente fallida: [{tarea.id}] — {error[:100]}")

            for cb in self._callbacks_fallida:
                try:
                    cb(tarea)
                except Exception:
                    pass

        self.bd.actualizar(tarea)
        return tarea

    def cancelar(self, tarea_id: str) -> bool:
        """Cancela una tarea pendiente o en espera."""
        tarea = self.bd.obtener(tarea_id)
        if not tarea:
            return False
        if tarea.estado not in (EstadoTarea.PENDIENTE, EstadoTarea.EN_ESPERA):
            log.warning(f"No se puede cancelar tarea en estado '{tarea.estado}': [{tarea_id}]")
            return False
        tarea.estado        = EstadoTarea.CANCELADA
        tarea.completada_en = datetime.now().isoformat()
        self.bd.actualizar(tarea)
        log.info(f"Tarea cancelada: [{tarea_id}]")
        return True

    def poner_en_espera(self, tarea_id: str) -> bool:
        """Pausa una tarea hasta que el usuario confirme."""
        tarea = self.bd.obtener(tarea_id)
        if tarea and tarea.estado == EstadoTarea.PENDIENTE:
            tarea.estado = EstadoTarea.EN_ESPERA
            self.bd.actualizar(tarea)
            return True
        return False

    def reanudar(self, tarea_id: str) -> bool:
        """Reanuda una tarea que estaba en espera."""
        tarea = self.bd.obtener(tarea_id)
        if tarea and tarea.estado == EstadoTarea.EN_ESPERA:
            tarea.estado = EstadoTarea.PENDIENTE
            self.bd.actualizar(tarea)
            return True
        return False

    # ── CONSULTAS ──────────────────────────────────
    def estado(self) -> dict:
        """Resumen rápido del estado de la cola."""
        conteos = self.bd.contar_por_estado()
        total   = sum(conteos.values())
        return {
            "total":      total,
            "pendientes": conteos.get("pendiente", 0),
            "en_proceso": conteos.get("en_proceso", 0),
            "completadas":conteos.get("completada", 0),
            "fallidas":   conteos.get("fallida", 0),
            "canceladas": conteos.get("cancelada", 0),
            "en_espera":  conteos.get("en_espera", 0),
            "saturada":   conteos.get("pendiente", 0) >= MAX_COLA * 0.8,
        }

    def listar(self, estado: str = None, limite: int = 20) -> list[Tarea]:
        return self.bd.listar(estado=estado, limite=limite)

    def obtener(self, tarea_id: str) -> Optional[Tarea]:
        return self.bd.obtener(tarea_id)

    def hay_trabajo(self) -> bool:
        """True si hay tareas pendientes esperando ejecutarse."""
        return self.bd.siguiente_pendiente() is not None

    def esta_saturada(self) -> bool:
        conteos = self.bd.contar_por_estado()
        return conteos.get("pendiente", 0) >= MAX_COLA * 0.8

    # ── CALLBACKS (suscriptores) ───────────────────
    def al_agregar(self, fn: Callable):
        """Suscribe una función que se llama cuando se agrega una tarea."""
        self._callbacks_nueva.append(fn)

    def al_completar(self, fn: Callable):
        """Suscribe una función que se llama cuando una tarea termina bien."""
        self._callbacks_completada.append(fn)

    def al_fallar(self, fn: Callable):
        """Suscribe una función que se llama cuando una tarea falla definitivamente."""
        self._callbacks_fallida.append(fn)

    # ── MANTENIMIENTO ──────────────────────────────
    def limpiar_historial(self, dias: int = 7) -> int:
        """Borra tareas completadas antiguas para no llenar la BD."""
        borradas = self.bd.limpiar_completadas(dias)
        log.info(f"Limpieza: {borradas} tareas eliminadas (>{dias} días)")
        return borradas


# ─────────────────────────────────────────────
#  HILO MONITOR (opcional, para debug en vivo)
# ─────────────────────────────────────────────
class MonitorCola(threading.Thread):
    """
    Hilo que imprime el estado de la cola cada N segundos.
    Útil durante desarrollo para ver qué está pasando.
    No se usa en producción.
    """

    def __init__(self, cola: Cola, intervalo: int = 5):
        super().__init__(daemon=True)
        self.cola      = cola
        self.intervalo = intervalo
        self._activo   = True

    def run(self):
        from rich.console import Console
        from rich.table import Table
        console = Console()

        while self._activo:
            estado = self.cola.estado()
            tabla  = Table(title="📋 Estado de la Cola", show_header=True)
            tabla.add_column("Métrica",   style="cyan")
            tabla.add_column("Valor",     style="green")

            for k, v in estado.items():
                color = "red" if k == "saturada" and v else "green"
                tabla.add_row(k, f"[{color}]{v}[/{color}]")

            console.print(tabla)
            time.sleep(self.intervalo)

    def detener(self):
        self._activo = False


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA (ejecutar directo)
# ─────────────────────────────────────────────
if __name__ == "__main__":
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()
    console.print(Panel("🌸 IDALIA — Cola de Tareas | Prueba", style="bold magenta"))

    cola = Cola(db="test_cola.db")

    # ── 1. Agregar tareas de distintas fuentes y prioridades
    console.print("\n[cyan]1. Agregando tareas...[/cyan]")
    tareas_prueba = [
        ("Buscar información sobre Python asyncio",  Prioridad.NORMAL, FuenteTarea.USUARIO),
        ("Auditar 10,000 facturas del cliente BA456", Prioridad.ALTA,   FuenteTarea.WEB),
        ("Hacer limpieza de archivos temporales",    Prioridad.BAJA,    FuenteTarea.SISTEMA),
        ("URGENTE: El servidor está caído",          Prioridad.CRITICA, FuenteTarea.SISTEMA),
        ("Preparar resumen ejecutivo mensual",       Prioridad.NORMAL,  FuenteTarea.WEB),
    ]

    creadas = []
    for desc, prio, fuente in tareas_prueba:
        t = cola.agregar(desc, prioridad=prio, fuente=fuente)
        if t:
            console.print(f"  {t}")
            creadas.append(t)

    # ── 2. Ver estado de la cola
    console.print("\n[cyan]2. Estado de la cola:[/cyan]")
    estado = cola.estado()
    for k, v in estado.items():
        console.print(f"  {k}: {v}")

    # ── 3. Simular el kernel consumiendo tareas
    console.print("\n[cyan]3. Simulando ejecución (el kernel consumiría así):[/cyan]")
    for _ in range(3):
        tarea = cola.siguiente()
        if tarea:
            console.print(f"  ▶ Ejecutando: {tarea}")
            time.sleep(0.3)  # Simula trabajo
            # Simular éxito en la primera, fallo en la segunda
            if tarea.intentos == 1 and tarea.prioridad == Prioridad.ALTA:
                cola.fallar(tarea, error="Formato de archivo no compatible")
                console.print(f"  ✗ Falló (reintentará): [{tarea.id}]")
            else:
                cola.completar(tarea, resultado="Tarea procesada correctamente")
                console.print(f"  ✓ Completada: [{tarea.id}]")

    # ── 4. Estado final
    console.print("\n[cyan]4. Estado final:[/cyan]")
    tabla = Table(title="Resumen", show_header=True)
    tabla.add_column("Estado",  style="cyan")
    tabla.add_column("Tareas",  style="white")
    for t in cola.listar(limite=10):
        tabla.add_row(t.estado.value, str(t))
    console.print(tabla)

    # Limpieza del archivo de prueba
    import os
    try:
        os.remove("test_cola.db")
    except Exception:
        pass

    console.print("\n[bold green]Cola OK. IDALIA lista para trabajar.[/bold green]")