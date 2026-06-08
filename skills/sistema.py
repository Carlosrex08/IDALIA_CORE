"""
IDALIA — skills/sistema.py
===========================
Módulo de sistema: CPU, RAM, disco, procesos, comandos y notificaciones.
"""

import os
import subprocess
import platform
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import psutil

SISTEMA = platform.system()  # "Windows", "Linux", "Darwin"


# ─────────────────────────────────────────────
#  CLASE PRINCIPAL
# ─────────────────────────────────────────────
class InfoSistema:
    """
    Módulo de sistema de IDALIA.
    Monitorea recursos, gestiona procesos y ejecuta comandos.
    """

    # ──────────────────────────────────────────
    #  1. CPU / RAM / DISCO / RED
    # ──────────────────────────────────────────
    def info_sistema(self) -> dict:
        """Resumen completo del estado del sistema."""
        return {
            "ok":                  True,
            "sistema_operativo":   f"{platform.system()} {platform.release()}",
            "arquitectura":        platform.machine(),
            "python":              platform.python_version(),
            "hostname":            platform.node(),
            "uptime_segundos":     int(time.time() - psutil.boot_time()),
            "cpu":                 self._info_cpu(),
            "ram":                 self._info_ram(),
            "disco":               self._info_disco(),
            "red":                 self._info_red(),
            "timestamp":           datetime.now().isoformat(),
        }

    def _info_cpu(self) -> dict:
        freq = psutil.cpu_freq()
        return {
            "modelo":          platform.processor() or "N/A",
            "nucleos_fisicos": psutil.cpu_count(logical=False),
            "nucleos_logicos": psutil.cpu_count(logical=True),
            "uso_porcentaje":  psutil.cpu_percent(interval=0.5),
            "frecuencia_mhz":  round(freq.current, 1) if freq else 0,
        }

    def _info_ram(self) -> dict:
        mem = psutil.virtual_memory()
        return {
            "total_gb":       round(mem.total    / (1024**3), 2),
            "usado_gb":       round(mem.used     / (1024**3), 2),
            "disponible_gb":  round(mem.available/ (1024**3), 2),
            "uso_porcentaje": mem.percent,
        }

    def _info_disco(self) -> list:
        particiones = []
        for part in psutil.disk_partitions():
            try:
                uso = psutil.disk_usage(part.mountpoint)
                particiones.append({
                    "dispositivo":       part.device,
                    "punto_montaje":     part.mountpoint,
                    "sistema_archivos":  part.fstype,
                    "total_gb":          round(uso.total / (1024**3), 2),
                    "usado_gb":          round(uso.used  / (1024**3), 2),
                    "libre_gb":          round(uso.free  / (1024**3), 2),
                    "uso_porcentaje":    uso.percent,
                })
            except Exception:
                continue
        return particiones

    def _info_red(self) -> dict:
        try:
            io = psutil.net_io_counters()
            return {
                "bytes_enviados":   io.bytes_sent,
                "bytes_recibidos":  io.bytes_recv,
                "mb_enviados":      round(io.bytes_sent / (1024**2), 2),
                "mb_recibidos":     round(io.bytes_recv / (1024**2), 2),
            }
        except Exception:
            return {}

    def cpu_uso(self) -> float:
        """% de uso de CPU (rápido)."""
        return psutil.cpu_percent(interval=0.3)

    def ram_disponible_gb(self) -> float:
        """GB de RAM disponible."""
        return round(psutil.virtual_memory().available / (1024**3), 2)

    def sistema_sobrecargado(self, umbral_cpu: float = 85, umbral_ram: float = 90) -> bool:
        """True si el sistema está bajo presión alta."""
        cpu = self.cpu_uso()
        ram = psutil.virtual_memory().percent
        return cpu > umbral_cpu or ram > umbral_ram

    # ──────────────────────────────────────────
    #  2. PROCESOS
    # ──────────────────────────────────────────
    def info_procesos(self, filtro: str = "", top: int = 15) -> dict:
        """Lista procesos activos ordenados por CPU."""
        try:
            procesos = []
            for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "status"]):
                try:
                    info    = proc.info
                    nombre  = info["name"] or ""
                    if filtro and filtro.lower() not in nombre.lower():
                        continue
                    ram_mb  = round(info["memory_info"].rss / (1024**2), 1) if info["memory_info"] else 0
                    procesos.append({
                        "pid":     info["pid"],
                        "nombre":  nombre,
                        "cpu_pct": info["cpu_percent"],
                        "ram_mb":  ram_mb,
                        "estado":  info["status"],
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            procesos.sort(key=lambda p: p["cpu_pct"], reverse=True)
            return {"ok": True, "total": len(procesos), "procesos": procesos[:top]}

        except Exception as e:
            return {"ok": False, "error": str(e)}

    def buscar_proceso(self, nombre: str) -> dict:
        """Verifica si un proceso está corriendo."""
        resultado    = self.info_procesos(filtro=nombre)
        encontrados  = resultado.get("procesos", [])
        return {
            "ok":         True,
            "encontrado": len(encontrados) > 0,
            "procesos":   encontrados,
        }

    def terminar_proceso(self, pid: int = None, nombre: str = None) -> dict:
        """Termina un proceso por PID o nombre."""
        try:
            if pid:
                proc = psutil.Process(pid)
                proc.terminate()
                return {"ok": True, "terminado_pid": pid}

            elif nombre:
                terminados = 0
                for proc in psutil.process_iter(["pid", "name"]):
                    if nombre.lower() in proc.info["name"].lower():
                        proc.terminate()
                        terminados += 1
                return {"ok": True, "terminados": terminados, "nombre": nombre}

            else:
                return {"ok": False, "error": "Especifica pid o nombre"}

        except psutil.NoSuchProcess:
            return {"ok": False, "error": "Proceso no encontrado"}
        except psutil.AccessDenied:
            return {"ok": False, "error": "Sin permisos para terminar el proceso"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    #  3. COMANDOS DE TERMINAL
    # ──────────────────────────────────────────
    def ejecutar_comando(
        self,
        comando: str,
        timeout: int = 30,
        capturar_salida: bool = True
    ) -> dict:
        """Ejecuta un comando en la terminal."""
        # Comandos bloqueados por seguridad
        BLOQUEADOS = [
            "rm -rf /", "format c:", "del /f /s /q c:\\",
            "mkfs", ":() { :|: & };:"
        ]
        for bloqueado in BLOQUEADOS:
            if bloqueado.lower() in comando.lower():
                return {"ok": False, "error": f"Comando bloqueado por seguridad"}

        try:
            resultado = subprocess.run(
                comando,
                shell=True,
                capture_output=capturar_salida,
                text=True,
                timeout=timeout
            )
            return {
                "ok":           resultado.returncode == 0,
                "salida":       resultado.stdout.strip() if capturar_salida else "",
                "error_salida": resultado.stderr.strip() if capturar_salida else "",
                "codigo":       resultado.returncode,
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Timeout tras {timeout}s"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def abrir_con_programa(self, ruta: str) -> dict:
        """Abre un archivo con su programa predeterminado."""
        path = Path(ruta)
        if not path.exists():
            return {"ok": False, "error": f"No existe: {ruta}"}
        try:
            if SISTEMA == "Windows":
                os.startfile(str(path))
            elif SISTEMA == "Darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
            return {"ok": True, "abierto": str(path)}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    #  4. NOTIFICACIONES   ← FIX: timeout en PowerShell
    # ──────────────────────────────────────────
    def notificar(self, titulo: str, mensaje: str, icono: str = "info") -> dict:
        """Muestra una notificación del sistema operativo."""
        try:
            if SISTEMA == "Windows":
                # Intentar win10toast primero
                try:
                    from win10toast import ToastNotifier
                    toaster = ToastNotifier()
                    toaster.show_toast(titulo, mensaje, duration=5, threaded=True)
                    return {"ok": True, "metodo": "win10toast"}
                except ImportError:
                    pass

                # FIX: fallback PowerShell con stdout/stderr redirigidos
                # para no bloquear el hilo principal
                ps_cmd = (
                    f'Add-Type -AssemblyName System.Windows.Forms; '
                    f'[System.Windows.Forms.MessageBox]::Show("{mensaje}", "{titulo}")'
                )
                subprocess.Popen(
                    ["powershell", "-Command", ps_cmd],
                    stdout=subprocess.DEVNULL,  # FIX: no bloquear
                    stderr=subprocess.DEVNULL,  # FIX: no bloquear
                    creationflags=subprocess.DETACHED_PROCESS if SISTEMA == "Windows" else 0
                )
                return {"ok": True, "metodo": "powershell"}

            elif SISTEMA == "Darwin":
                subprocess.run([
                    "osascript", "-e",
                    f'display notification "{mensaje}" with title "{titulo}"'
                ], timeout=5)
                return {"ok": True, "metodo": "osascript"}

            else:  # Linux
                subprocess.run(
                    ["notify-send", titulo, mensaje],
                    timeout=5,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
                return {"ok": True, "metodo": "notify-send"}

        except Exception as e:
            print(f"[Sistema] Notificación no disponible: {e}")
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    #  5. BATERÍA
    # ──────────────────────────────────────────
    def info_bateria(self) -> dict:
        """Estado de batería (si es laptop)."""
        bat = psutil.sensors_battery()
        if not bat:
            return {"ok": False, "error": "No se detectó batería"}
        return {
            "ok":                  True,
            "porcentaje":          bat.percent,
            "cargando":            bat.power_plugged,
            "tiempo_restante_min": round(bat.secsleft / 60) if bat.secsleft > 0 else None,
        }

    # ──────────────────────────────────────────
    #  6. EJECUTAR (interfaz unificada)
    # ──────────────────────────────────────────
    def ejecutar(self, accion: str, parametros: dict) -> dict:
        """
        Punto de entrada unificado — compatible con decisor.py

        Acciones:
            info_sistema       → {}
            info_procesos      → {filtro?, top?}
            buscar_proceso     → {nombre}
            terminar_proceso   → {pid? o nombre?}
            ejecutar_comando   → {comando, timeout?}
            abrir_con_programa → {ruta}
            notificar          → {titulo, mensaje, icono?}
            info_bateria       → {}
        """
        mapa = {
            "info_sistema":       self.info_sistema,
            "info_procesos":      self.info_procesos,
            "buscar_proceso":     self.buscar_proceso,
            "terminar_proceso":   self.terminar_proceso,
            "ejecutar_comando":   self.ejecutar_comando,
            "abrir_con_programa": self.abrir_con_programa,
            "notificar":          self.notificar,
            "info_bateria":       self.info_bateria,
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
#  INSTANCIA GLOBAL
# ─────────────────────────────────────────────
sistema = InfoSistema()


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA
# ─────────────────────────────────────────────
if __name__ == "__main__":
    print("=== TEST SISTEMA ===")
    info = sistema.info_sistema()
    cpu  = info["cpu"]
    ram  = info["ram"]
    print(f"SO:  {info['sistema_operativo']}")
    print(f"CPU: {cpu['uso_porcentaje']}% ({cpu['nucleos_fisicos']} núcleos físicos)")
    print(f"RAM: {ram['usado_gb']}/{ram['total_gb']} GB ({ram['uso_porcentaje']}%)")
    print(f"¿Sobrecargado? {sistema.sistema_sobrecargado()}")

    print("\nTop 3 procesos por CPU:")
    procs = sistema.info_procesos(top=3)
    for p in procs["procesos"]:
        print(f"  [{p['pid']}] {p['nombre']} — CPU:{p['cpu_pct']}% RAM:{p['ram_mb']}MB")