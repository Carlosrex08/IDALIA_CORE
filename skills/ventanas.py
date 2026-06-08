"""
skills/ventanas.py
IDALIA - Módulo de gestión de ventanas: listar, enfocar, mover, redimensionar, cerrar.
"""

import time
import subprocess
import platform
from typing import Optional

try:
    import pygetwindow as gw
    PYGETWINDOW_OK = True
except ImportError:
    PYGETWINDOW_OK = False
    print("[Ventanas] ADVERTENCIA: pygetwindow no instalado. pip install pygetwindow")

import pyautogui

SISTEMA = platform.system()  # "Windows", "Linux", "Darwin"


# ─────────────────────────────────────────────
# Clase principal
# ─────────────────────────────────────────────
class GestorVentanas:
    """
    Módulo de ventanas de IDALIA.
    Permite listar, enfocar, mover, redimensionar y cerrar ventanas.
    """

    # ──────────────────────────────────────────
    # 1. LISTAR VENTANAS
    # ──────────────────────────────────────────

    def listar_ventanas(self, filtro: str = "") -> dict:
        """
        Lista todas las ventanas abiertas.

        Args:
            filtro: Texto para filtrar por título (opcional)

        Returns:
            dict con ok, ventanas [{titulo, id, visible, minimizada}]
        """
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            todas = gw.getAllWindows()
            ventanas = []

            for v in todas:
                titulo = v.title.strip()
                if not titulo:
                    continue
                if filtro and filtro.lower() not in titulo.lower():
                    continue

                ventanas.append({
                    "titulo": titulo,
                    "x": v.left,
                    "y": v.top,
                    "ancho": v.width,
                    "alto": v.height,
                    "visible": v.visible,
                    "minimizada": v.isMinimized,
                    "maximizada": v.isMaximized,
                    "activa": v.isActive,
                })

            return {
                "ok": True,
                "total": len(ventanas),
                "ventanas": ventanas
            }

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def ventana_activa(self) -> dict:
        """Devuelve información sobre la ventana que está en foco ahora."""
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            v = gw.getActiveWindow()
            if not v:
                return {"ok": False, "error": "No hay ventana activa"}

            return {
                "ok": True,
                "titulo": v.title,
                "x": v.left,
                "y": v.top,
                "ancho": v.width,
                "alto": v.height,
            }
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 2. ENFOCAR / ACTIVAR
    # ──────────────────────────────────────────

    def enfocar_ventana(self, titulo: str) -> dict:
        """
        Trae al frente la ventana cuyo título contiene el texto dado.

        Args:
            titulo: Parte del título de la ventana a enfocar

        Returns:
            dict con ok, titulo_encontrado
        """
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            ventanas = gw.getWindowsWithTitle(titulo)
            if not ventanas:
                # Búsqueda parcial
                todas = gw.getAllWindows()
                ventanas = [v for v in todas if titulo.lower() in v.title.lower()]

            if not ventanas:
                return {"ok": False, "error": f"No encontré ventana con título: '{titulo}'"}

            v = ventanas[0]

            # Restaurar si está minimizada
            if v.isMinimized:
                v.restore()
                time.sleep(0.3)

            v.activate()
            time.sleep(0.2)

            return {"ok": True, "titulo": v.title, "enfocada": True}

        except Exception as e:
            # Fallback con pyautogui + Alt+Tab en algunos casos
            return {"ok": False, "error": str(e)}

    def alternar_ventana(self) -> dict:
        """Alt+Tab para cambiar a la ventana anterior."""
        pyautogui.hotkey("alt", "tab")
        time.sleep(0.3)
        return {"ok": True, "accion": "alt+tab"}

    # ──────────────────────────────────────────
    # 3. MOVER Y REDIMENSIONAR
    # ──────────────────────────────────────────

    def mover_ventana(self, titulo: str, x: int, y: int) -> dict:
        """Mueve una ventana a las coordenadas (x, y)."""
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            ventanas = gw.getWindowsWithTitle(titulo)
            if not ventanas:
                return {"ok": False, "error": f"Ventana no encontrada: '{titulo}'"}

            v = ventanas[0]
            v.moveTo(x, y)
            return {"ok": True, "titulo": v.title, "nueva_pos": (x, y)}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def redimensionar_ventana(self, titulo: str, ancho: int, alto: int) -> dict:
        """Cambia el tamaño de una ventana."""
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            ventanas = gw.getWindowsWithTitle(titulo)
            if not ventanas:
                return {"ok": False, "error": f"Ventana no encontrada: '{titulo}'"}

            v = ventanas[0]
            v.resizeTo(ancho, alto)
            return {"ok": True, "titulo": v.title, "nuevo_tamaño": (ancho, alto)}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def maximizar_ventana(self, titulo: str = "") -> dict:
        """Maximiza una ventana. Si no se especifica título, usa la activa."""
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            if titulo:
                ventanas = gw.getWindowsWithTitle(titulo)
                v = ventanas[0] if ventanas else None
            else:
                v = gw.getActiveWindow()

            if not v:
                return {"ok": False, "error": "Ventana no encontrada"}

            v.maximize()
            return {"ok": True, "titulo": v.title, "maximizada": True}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def minimizar_ventana(self, titulo: str = "") -> dict:
        """Minimiza una ventana."""
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            if titulo:
                ventanas = gw.getWindowsWithTitle(titulo)
                v = ventanas[0] if ventanas else None
            else:
                v = gw.getActiveWindow()

            if not v:
                return {"ok": False, "error": "Ventana no encontrada"}

            v.minimize()
            return {"ok": True, "titulo": v.title, "minimizada": True}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def restaurar_ventana(self, titulo: str = "") -> dict:
        """Restaura una ventana minimizada o maximizada."""
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            if titulo:
                ventanas = gw.getWindowsWithTitle(titulo)
                v = ventanas[0] if ventanas else None
            else:
                v = gw.getActiveWindow()

            if not v:
                return {"ok": False, "error": "Ventana no encontrada"}

            v.restore()
            return {"ok": True, "titulo": v.title, "restaurada": True}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 4. CERRAR VENTANA
    # ──────────────────────────────────────────

    def cerrar_ventana(self, titulo: str) -> dict:
        """
        Cierra una ventana enviando el comando de cierre estándar (Alt+F4).

        Args:
            titulo: Parte del título de la ventana a cerrar

        Returns:
            dict con ok, titulo
        """
        if not PYGETWINDOW_OK:
            return {"ok": False, "error": "pygetwindow no instalado"}

        try:
            enfocar = self.enfocar_ventana(titulo)
            if not enfocar["ok"]:
                return enfocar

            time.sleep(0.2)
            pyautogui.hotkey("alt", "f4")
            return {"ok": True, "cerrada": titulo}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def cerrar_proceso(self, nombre_proceso: str) -> dict:
        """
        Termina un proceso por nombre (más agresivo que cerrar ventana).
        Ej: "chrome.exe", "notepad.exe"
        """
        try:
            if SISTEMA == "Windows":
                subprocess.run(
                    ["taskkill", "/f", "/im", nombre_proceso],
                    capture_output=True
                )
            else:
                subprocess.run(
                    ["pkill", "-f", nombre_proceso],
                    capture_output=True
                )
            return {"ok": True, "proceso_terminado": nombre_proceso}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 5. ORGANIZACIÓN
    # ──────────────────────────────────────────

    def organizar_lado_a_lado(self, titulo1: str, titulo2: str) -> dict:
        """
        Pone dos ventanas lado a lado (cada una ocupa la mitad de la pantalla).
        """
        ancho, alto = pyautogui.size()

        r1 = self.mover_ventana(titulo1, 0, 0)
        r2 = self.redimensionar_ventana(titulo1, ancho // 2, alto)
        r3 = self.mover_ventana(titulo2, ancho // 2, 0)
        r4 = self.redimensionar_ventana(titulo2, ancho // 2, alto)

        return {
            "ok": all(r["ok"] for r in [r1, r2, r3, r4]),
            "ventana1": titulo1,
            "ventana2": titulo2
        }

    # ──────────────────────────────────────────
    # 6. EJECUTAR (interfaz unificada)
    # ──────────────────────────────────────────

    def ejecutar(self, accion: str, parametros: dict) -> dict:
        """
        Punto de entrada unificado — compatible con decisor.py

        Acciones:
            listar_ventanas       → {filtro?}
            ventana_activa        → {}
            enfocar_ventana       → {titulo}
            alternar_ventana      → {}
            mover_ventana         → {titulo, x, y}
            redimensionar_ventana → {titulo, ancho, alto}
            maximizar_ventana     → {titulo?}
            minimizar_ventana     → {titulo?}
            restaurar_ventana     → {titulo?}
            cerrar_ventana        → {titulo}
            cerrar_proceso        → {nombre_proceso}
            organizar_lado_a_lado → {titulo1, titulo2}
        """
        mapa = {
            "listar_ventanas":        self.listar_ventanas,
            "gestionar_ventana":      self.listar_ventanas,  # alias
            "ventana_activa":         self.ventana_activa,
            "enfocar_ventana":        self.enfocar_ventana,
            "alternar_ventana":       self.alternar_ventana,
            "mover_ventana":          self.mover_ventana,
            "redimensionar_ventana":  self.redimensionar_ventana,
            "maximizar_ventana":      self.maximizar_ventana,
            "minimizar_ventana":      self.minimizar_ventana,
            "restaurar_ventana":      self.restaurar_ventana,
            "cerrar_ventana":         self.cerrar_ventana,
            "cerrar_proceso":         self.cerrar_proceso,
            "organizar_lado_a_lado":  self.organizar_lado_a_lado,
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
ventanas = GestorVentanas()


# ─────────────────────────────────────────────
# Test
# ─────────────────────────────────────────────
if __name__ == "__main__":
    print("=== TEST VENTANAS ===")

    print("\n1. Listar ventanas:")
    r = ventanas.listar_ventanas()
    for v in r.get("ventanas", [])[:5]:
        print(f"  [{v['ancho']}x{v['alto']}] {v['titulo']}")

    print("\n2. Ventana activa:")
    r = ventanas.ventana_activa()
    print(f"  {r}")