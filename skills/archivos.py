"""
skills/archivos.py
IDALIA - Módulo de gestión de archivos: crear, leer, editar, mover, eliminar, buscar.
"""

import os
import shutil
import json
import re
from pathlib import Path
from datetime import datetime
from typing import Optional, Union


# ─────────────────────────────────────────────
# Configuración
# ─────────────────────────────────────────────
WORKSPACE = Path("workspace")
WORKSPACE.mkdir(exist_ok=True)

EXTENSIONES_TEXTO = {
    ".txt", ".md", ".py", ".js", ".ts", ".html", ".css", ".json",
    ".xml", ".yaml", ".yml", ".csv", ".ini", ".cfg", ".log",
    ".sh", ".bat", ".env", ".toml"
}


# ─────────────────────────────────────────────
# Clase principal
# ─────────────────────────────────────────────
class GestorArchivos:
    """
    Módulo de archivos de IDALIA.
    Permite crear, leer, editar, mover, copiar, eliminar y buscar archivos.
    """

    def __init__(self, base: Path = WORKSPACE):
        self.base = base
        self.historial = []  # lista de operaciones realizadas

    # ──────────────────────────────────────────
    # 1. CREAR
    # ──────────────────────────────────────────

    def crear_archivo(self, ruta: str, contenido: str = "",
                      sobrescribir: bool = False) -> dict:
        """
        Crea un archivo nuevo con contenido opcional.

        Args:
            ruta: Ruta relativa al workspace o absoluta
            contenido: Texto a escribir en el archivo
            sobrescribir: Si True, reemplaza si ya existe

        Returns:
            dict con ok, ruta, tamaño
        """
        path = self._resolver(ruta)

        if path.exists() and not sobrescribir:
            return {"ok": False, "error": f"El archivo ya existe: {path}"}

        path.parent.mkdir(parents=True, exist_ok=True)

        try:
            path.write_text(contenido, encoding="utf-8")
            self._log("crear", str(path))
            return {
                "ok": True,
                "ruta": str(path),
                "tamaño_bytes": path.stat().st_size
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def crear_carpeta(self, ruta: str) -> dict:
        """Crea una carpeta (y subcarpetas necesarias)."""
        path = self._resolver(ruta)
        try:
            path.mkdir(parents=True, exist_ok=True)
            self._log("crear_carpeta", str(path))
            return {"ok": True, "ruta": str(path)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 2. LEER
    # ──────────────────────────────────────────

    def leer_archivo(self, ruta: str, lineas: Optional[int] = None) -> dict:
        """
        Lee el contenido de un archivo de texto.

        Args:
            ruta: Ruta del archivo
            lineas: Si se especifica, lee solo las primeras N líneas

        Returns:
            dict con ok, contenido, lineas_total
        """
        path = self._resolver(ruta)

        if not path.exists():
            return {"ok": False, "error": f"No existe: {path}"}

        if path.suffix.lower() not in EXTENSIONES_TEXTO and path.suffix != "":
            return {"ok": False, "error": f"Tipo no soportado para lectura: {path.suffix}"}

        try:
            texto = path.read_text(encoding="utf-8", errors="replace")
            todas_lineas = texto.splitlines()

            if lineas:
                contenido = "\n".join(todas_lineas[:lineas])
            else:
                contenido = texto

            return {
                "ok": True,
                "contenido": contenido,
                "lineas_total": len(todas_lineas),
                "tamaño_bytes": path.stat().st_size
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def listar_directorio(self, ruta: str = ".", recursivo: bool = False,
                          filtro: str = "*") -> dict:
        """
        Lista el contenido de una carpeta.

        Args:
            ruta: Carpeta a listar
            recursivo: Si True, incluye subcarpetas
            filtro: Patrón glob (ej: "*.py", "*.txt")

        Returns:
            dict con ok, archivos (lista de info)
        """
        path = self._resolver(ruta)

        if not path.exists() or not path.is_dir():
            return {"ok": False, "error": f"No es una carpeta válida: {path}"}

        try:
            if recursivo:
                items = list(path.rglob(filtro))
            else:
                items = list(path.glob(filtro))

            archivos = []
            for item in sorted(items):
                stat = item.stat()
                archivos.append({
                    "nombre": item.name,
                    "ruta": str(item),
                    "tipo": "carpeta" if item.is_dir() else "archivo",
                    "extension": item.suffix,
                    "tamaño_bytes": stat.st_size if item.is_file() else 0,
                    "modificado": datetime.fromtimestamp(stat.st_mtime).isoformat()
                })

            return {"ok": True, "ruta": str(path), "total": len(archivos), "archivos": archivos}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 3. EDITAR
    # ──────────────────────────────────────────

    def editar_archivo(self, ruta: str, contenido: str,
                       modo: str = "reemplazar") -> dict:
        """
        Edita el contenido de un archivo.

        Args:
            ruta: Ruta del archivo
            contenido: Nuevo contenido o texto a añadir
            modo: "reemplazar" (todo), "agregar" (al final), "prepend" (al inicio)

        Returns:
            dict con ok, ruta, tamaño
        """
        path = self._resolver(ruta)

        if not path.exists():
            # Si no existe, crearlo
            return self.crear_archivo(ruta, contenido)

        try:
            if modo == "reemplazar":
                # Backup antes de reemplazar
                self._backup(path)
                path.write_text(contenido, encoding="utf-8")

            elif modo == "agregar":
                actual = path.read_text(encoding="utf-8")
                separador = "\n" if actual and not actual.endswith("\n") else ""
                path.write_text(actual + separador + contenido, encoding="utf-8")

            elif modo == "prepend":
                actual = path.read_text(encoding="utf-8")
                path.write_text(contenido + "\n" + actual, encoding="utf-8")

            else:
                return {"ok": False, "error": f"Modo desconocido: {modo}"}

            self._log("editar", str(path))
            return {"ok": True, "ruta": str(path), "tamaño_bytes": path.stat().st_size}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def reemplazar_texto(self, ruta: str, buscar: str, reemplazar: str,
                         regex: bool = False) -> dict:
        """
        Busca y reemplaza texto dentro de un archivo.

        Args:
            ruta: Ruta del archivo
            buscar: Texto o patrón a buscar
            reemplazar: Texto de reemplazo
            regex: Si True, trata 'buscar' como expresión regular

        Returns:
            dict con ok, ocurrencias_reemplazadas
        """
        path = self._resolver(ruta)

        if not path.exists():
            return {"ok": False, "error": f"No existe: {path}"}

        try:
            texto = path.read_text(encoding="utf-8")
            self._backup(path)

            if regex:
                nuevo_texto, count = re.subn(buscar, reemplazar, texto)
            else:
                count = texto.count(buscar)
                nuevo_texto = texto.replace(buscar, reemplazar)

            path.write_text(nuevo_texto, encoding="utf-8")
            return {"ok": True, "ocurrencias": count, "ruta": str(path)}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 4. MOVER / COPIAR / ELIMINAR
    # ──────────────────────────────────────────

    def mover_archivo(self, origen: str, destino: str) -> dict:
        """Mueve un archivo o carpeta a otro lugar."""
        src = self._resolver(origen)
        dst = self._resolver(destino)

        if not src.exists():
            return {"ok": False, "error": f"No existe: {src}"}

        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            self._log("mover", f"{src} → {dst}")
            return {"ok": True, "origen": str(src), "destino": str(dst)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def copiar_archivo(self, origen: str, destino: str) -> dict:
        """Copia un archivo o carpeta."""
        src = self._resolver(origen)
        dst = self._resolver(destino)

        if not src.exists():
            return {"ok": False, "error": f"No existe: {src}"}

        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(str(src), str(dst))
            else:
                shutil.copy2(str(src), str(dst))
            self._log("copiar", f"{src} → {dst}")
            return {"ok": True, "origen": str(src), "destino": str(dst)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def eliminar_archivo(self, ruta: str, confirmar: bool = True) -> dict:
        """
        Elimina un archivo o carpeta.
        Por seguridad, mueve a workspace/papelera/ en lugar de borrar permanentemente.
        """
        path = self._resolver(ruta)

        if not path.exists():
            return {"ok": False, "error": f"No existe: {path}"}

        try:
            # Papelera de seguridad
            papelera = WORKSPACE / "papelera"
            papelera.mkdir(exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            destino = papelera / f"{path.name}_{ts}"

            shutil.move(str(path), str(destino))
            self._log("eliminar", f"{path} → papelera")

            return {
                "ok": True,
                "eliminado": str(path),
                "recuperable_en": str(destino)
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def renombrar(self, ruta: str, nuevo_nombre: str) -> dict:
        """Renombra un archivo manteniendo la misma carpeta."""
        path = self._resolver(ruta)
        nuevo = path.parent / nuevo_nombre

        if not path.exists():
            return {"ok": False, "error": f"No existe: {path}"}

        try:
            path.rename(nuevo)
            return {"ok": True, "nuevo": str(nuevo)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 5. BÚSQUEDA
    # ──────────────────────────────────────────

    def buscar_archivo(self, nombre: str, carpeta: str = ".",
                       recursivo: bool = True) -> dict:
        """
        Busca archivos por nombre (soporta wildcards).

        Args:
            nombre: Nombre o patrón (ej: "*.py", "informe*")
            carpeta: Dónde buscar
            recursivo: Buscar en subcarpetas

        Returns:
            dict con ok, resultados
        """
        path = self._resolver(carpeta)

        if not path.exists():
            # Intentar buscar en todo el disco (más lento)
            path = Path.home()

        try:
            if recursivo:
                resultados = list(path.rglob(nombre))
            else:
                resultados = list(path.glob(nombre))

            return {
                "ok": True,
                "total": len(resultados),
                "resultados": [str(r) for r in resultados[:50]]  # máx 50
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def buscar_contenido(self, texto: str, carpeta: str = ".",
                         extensiones: list = None) -> dict:
        """
        Busca texto dentro del contenido de archivos (grep).

        Args:
            texto: Texto a buscar
            carpeta: Carpeta raíz de búsqueda
            extensiones: Lista de extensiones (ej: [".py", ".txt"])

        Returns:
            dict con ok, coincidencias (archivo + línea + número de línea)
        """
        path = self._resolver(carpeta)
        exts = extensiones or list(EXTENSIONES_TEXTO)
        coincidencias = []

        try:
            for archivo in path.rglob("*"):
                if archivo.is_file() and archivo.suffix.lower() in exts:
                    try:
                        lineas = archivo.read_text(encoding="utf-8", errors="ignore").splitlines()
                        for i, linea in enumerate(lineas, 1):
                            if texto.lower() in linea.lower():
                                coincidencias.append({
                                    "archivo": str(archivo),
                                    "linea_num": i,
                                    "linea": linea.strip()
                                })
                                if len(coincidencias) >= 100:
                                    break
                    except Exception:
                        continue

            return {"ok": True, "total": len(coincidencias), "coincidencias": coincidencias}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 6. UTILIDADES
    # ──────────────────────────────────────────

    def info_archivo(self, ruta: str) -> dict:
        """Devuelve información detallada de un archivo."""
        path = self._resolver(ruta)

        if not path.exists():
            return {"ok": False, "error": f"No existe: {path}"}

        stat = path.stat()
        return {
            "ok": True,
            "nombre": path.name,
            "ruta": str(path),
            "extension": path.suffix,
            "tipo": "carpeta" if path.is_dir() else "archivo",
            "tamaño_bytes": stat.st_size,
            "creado": datetime.fromtimestamp(stat.st_ctime).isoformat(),
            "modificado": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        }

    def _resolver(self, ruta: str) -> Path:
        """Convierte ruta a Path absoluta. Si es relativa, la ancla al workspace."""
        p = Path(ruta)
        if p.is_absolute():
            return p
        return self.base / p

    def _backup(self, path: Path):
        """Hace backup del archivo antes de modificarlo."""
        backup_dir = WORKSPACE / ".backups"
        backup_dir.mkdir(exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        destino = backup_dir / f"{path.name}_{ts}.bak"
        shutil.copy2(str(path), str(destino))

    def _log(self, operacion: str, detalle: str):
        """Registra la operación en el historial interno."""
        self.historial.append({
            "op": operacion,
            "detalle": detalle,
            "cuando": datetime.now().isoformat()
        })

    def ejecutar(self, accion: str, parametros: dict) -> dict:
        """
        Punto de entrada unificado — compatible con decisor.py

        Acciones disponibles:
            crear_archivo    → {ruta, contenido?, sobrescribir?}
            crear_carpeta    → {ruta}
            leer_archivo     → {ruta, lineas?}
            listar_directorio→ {ruta?, recursivo?, filtro?}
            editar_archivo   → {ruta, contenido, modo?}
            reemplazar_texto → {ruta, buscar, reemplazar, regex?}
            mover_archivo    → {origen, destino}
            copiar_archivo   → {origen, destino}
            eliminar_archivo → {ruta}
            renombrar        → {ruta, nuevo_nombre}
            buscar_archivo   → {nombre, carpeta?}
            buscar_contenido → {texto, carpeta?, extensiones?}
            info_archivo     → {ruta}
        """
        mapa = {
            "crear_archivo":     self.crear_archivo,
            "crear_carpeta":     self.crear_carpeta,
            "leer_archivo":      self.leer_archivo,
            "listar_directorio": self.listar_directorio,
            "editar_archivo":    self.editar_archivo,
            "reemplazar_texto":  self.reemplazar_texto,
            "mover_archivo":     self.mover_archivo,
            "copiar_archivo":    self.copiar_archivo,
            "eliminar_archivo":  self.eliminar_archivo,
            "renombrar":         self.renombrar,
            "buscar_archivo":    self.buscar_archivo,
            "buscar_contenido":  self.buscar_contenido,
            "info_archivo":      self.info_archivo,
        }

        if accion not in mapa:
            return {"ok": False, "error": f"Acción desconocida: {accion}"}

        try:
            return mapa[accion](**parametros)
        except TypeError as e:
            return {"ok": False, "error": f"Parámetros incorrectos: {e}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}


# ─────────────────────────────────────────────
# Instancia global
# ─────────────────────────────────────────────
archivos = GestorArchivos()


# ─────────────────────────────────────────────
# Test
# ─────────────────────────────────────────────
if __name__ == "__main__":
    print("=== TEST ARCHIVOS ===")

    # Crear
    r = archivos.ejecutar("crear_archivo", {"ruta": "test_idalia.txt", "contenido": "Hola IDALIA\nSegunda línea"})
    print("Crear:", r)

    # Leer
    r = archivos.ejecutar("leer_archivo", {"ruta": "test_idalia.txt"})
    print("Leer:", r)

    # Editar
    r = archivos.ejecutar("editar_archivo", {"ruta": "test_idalia.txt", "contenido": " - añadido", "modo": "agregar"})
    print("Editar:", r)

    # Listar
    r = archivos.ejecutar("listar_directorio", {"ruta": "."})
    print(f"Directorio: {r['total']} elementos")

    # Buscar
    r = archivos.ejecutar("buscar_archivo", {"nombre": "*.txt", "carpeta": "."})
    print("Buscar *.txt:", r)

    # Eliminar
    r = archivos.ejecutar("eliminar_archivo", {"ruta": "test_idalia.txt"})
    print("Eliminar:", r)