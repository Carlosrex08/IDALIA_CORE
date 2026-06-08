"""
IDALIA — brain/memoria.py
=========================
Memoria persistente. IDALIA recuerda entre sesiones:
- Qué tareas hizo y cómo le fue.
- Qué aprendió del entorno (apps, rutas, preferencias).
- Conversaciones y contexto del usuario.
- Sus propias notas operativas.

Usa SQLite para no depender de nada externo.
"""

import sqlite3
import json
import logging
from datetime import datetime
from typing import Any, Optional
from dataclasses import dataclass

log = logging.getLogger("memoria")

DB_MEMORIA = "idalia_memoria.db"


# ─────────────────────────────────────────────
#  TIPOS DE RECUERDO
# ─────────────────────────────────────────────
class TipoMemoria:
    TAREA        = "tarea"          # Resultado de una tarea ejecutada
    ENTORNO      = "entorno"        # Info aprendida del sistema (rutas, apps)
    PREFERENCIA  = "preferencia"    # Gustos/hábitos del usuario
    CONVERSACION = "conversacion"   # Fragmento de diálogo importante
    ERROR        = "error"          # Error ocurrido y cómo se resolvió
    APRENDIZAJE  = "aprendizaje"    # Skill o dato nuevo que IDALIA aprendió
    NOTA         = "nota"           # Nota libre de IDALIA para sí misma
    USUARIO      = "usuario"        # Datos sobre el usuario


# ─────────────────────────────────────────────
#  ESTRUCTURA DE RECUERDO
# ─────────────────────────────────────────────
@dataclass
class Recuerdo:
    tipo: str
    clave: str
    valor: Any
    importancia: int  = 3     # 1=crítico, 5=trivial
    fecha: str        = ""
    id: Optional[int] = None

    def __post_init__(self):
        if not self.fecha:
            self.fecha = datetime.now().isoformat()

    def __str__(self) -> str:
        val = str(self.valor)[:60]
        return f"[{self.tipo}] {self.clave}: {val} (imp:{self.importancia})"


# ─────────────────────────────────────────────
#  CLASE PRINCIPAL
# ─────────────────────────────────────────────
class Memoria:
    """
    Memoria de largo plazo de IDALIA.
    Persiste en SQLite. Sobrevive reinicios.
    """

    def __init__(self, ruta: str = DB_MEMORIA):
        self.ruta = ruta
        self._init()
        log.info(f"Memoria iniciada: {ruta}")

    def _conectar(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.ruta, check_same_thread=False)
        con.row_factory = sqlite3.Row
        return con

    def _init(self):
        with self._conectar() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS memoria (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    tipo        TEXT NOT NULL,
                    clave       TEXT NOT NULL,
                    valor       TEXT NOT NULL,
                    importancia INTEGER DEFAULT 3,
                    fecha       TEXT NOT NULL
                )
            """)
            con.execute("CREATE INDEX IF NOT EXISTS idx_tipo_clave ON memoria(tipo, clave)")
            con.execute("CREATE INDEX IF NOT EXISTS idx_importancia ON memoria(importancia)")

    # ── ESCRITURA ──────────────────────────────────
    def guardar(
        self,
        tipo: str,
        clave: str,
        valor: Any,
        importancia: int = 3
    ) -> Recuerdo:
        """
        Guarda o actualiza un recuerdo.
        Si ya existe (mismo tipo+clave), actualiza el valor.
        """
        valor_json = json.dumps(valor, ensure_ascii=False)
        fecha      = datetime.now().isoformat()

        with self._conectar() as con:
            existente = con.execute(
                "SELECT id FROM memoria WHERE tipo=? AND clave=?",
                (tipo, clave)
            ).fetchone()

            if existente:
                con.execute(
                    "UPDATE memoria SET valor=?, importancia=?, fecha=? WHERE tipo=? AND clave=?",
                    (valor_json, importancia, fecha, tipo, clave)
                )
                rec_id = existente["id"]
            else:
                cur = con.execute(
                    "INSERT INTO memoria (tipo, clave, valor, importancia, fecha) VALUES (?,?,?,?,?)",
                    (tipo, clave, valor_json, importancia, fecha)
                )
                rec_id = cur.lastrowid

        recuerdo = Recuerdo(tipo, clave, valor, importancia, fecha, rec_id)
        log.info(f"Guardado: {recuerdo}")
        return recuerdo

    def anotar(self, nota: str, importancia: int = 3) -> Recuerdo:
        """Guarda una nota libre de IDALIA para sí misma."""
        clave = f"nota_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        return self.guardar(TipoMemoria.NOTA, clave, nota, importancia)

    def aprender(self, que: str, como: str, importancia: int = 2) -> Recuerdo:
        """Registra algo que IDALIA aprendió a hacer."""
        return self.guardar(TipoMemoria.APRENDIZAJE, que, como, importancia)

    def recordar_entorno(self, clave: str, valor: Any) -> Recuerdo:
        """Guarda info del entorno: rutas, resolución, apps instaladas, etc."""
        return self.guardar(TipoMemoria.ENTORNO, clave, valor, importancia=2)

    def recordar_error(self, contexto: str, error: str, solucion: str = "") -> Recuerdo:
        """Registra un error y cómo se resolvió, para no repetirlo."""
        valor = {"error": error, "solucion": solucion, "contexto": contexto}
        return self.guardar(TipoMemoria.ERROR, contexto, valor, importancia=2)

    def recordar_preferencia(self, clave: str, valor: Any) -> Recuerdo:
        """Guarda preferencias del usuario."""
        return self.guardar(TipoMemoria.PREFERENCIA, clave, valor, importancia=2)

    # ── LECTURA ────────────────────────────────────
    def recuperar(self, tipo: str, clave: str) -> Optional[Any]:
        """Busca el valor más reciente de tipo+clave."""
        with self._conectar() as con:
            row = con.execute(
                "SELECT valor FROM memoria WHERE tipo=? AND clave=? ORDER BY fecha DESC LIMIT 1",
                (tipo, clave)
            ).fetchone()
        if row:
            return json.loads(row["valor"])
        return None

    def buscar(self, tipo: str = None, texto: str = None, limite: int = 20) -> list[Recuerdo]:
        """Busca recuerdos por tipo y/o texto en clave/valor."""
        with self._conectar() as con:
            if tipo and texto:
                rows = con.execute(
                    "SELECT * FROM memoria WHERE tipo=? AND (clave LIKE ? OR valor LIKE ?) "
                    "ORDER BY importancia ASC, fecha DESC LIMIT ?",
                    (tipo, f"%{texto}%", f"%{texto}%", limite)
                ).fetchall()
            elif tipo:
                rows = con.execute(
                    "SELECT * FROM memoria WHERE tipo=? ORDER BY importancia ASC, fecha DESC LIMIT ?",
                    (tipo, limite)
                ).fetchall()
            elif texto:
                rows = con.execute(
                    "SELECT * FROM memoria WHERE clave LIKE ? OR valor LIKE ? "
                    "ORDER BY importancia ASC, fecha DESC LIMIT ?",
                    (f"%{texto}%", f"%{texto}%", limite)
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM memoria ORDER BY importancia ASC, fecha DESC LIMIT ?",
                    (limite,)
                ).fetchall()

        return [
            Recuerdo(
                tipo=r["tipo"],
                clave=r["clave"],
                valor=json.loads(r["valor"]),
                importancia=r["importancia"],
                fecha=r["fecha"],
                id=r["id"]
            ) for r in rows
        ]

    def recuerdos_criticos(self) -> list[Recuerdo]:
        """Devuelve recuerdos de importancia 1 y 2 (los que IDALIA nunca debe olvidar)."""
        return self.buscar(limite=50)  # ya están ordenados por importancia

    def contexto_para_decisor(self, limite: int = 10) -> str:
        """
        Arma un bloque de texto con los recuerdos más relevantes
        para enviárselo al Decisor como contexto.
        """
        criticos = self.buscar(tipo=TipoMemoria.ENTORNO,       limite=5)
        prefs    = self.buscar(tipo=TipoMemoria.PREFERENCIA,   limite=3)
        aprend   = self.buscar(tipo=TipoMemoria.APRENDIZAJE,   limite=5)
        errores  = self.buscar(tipo=TipoMemoria.ERROR,         limite=3)

        partes = []
        if criticos:
            partes.append("ENTORNO: " + " | ".join(
                f"{r.clave}={r.valor}" for r in criticos
            ))
        if prefs:
            partes.append("PREFERENCIAS: " + " | ".join(
                f"{r.clave}={r.valor}" for r in prefs
            ))
        if aprend:
            partes.append("APRENDIZAJES: " + " | ".join(
                f"{r.clave}" for r in aprend
            ))
        if errores:
            partes.append("ERRORES PREVIOS: " + " | ".join(
                f"{r.clave}" for r in errores
            ))
        return "\n".join(partes) if partes else "Sin contexto previo"

    # ── BORRADO ────────────────────────────────────
    def olvidar(self, tipo: str, clave: str) -> bool:
        """Elimina un recuerdo específico."""
        with self._conectar() as con:
            cur = con.execute("DELETE FROM memoria WHERE tipo=? AND clave=?", (tipo, clave))
        borrado = cur.rowcount > 0
        if borrado:
            log.info(f"Olvidado: [{tipo}] {clave}")
        return borrado

    def limpiar_triviales(self, dias: int = 30) -> int:
        """Elimina recuerdos de baja importancia más viejos de N días."""
        limite_fecha = datetime.now().strftime(f"%Y-%m-%d")
        with self._conectar() as con:
            cur = con.execute(
                "DELETE FROM memoria WHERE importancia >= 4 AND fecha < ?",
                (limite_fecha,)
            )
        log.info(f"Limpieza: {cur.rowcount} recuerdos triviales eliminados")
        return cur.rowcount

    # ── ESTADÍSTICAS ───────────────────────────────
    def estadisticas(self) -> dict:
        with self._conectar() as con:
            total = con.execute("SELECT COUNT(*) as n FROM memoria").fetchone()["n"]
            por_tipo = con.execute(
                "SELECT tipo, COUNT(*) as n FROM memoria GROUP BY tipo ORDER BY n DESC"
            ).fetchall()
        return {
            "total": total,
            "por_tipo": {r["tipo"]: r["n"] for r in por_tipo}
        }


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA
# ─────────────────────────────────────────────
if __name__ == "__main__":
    import os
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()
    console.print(Panel("🌸 IDALIA — Memoria | Prueba", style="bold magenta"))

    mem = Memoria("test_memoria.db")

    # Guardar distintos tipos de recuerdos
    mem.recordar_entorno("resolucion_pantalla", "1920x1080")
    mem.recordar_entorno("carpeta_workspace",   "C:/IDALIA_CORE/workspace")
    mem.recordar_entorno("apps_instaladas",     ["chrome", "vscode", "notepad"])
    mem.recordar_preferencia("idioma",          "español")
    mem.recordar_preferencia("velocidad_mouse", "normal")
    mem.aprender("abrir_chrome", "pyautogui + ruta: C:/Program Files/Google/Chrome/chrome.exe")
    mem.recordar_error("excel_congelado", "Excel se congela con >10k filas", "cerrar y reabrir")
    mem.anotar("El usuario prefiere que IDALIA no hable mientras trabaja")

    # Recuperar
    console.print("\n[cyan]Recuperando entorno:[/cyan]")
    console.print(f"  Resolución: {mem.recuperar(TipoMemoria.ENTORNO, 'resolucion_pantalla')}")
    console.print(f"  Workspace:  {mem.recuperar(TipoMemoria.ENTORNO, 'carpeta_workspace')}")

    # Contexto para el decisor
    console.print("\n[cyan]Contexto para el Decisor:[/cyan]")
    console.print(mem.contexto_para_decisor())

    # Estadísticas
    console.print("\n[cyan]Estadísticas:[/cyan]")
    stats = mem.estadisticas()
    tabla = Table()
    tabla.add_column("Tipo",  style="cyan")
    tabla.add_column("Total", style="green")
    for tipo, n in stats["por_tipo"].items():
        tabla.add_row(tipo, str(n))
    console.print(tabla)
    console.print(f"  Total recuerdos: {stats['total']}")

    os.remove("test_memoria.db")
    console.print("\n[bold green]Memoria OK.[/bold green]")