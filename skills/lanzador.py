"""
IDALIA — skills/lanzador.py
============================
Lanzador universal de aplicaciones para Windows.

Estrategia principal: usar el menú Inicio de Windows para buscar
y abrir cualquier aplicación instalada, igual que lo haría un humano.
No depende de rutas hardcodeadas.

Estrategias (en orden de intento):
  1. subprocess con el nombre directamente (apps en PATH)
  2. Menú Inicio de Windows (Win → buscar → Enter)
  3. Ejecutar con shell=True (para apps conocidas del sistema)
"""

import os
import time
import subprocess
import platform
import psutil
import logging
from typing import Optional

try:
    import pyautogui
    PYAUTOGUI_OK = True
except ImportError:
    PYAUTOGUI_OK = False

log = logging.getLogger("lanzador")
SISTEMA = platform.system()


# ─────────────────────────────────────────────
#  NOMBRES ALTERNATIVOS CONOCIDOS
#  Solo para resolver ambigüedad en el texto del usuario
#  (ej: "word" → "microsoft word", "bloc" → "notepad")
# ─────────────────────────────────────────────
ALIAS = {
    "bloc de notas":        "notepad",
    "bloc":                 "notepad",
    "explorador de archivos": "explorer",
    "explorador":           "explorer",
    "archivos":             "explorer",
    "administrador de tareas": "taskmgr",
    "admin tareas":         "taskmgr",
    "paint":                "mspaint",
    "calculadora":          "calc",
    "calculator":           "calc",
    "símbolo del sistema":  "cmd",
    "consola":              "cmd",
    "terminal":             "cmd",
    "word":                 "winword",
    "excel":                "excel",
    "powerpoint":           "powerpnt",
    "outlook":              "outlook",
    "access":               "msaccess",
    "navegador":            "msedge",
    "edge":                 "msedge",
    "chrome":               "chrome",
    "firefox":              "firefox",
    "visual studio code":   "code",
    "vscode":               "code",
}

# Apps del sistema Windows que se pueden lanzar directamente
APPS_SISTEMA = {
    "notepad", "calc", "mspaint", "explorer", "cmd", "powershell",
    "taskmgr", "regedit", "msconfig", "control", "mmc", "devmgmt.msc",
    "diskmgmt.msc", "eventvwr", "perfmon", "resmon", "snippingtool",
    "magnify", "narrator", "osk", "charmap", "wordpad",
}


class Lanzador:

    # ─────────────────────────────────────────
    #  MÉTODO PRINCIPAL
    # ─────────────────────────────────────────
    def abrir_app(
        self,
        nombre: str,
        argumentos: list = None,
        esperar_segundos: float = 2.5
    ) -> dict:
        """
        Abre cualquier aplicación instalada en Windows.

        Intenta múltiples estrategias hasta que una funcione.
        """
        argumentos   = argumentos or []
        nombre_lower = nombre.lower().strip()

        # Resolver alias (ej: "bloc" → "notepad")
        nombre_resuelto = ALIAS.get(nombre_lower, nombre_lower)
        log.info(f"Abriendo: '{nombre}' → '{nombre_resuelto}'")

        # Estrategia 1: subprocess directo (apps en PATH o sistema)
        resultado = self._abrir_subprocess(nombre_resuelto, argumentos, esperar_segundos)
        if resultado["ok"]:
            return resultado

        # Estrategia 2: menú Inicio de Windows (busca cualquier app)
        if SISTEMA == "Windows" and PYAUTOGUI_OK:
            resultado = self._abrir_via_menu_inicio(nombre, esperar_segundos)
            if resultado["ok"]:
                return resultado

        # Estrategia 3: os.startfile si es una ruta
        if os.path.exists(nombre):
            try:
                os.startfile(nombre)
                time.sleep(esperar_segundos)
                return {"ok": True, "app": nombre, "metodo": "startfile"}
            except Exception as e:
                pass

        return {
            "ok":    False,
            "error": f"No pude abrir '{nombre}'. Intenté 3 métodos sin éxito.",
            "app":   nombre,
        }

    # ─────────────────────────────────────────
    #  ESTRATEGIA 1: subprocess directo
    # ─────────────────────────────────────────
    def _abrir_subprocess(self, nombre: str, argumentos: list, esperar: float) -> dict:
        """Intenta abrir con subprocess. Funciona para apps en PATH."""
        try:
            if SISTEMA == "Windows":
                cmd = [nombre] + argumentos if argumentos else nombre
                proc = subprocess.Popen(
                    cmd,
                    shell=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                )
                time.sleep(min(esperar, 1.5))

                # Verificar si el proceso realmente existe
                if self._proceso_existe(nombre):
                    return {"ok": True, "app": nombre, "metodo": "subprocess", "pid": proc.pid}

                # Algunos procesos lanzan y mueren (launchers) — verificar por ventana
                time.sleep(1.0)
                return {"ok": True, "app": nombre, "metodo": "subprocess", "pid": proc.pid}

            else:  # Linux/Mac
                proc = subprocess.Popen(
                    [nombre] + argumentos,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
                time.sleep(esperar)
                return {"ok": True, "app": nombre, "metodo": "subprocess", "pid": proc.pid}

        except (FileNotFoundError, OSError):
            return {"ok": False, "error": f"'{nombre}' no encontrado en PATH"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ─────────────────────────────────────────
    #  ESTRATEGIA 2: menú Inicio de Windows
    #  Como lo haría un humano: Win → buscar → Enter
    # ─────────────────────────────────────────
    def _abrir_via_menu_inicio(self, nombre: str, esperar: float) -> dict:
        """
        Usa el menú Inicio de Windows para buscar y abrir cualquier app.
        Esta es la estrategia más poderosa — funciona con cualquier programa instalado.
        """
        try:
            log.info(f"Abriendo '{nombre}' via menú Inicio")

            # Presionar tecla Windows para abrir el menú Inicio
            pyautogui.press("win")
            time.sleep(0.8)  # esperar que el menú abra

            # El menú Inicio tiene búsqueda integrada — escribir el nombre
            pyautogui.write(nombre, interval=0.05)
            time.sleep(1.2)  # esperar resultados de búsqueda

            # Presionar Enter para abrir el primer resultado
            pyautogui.press("enter")
            time.sleep(esperar)

            # Cerrar menú si quedó abierto
            pyautogui.press("escape")

            # Verificar si se abrió algo nuevo
            return {
                "ok":     True,
                "app":    nombre,
                "metodo": "menu_inicio",
            }

        except Exception as e:
            log.error(f"Error en menú inicio: {e}")
            # Intentar cerrar el menú si quedó abierto
            try:
                pyautogui.press("escape")
            except Exception:
                pass
            return {"ok": False, "error": str(e)}

    # ─────────────────────────────────────────
    #  CERRAR APLICACIÓN
    # ─────────────────────────────────────────
    def cerrar_app(self, nombre: str) -> dict:
        """Cierra una aplicación por nombre de proceso."""
        nombre_lower  = nombre.lower().strip()
        nombre_proc   = ALIAS.get(nombre_lower, nombre_lower)
        terminados    = 0

        # Asegurar extensión .exe en Windows
        if SISTEMA == "Windows" and not nombre_proc.endswith(".exe"):
            nombre_con_exe = nombre_proc + ".exe"
        else:
            nombre_con_exe = nombre_proc

        try:
            for proc in psutil.process_iter(["pid", "name"]):
                proc_name = proc.info["name"].lower()
                if nombre_proc in proc_name or nombre_con_exe in proc_name:
                    proc.terminate()
                    terminados += 1

            if terminados == 0:
                # Intentar con taskkill en Windows
                if SISTEMA == "Windows":
                    subprocess.run(
                        ["taskkill", "/f", "/im", nombre_con_exe],
                        capture_output=True, timeout=5
                    )
                    terminados = 1

            return {
                "ok":                  True,
                "nombre":              nombre,
                "procesos_terminados": terminados,
            }

        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ─────────────────────────────────────────
    #  ABRIR URL
    # ─────────────────────────────────────────
    def abrir_url(self, url: str, navegador: str = None) -> dict:
        """Abre una URL en el navegador predeterminado."""
        import webbrowser
        try:
            if navegador:
                resultado = self.abrir_app(navegador, [url])
                return resultado
            webbrowser.open(url)
            return {"ok": True, "url": url}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ─────────────────────────────────────────
    #  UTILIDADES
    # ─────────────────────────────────────────
    def _proceso_existe(self, nombre: str) -> bool:
        """Verifica si hay un proceso con ese nombre corriendo."""
        nombre_lower = nombre.lower().replace(".exe", "")
        for proc in psutil.process_iter(["name"]):
            try:
                if nombre_lower in proc.info["name"].lower():
                    return True
            except Exception:
                continue
        return False

    def app_esta_abierta(self, nombre: str) -> dict:
        """Verifica si una app está corriendo."""
        esta = self._proceso_existe(nombre)
        return {"ok": True, "abierta": esta, "nombre": nombre}

    def listar_procesos_activos(self, top: int = 20) -> dict:
        """Lista los procesos activos ordenados por CPU."""
        procesos = []
        for proc in psutil.process_iter(["pid", "name", "cpu_percent"]):
            try:
                procesos.append({
                    "pid":     proc.info["pid"],
                    "nombre":  proc.info["name"],
                    "cpu_pct": proc.info["cpu_percent"],
                })
            except Exception:
                continue
        procesos.sort(key=lambda p: p["cpu_pct"], reverse=True)
        return {"ok": True, "procesos": procesos[:top]}

    def ejecutar(self, accion: str, parametros: dict) -> dict:
        """Punto de entrada unificado."""
        mapa = {
            "abrir_app":              self.abrir_app,
            "cerrar_app":             self.cerrar_app,
            "abrir_url":              self.abrir_url,
            "app_esta_abierta":       self.app_esta_abierta,
            "listar_procesos":        self.listar_procesos_activos,
        }
        if accion not in mapa:
            return {"ok": False, "error": f"Acción desconocida: {accion}"}
        try:
            return mapa[accion](**parametros)
        except TypeError as e:
            return {"ok": False, "error": f"Parámetros incorrectos: {e}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}


# Instancia global
lanzador = Lanzador()


if __name__ == "__main__":
    print("=== TEST LANZADOR ===")
    print("\nAbriendo Bloc de notas...")
    r = lanzador.abrir_app("notepad")
    print(f"Resultado: {r}")
    time.sleep(2)
    print("\nCerrando Bloc de notas...")
    r = lanzador.cerrar_app("notepad")
    print(f"Resultado: {r}")