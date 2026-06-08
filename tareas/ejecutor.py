"""
IDALIA — tareas/ejecutor.py
============================
Puente entre el Decisor y los Skills.
Recibe una Tarea, pide al Decisor qué hacer, y usa los Skills para hacerlo.

Flujo:
  Cola → Ejecutor → Decisor (qué hacer) → Skills (hacerlo) → Cola (resultado)
"""

import time
import logging
import subprocess
import sys
import os
from typing import Optional
from dataclasses import dataclass

from brain.decisor  import Decisor, Decision, Contexto
from brain.memoria  import Memoria, TipoMemoria
from brain.estados  import GestorEstados, Estado
from tareas.cola    import Tarea, Cola
from skills.motor   import Motor

log = logging.getLogger("ejecutor")


# ─────────────────────────────────────────────
#  RESULTADO DE EJECUCIÓN
# ─────────────────────────────────────────────
@dataclass
class ResultadoEjecucion:
    exitoso: bool
    tarea_id: str
    accion_ejecutada: str  = ""
    detalle: str           = ""
    error: str             = ""
    tiempo_ms: int         = 0

    def __str__(self):
        icono = "✅" if self.exitoso else "❌"
        return f"{icono} [{self.tarea_id}] {self.accion_ejecutada} — {self.detalle or self.error}"


# ─────────────────────────────────────────────
#  EJECUTOR PRINCIPAL
# ─────────────────────────────────────────────
class Ejecutor:
    """
    Toma una tarea de la cola y la lleva a cabo usando
    el Decisor para pensar y los Skills para actuar.
    """

    def __init__(
        self,
        decisor: Decisor,
        memoria: Memoria,
        estados: GestorEstados,
        cola: Cola,
    ):
        self.decisor = decisor
        self.memoria = memoria
        self.estados = estados
        self.cola    = cola
        self.motor   = Motor()

        # Importar skills disponibles (lazy para no romper si falta alguno)
        self._skills_cargados = self._cargar_skills()
        log.info("Ejecutor iniciado.")

    def _cargar_skills(self) -> dict:
        """Carga todos los skills disponibles de forma segura."""
        skills = {"motor": self.motor}
        intentos = {
            "vision":    ("skills.vision",    "Vision"),
            "archivos":  ("skills.archivos",  "Archivos"),
            "navegador": ("skills.navegador", "Navegador"),
            "ventanas":  ("skills.ventanas",  "Ventanas"),
            "lanzador":  ("skills.lanzador",  "Lanzador"),
        }
        for nombre, (modulo, clase) in intentos.items():
            try:
                mod = __import__(modulo, fromlist=[clase])
                skills[nombre] = getattr(mod, clase)()
                log.info(f"Skill cargado: {nombre}")
            except ImportError:
                log.warning(f"Skill no disponible: {nombre} (falta el módulo)")
            except Exception as e:
                log.warning(f"Skill {nombre} falló al cargar: {e}")
        return skills

    # ── EJECUCIÓN PRINCIPAL ────────────────────────
    def procesar(self, tarea: Tarea) -> ResultadoEjecucion:
        """
        Procesa una tarea completa:
        1. Construye el contexto con memoria + estado del sistema.
        2. Pregunta al Decisor qué acción tomar.
        3. Ejecuta la acción con el skill correspondiente.
        4. Registra el resultado en memoria.

        Returns:
            ResultadoEjecucion con éxito/fallo y detalle.
        """
        t_inicio = time.time()
        log.info(f"Procesando tarea: [{tarea.id}] {tarea.descripcion[:60]}")

        # 1. Estado → THINKING
        self.estados.a_thinking(f"Analizando: {tarea.descripcion[:40]}")

        # 2. Construir contexto
        contexto = self._construir_contexto(tarea)

        # 3. Pedir decisión al Decisor
        try:
            decision = self.decisor.decidir(tarea.descripcion, contexto)
        except Exception as e:
            log.error(f"Decisor falló: {e}")
            return ResultadoEjecucion(
                exitoso=False,
                tarea_id=tarea.id,
                error=f"Decisor no disponible: {e}",
                tiempo_ms=int((time.time() - t_inicio) * 1000)
            )

        # 4. Verificar si requiere confirmación del usuario
        if decision.requiere_confirmacion:
            self.cola.poner_en_espera(tarea.id)
            log.info(f"Tarea pausada para confirmación: [{tarea.id}]")
            return ResultadoEjecucion(
                exitoso=True,
                tarea_id=tarea.id,
                accion_ejecutada="pedir_confirmacion",
                detalle=f"Esperando confirmación: {decision.razon}",
                tiempo_ms=int((time.time() - t_inicio) * 1000)
            )

        # 5. Estado → WORKING
        self.estados.a_working(f"Ejecutando: {decision.accion}")

        # 6. Ejecutar la acción
        resultado = self._ejecutar_accion(decision, tarea)

        # 7. Si hay pasos siguientes, agregarlos a la cola
        if resultado.exitoso and decision.pasos_siguientes:
            for paso in decision.pasos_siguientes[:5]:  # máximo 5 pasos encadenados
                self.cola.agregar(
                    paso,
                    prioridad=tarea.prioridad,
                    fuente=tarea.fuente,
                    cliente_id=tarea.cliente_id,
                )
            log.info(f"{len(decision.pasos_siguientes)} pasos siguientes encolados")

        # 8. Guardar en memoria
        self._registrar_en_memoria(tarea, decision, resultado)

        resultado.tiempo_ms = int((time.time() - t_inicio) * 1000)
        log.info(f"Tarea procesada en {resultado.tiempo_ms}ms: {resultado}")
        return resultado

    # ── CONSTRUCCIÓN DE CONTEXTO ───────────────────
    def _construir_contexto(self, tarea: Tarea) -> Contexto:
        """Arma el contexto con datos de memoria y estado del sistema."""
        snap = self.estados.snapshot

        ctx = Contexto(
            ram_disponible_mb=snap.ram_libre_mb if snap else 0,
            cpu_actual=snap.cpu_pct if snap else 0,
        )

        # Añadir contexto de memoria de IDALIA
        ctx.resultado_anterior = self.memoria.contexto_para_decisor(limite=8)

        # Info de ventana activa si está disponible
        if "ventanas" in self._skills_cargados:
            try:
                ventana = self._skills_cargados["ventanas"].activa()
                ctx.ventana_activa = ventana or ""
            except Exception:
                pass

        return ctx

    # ── ENRUTADOR DE ACCIONES ──────────────────────
    def _ejecutar_accion(self, decision: Decision, tarea: Tarea) -> ResultadoEjecucion:
        """
        Enruta la decisión al skill correcto y ejecuta la acción.
        """
        accion = decision.accion
        params = decision.parametros

        try:
            # ── MOTOR (mouse + teclado) ─────────────
            acciones_motor = {
                "mouse_click", "mouse_mover", "mouse_scroll",
                "mouse_doble_click", "mouse_click_derecho", "mouse_arrastrar",
                "escribir", "tecla", "mantener_tecla",
                "copiar_texto", "pegar_texto", "esperar", "posicion_actual",
            }
            if accion in acciones_motor:
                res = self.motor.ejecutar(accion, params)
                return ResultadoEjecucion(
                    exitoso=res.exitoso,
                    tarea_id=tarea.id,
                    accion_ejecutada=accion,
                    detalle=res.detalle,
                    error=res.error,
                )

            # ── ABRIR APLICACIÓN ────────────────────
            elif accion == "abrir_app":
                return self._abrir_app(tarea.id, params)

            # ── CERRAR APLICACIÓN ───────────────────
            elif accion == "cerrar_app":
                return self._cerrar_app(tarea.id, params)

            # ── ARCHIVOS ────────────────────────────
            elif accion in ("crear_archivo", "leer_archivo", "mover_archivo",
                            "borrar_archivo", "listar_archivos", "buscar_archivo"):
                if "archivos" in self._skills_cargados:
                    res = self._skills_cargados["archivos"].ejecutar(accion, params)
                    return ResultadoEjecucion(
                        exitoso=res.get("exitoso", False),
                        tarea_id=tarea.id,
                        accion_ejecutada=accion,
                        detalle=res.get("detalle", ""),
                        error=res.get("error", ""),
                    )
                return self._skill_no_disponible(tarea.id, accion, "archivos")

            # ── NAVEGADOR ───────────────────────────
            elif accion in ("buscar_web", "abrir_url"):
                if "navegador" in self._skills_cargados:
                    res = self._skills_cargados["navegador"].ejecutar(accion, params)
                    return ResultadoEjecucion(
                        exitoso=res.get("exitoso", False),
                        tarea_id=tarea.id,
                        accion_ejecutada=accion,
                        detalle=res.get("detalle", ""),
                        error=res.get("error", ""),
                    )
                return self._skill_no_disponible(tarea.id, accion, "navegador")

            # ── INSTALAR LIBRERÍA ───────────────────
            elif accion == "instalar_libreria":
                return self._instalar_libreria(tarea.id, params)

            # ── EJECUTAR COMANDO ────────────────────
            elif accion == "ejecutar_comando":
                return self._ejecutar_comando(tarea.id, params)

            # ── PEDIR AYUDA A OTRA IA ───────────────
            elif accion == "pedir_ayuda_ia":
                return self._pedir_ayuda_ia(tarea.id, params)

            # ── NADA ────────────────────────────────
            elif accion == "nada":
                return ResultadoEjecucion(
                    exitoso=True,
                    tarea_id=tarea.id,
                    accion_ejecutada="nada",
                    detalle=decision.razon or "Tarea resuelta sin acción física",
                )

            # ── REPORTAR ERROR ──────────────────────
            elif accion == "reportar_error":
                log.error(f"IDALIA reportó error: {decision.razon}")
                return ResultadoEjecucion(
                    exitoso=False,
                    tarea_id=tarea.id,
                    accion_ejecutada="reportar_error",
                    error=decision.razon,
                )

            # ── ACCIÓN DESCONOCIDA ──────────────────
            else:
                log.warning(f"Acción no implementada: '{accion}'")
                return ResultadoEjecucion(
                    exitoso=False,
                    tarea_id=tarea.id,
                    accion_ejecutada=accion,
                    error=f"Acción '{accion}' no tiene implementación en el Ejecutor",
                )

        except Exception as e:
            log.error(f"Error ejecutando '{accion}': {e}")
            return ResultadoEjecucion(
                exitoso=False,
                tarea_id=tarea.id,
                accion_ejecutada=accion,
                error=str(e),
            )

    # ── ACCIONES ESPECIALES ────────────────────────
    def _abrir_app(self, tarea_id: str, params: dict) -> ResultadoEjecucion:
        nombre = params.get("nombre", "")
        ruta   = params.get("ruta", "")

        if "lanzador" in self._skills_cargados:
            try:
                res = self._skills_cargados["lanzador"].abrir(nombre or ruta)
                return ResultadoEjecucion(
                    exitoso=res.get("exitoso", False),
                    tarea_id=tarea_id,
                    accion_ejecutada="abrir_app",
                    detalle=res.get("detalle", f"Abriendo {nombre}"),
                    error=res.get("error", ""),
                )
            except Exception as e:
                return ResultadoEjecucion(
                    exitoso=False, tarea_id=tarea_id,
                    accion_ejecutada="abrir_app", error=str(e)
                )

        # Fallback básico con subprocess
        try:
            objetivo = ruta or nombre
            if os.name == "nt":   # Windows
                os.startfile(objetivo)
            else:                  # Linux/Mac
                subprocess.Popen(["xdg-open", objetivo])
            time.sleep(1.5)
            return ResultadoEjecucion(
                exitoso=True, tarea_id=tarea_id,
                accion_ejecutada="abrir_app",
                detalle=f"Abierto: {objetivo}"
            )
        except Exception as e:
            return ResultadoEjecucion(
                exitoso=False, tarea_id=tarea_id,
                accion_ejecutada="abrir_app", error=str(e)
            )

    def _cerrar_app(self, tarea_id: str, params: dict) -> ResultadoEjecucion:
        nombre = params.get("nombre", "")
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/f", "/im", nombre], capture_output=True)
            else:
                subprocess.run(["pkill", "-f", nombre], capture_output=True)
            return ResultadoEjecucion(
                exitoso=True, tarea_id=tarea_id,
                accion_ejecutada="cerrar_app",
                detalle=f"Cerrado: {nombre}"
            )
        except Exception as e:
            return ResultadoEjecucion(
                exitoso=False, tarea_id=tarea_id,
                accion_ejecutada="cerrar_app", error=str(e)
            )

    def _instalar_libreria(self, tarea_id: str, params: dict) -> ResultadoEjecucion:
        libreria = params.get("nombre", "")
        if not libreria:
            return ResultadoEjecucion(
                exitoso=False, tarea_id=tarea_id,
                accion_ejecutada="instalar_libreria",
                error="No se especificó nombre de librería"
            )
        try:
            log.info(f"Instalando librería: {libreria}")
            resultado = subprocess.run(
                [sys.executable, "-m", "pip", "install", libreria, "--quiet"],
                capture_output=True, text=True, timeout=120
            )
            if resultado.returncode == 0:
                self.memoria.aprender(
                    f"libreria_{libreria}",
                    f"Instalada con pip: {libreria}",
                    importancia=2
                )
                return ResultadoEjecucion(
                    exitoso=True, tarea_id=tarea_id,
                    accion_ejecutada="instalar_libreria",
                    detalle=f"'{libreria}' instalada correctamente"
                )
            else:
                return ResultadoEjecucion(
                    exitoso=False, tarea_id=tarea_id,
                    accion_ejecutada="instalar_libreria",
                    error=resultado.stderr[:200]
                )
        except subprocess.TimeoutExpired:
            return ResultadoEjecucion(
                exitoso=False, tarea_id=tarea_id,
                accion_ejecutada="instalar_libreria",
                error=f"Timeout instalando '{libreria}'"
            )

    def _ejecutar_comando(self, tarea_id: str, params: dict) -> ResultadoEjecucion:
        cmd     = params.get("comando", "")
        timeout = params.get("timeout", 30)
        if not cmd:
            return ResultadoEjecucion(
                exitoso=False, tarea_id=tarea_id,
                accion_ejecutada="ejecutar_comando", error="Comando vacío"
            )
        try:
            res = subprocess.run(
                cmd, shell=True, capture_output=True,
                text=True, timeout=timeout
            )
            salida = (res.stdout or res.stderr or "")[:300]
            return ResultadoEjecucion(
                exitoso=res.returncode == 0,
                tarea_id=tarea_id,
                accion_ejecutada="ejecutar_comando",
                detalle=salida,
                error="" if res.returncode == 0 else salida
            )
        except Exception as e:
            return ResultadoEjecucion(
                exitoso=False, tarea_id=tarea_id,
                accion_ejecutada="ejecutar_comando", error=str(e)
            )

    def _pedir_ayuda_ia(self, tarea_id: str, params: dict) -> ResultadoEjecucion:
        """Consulta al Decisor con un subprompt especializado."""
        subtarea = params.get("subtarea", "")
        try:
            import ollama
            resp = ollama.chat(
                model=self.decisor.modelo,
                messages=[{"role": "user", "content": subtarea}]
            )
            respuesta = resp["message"]["content"]
            return ResultadoEjecucion(
                exitoso=True, tarea_id=tarea_id,
                accion_ejecutada="pedir_ayuda_ia",
                detalle=respuesta[:300]
            )
        except Exception as e:
            return ResultadoEjecucion(
                exitoso=False, tarea_id=tarea_id,
                accion_ejecutada="pedir_ayuda_ia", error=str(e)
            )

    def _skill_no_disponible(self, tarea_id: str, accion: str, skill: str) -> ResultadoEjecucion:
        return ResultadoEjecucion(
            exitoso=False, tarea_id=tarea_id,
            accion_ejecutada=accion,
            error=f"Skill '{skill}' no está cargado. Revisa que el archivo exista."
        )

    # ── MEMORIA ────────────────────────────────────
    def _registrar_en_memoria(
        self, tarea: Tarea, decision: Decision, resultado: ResultadoEjecucion
    ):
        """Guarda el resultado de la tarea en memoria para aprendizaje futuro."""
        try:
            self.memoria.guardar(
                tipo=TipoMemoria.TAREA,
                clave=f"tarea_{tarea.id}",
                valor={
                    "descripcion": tarea.descripcion,
                    "accion":      decision.accion,
                    "exitoso":     resultado.exitoso,
                    "detalle":     resultado.detalle,
                    "error":       resultado.error,
                },
                importancia=3 if resultado.exitoso else 2
            )
            # Si falló, registrar como error para no repetirlo
            if not resultado.exitoso and resultado.error:
                self.memoria.recordar_error(
                    contexto=tarea.descripcion[:60],
                    error=resultado.error[:200],
                )
        except Exception as e:
            log.warning(f"No se pudo registrar en memoria: {e}")