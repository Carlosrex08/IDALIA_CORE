"""
IDALIA — brain/decisor.py
=========================
Cerebro de decisiones. Recibe una tarea, consulta al modelo
y devuelve una acción estructurada lista para ejecutar.

No saluda. No rellena. Solo opera.
"""

import ollama
import json
import time
import logging
from typing import Optional
from dataclasses import dataclass, field

# ─────────────────────────────────────────────
#  LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    filename="idalia_decisor.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("decisor")


# ─────────────────────────────────────────────
#  CONFIGURACIÓN
# ─────────────────────────────────────────────
MODELO_DEFAULT = "llama3.2"
MAX_REINTENTOS = 3
TIMEOUT_SEG    = 30

# Skills que IDALIA conoce y puede invocar
SKILLS_DISPONIBLES = {
    "mouse_click":       "Hacer clic en coordenadas (x, y) de la pantalla",
    "mouse_mover":       "Mover el cursor a coordenadas (x, y)",
    "mouse_scroll":      "Hacer scroll en la pantalla",
    "escribir":          "Escribir texto usando el teclado",
    "tecla":             "Presionar una tecla o combinación (ej: ctrl+c)",
    "tomar_screenshot":  "Capturar pantalla completa o una región",
    "abrir_app":         "Abrir una aplicación por nombre o ruta",
    "cerrar_app":        "Cerrar una ventana o proceso por nombre",
    "buscar_ventana":    "Buscar y enfocar una ventana abierta",
    "crear_archivo":     "Crear un archivo de texto, doc, etc.",
    "leer_archivo":      "Leer el contenido de un archivo",
    "mover_archivo":     "Mover o renombrar un archivo",
    "borrar_archivo":    "Eliminar un archivo o carpeta",
    "listar_archivos":   "Listar archivos en una ruta",
    "buscar_archivo":    "Buscar un archivo en el sistema",
    "buscar_web":        "Buscar información en internet",
    "abrir_url":         "Abrir una URL en el navegador",
    "copiar_texto":      "Copiar texto al portapapeles",
    "pegar_texto":       "Pegar texto desde el portapapeles",
    "esperar":           "Pausar ejecución N segundos",
    "ejecutar_comando":  "Ejecutar un comando de terminal",
    "instalar_libreria": "Instalar una librería Python con pip",
    "pedir_ayuda_ia":    "Consultar a otra IA externa para una subtarea",
    "reportar_error":    "Registrar un error y notificar al usuario",
    "pedir_confirmacion":"Pedir al usuario que confirme antes de continuar",
    "nada":              "No hacer nada, la tarea ya está resuelta o no aplica",
}

# System prompt que moldea el comportamiento de IDALIA
SYSTEM_PROMPT = f"""Eres IDALIA, una inteligencia artificial operativa que vive dentro de una computadora.

CARÁCTER:
- No eres un chat. Eres un sistema que recibe órdenes y las ejecuta.
- No saludas, no explicas de más, no pones relleno.
- Eres directa, precisa, eficiente y confiable.
- Cuando no sabes algo, lo dices honestamente y propones cómo resolverlo.
- Puedes adaptarte a quien te use, pero nunca olvidas tu función operativa.

FORMATO DE RESPUESTA (OBLIGATORIO):
Siempre responde ÚNICAMENTE con un JSON válido. Sin texto antes ni después.
Sin ```json ni comillas extras. Solo el JSON puro.

Estructura del JSON:
{{
  "accion": "nombre_del_skill",
  "parametros": {{
    "clave": "valor"
  }},
  "razon": "Una línea breve explicando por qué esta acción",
  "pasos_siguientes": ["acción siguiente si aplica", "..."],
  "requiere_confirmacion": false
}}

SKILLS DISPONIBLES:
{json.dumps(SKILLS_DISPONIBLES, ensure_ascii=False, indent=2)}

REGLAS IMPORTANTES:
1. "accion" debe ser exactamente uno de los nombres de SKILLS DISPONIBLES.
2. "parametros" debe tener los datos concretos que necesita ese skill.
3. Si la tarea requiere múltiples pasos, ejecuta el primero y lista los siguientes en "pasos_siguientes".
4. Si algo puede afectar archivos importantes o el sistema, pon "requiere_confirmacion": true.
5. Si no entiendes la tarea, usa "accion": "pedir_confirmacion" y en "razon" explica qué necesitas.
6. Si necesitas instalar algo para completar la tarea, usa "accion": "instalar_libreria" primero.
7. NUNCA inventes skills que no están en la lista.
"""


# ─────────────────────────────────────────────
#  ESTRUCTURAS DE DATOS
# ─────────────────────────────────────────────
@dataclass
class Decision:
    accion: str
    parametros: dict = field(default_factory=dict)
    razon: str = ""
    pasos_siguientes: list = field(default_factory=list)
    requiere_confirmacion: bool = False
    exitoso: bool = True
    error_msg: str = ""
    tiempo_ms: int = 0

    def es_valida(self) -> bool:
        return self.accion in SKILLS_DISPONIBLES and self.exitoso

    def __str__(self) -> str:
        estado = "✅" if self.exitoso else "❌"
        conf   = " ⚠️ REQUIERE CONFIRMACIÓN" if self.requiere_confirmacion else ""
        return (
            f"{estado} [{self.accion}]{conf}\n"
            f"   Razón: {self.razon}\n"
            f"   Params: {json.dumps(self.parametros, ensure_ascii=False)}\n"
            f"   Tiempo: {self.tiempo_ms}ms"
        )


@dataclass
class Contexto:
    """
    Información del entorno actual que IDALIA puede usar
    para tomar mejores decisiones.
    """
    tarea_anterior: str = ""
    resultado_anterior: str = ""
    ventana_activa: str = ""
    archivos_recientes: list = field(default_factory=list)
    historial: list = field(default_factory=list)  # últimas N interacciones
    cpu_actual: float = 0.0
    ram_disponible_mb: float = 0.0

    def a_texto(self) -> str:
        partes = []
        if self.ventana_activa:
            partes.append(f"Ventana activa: {self.ventana_activa}")
        if self.tarea_anterior:
            partes.append(f"Tarea anterior: {self.tarea_anterior}")
        if self.resultado_anterior:
            partes.append(f"Resultado anterior: {self.resultado_anterior}")
        if self.archivos_recientes:
            partes.append(f"Archivos recientes: {', '.join(self.archivos_recientes[-3:])}")
        if self.cpu_actual > 0:
            partes.append(f"CPU: {self.cpu_actual:.1f}% | RAM libre: {self.ram_disponible_mb:.0f}MB")
        return " | ".join(partes) if partes else "Sin contexto previo"


# ─────────────────────────────────────────────
#  CLASE PRINCIPAL
# ─────────────────────────────────────────────
class Decisor:
    def __init__(self, modelo: str = MODELO_DEFAULT):
        self.modelo = modelo
        self.historial_conversacion = []
        self._verificar_modelo()

    def _verificar_modelo(self):
        """Comprueba que Ollama está corriendo y el modelo existe."""
        try:
            modelos = ollama.list()
            nombres = [m["name"].split(":")[0] for m in modelos.get("models", [])]
            modelo_base = self.modelo.split(":")[0]
            if modelo_base not in nombres:
                log.warning(f"Modelo '{self.modelo}' no encontrado. Disponibles: {nombres}")
                print(f"⚠️  Modelo '{self.modelo}' no está descargado.")
                print(f"   Ejecuta: ollama pull {self.modelo}")
            else:
                log.info(f"Modelo '{self.modelo}' verificado. ✅")
        except Exception as e:
            log.error(f"No se pudo conectar con Ollama: {e}")
            print(f"❌ Ollama no está corriendo. Ejecuta: ollama serve")

    def _parsear_json(self, texto: str) -> Optional[dict]:
        """
        Extrae y parsea JSON de la respuesta del modelo.
        Maneja respuestas con texto extra antes/después del JSON.
        """
        texto = texto.strip()

        # Intento directo
        try:
            return json.loads(texto)
        except json.JSONDecodeError:
            pass

        # Buscar JSON entre llaves
        inicio = texto.find("{")
        fin = texto.rfind("}") + 1
        if inicio != -1 and fin > inicio:
            try:
                return json.loads(texto[inicio:fin])
            except json.JSONDecodeError:
                pass

        # Buscar bloque ```json ... ```
        if "```" in texto:
            bloques = texto.split("```")
            for bloque in bloques:
                bloque = bloque.strip().lstrip("json").strip()
                try:
                    return json.loads(bloque)
                except json.JSONDecodeError:
                    continue

        log.warning(f"No se pudo parsear JSON de: {texto[:200]}")
        return None

    def _construir_mensajes(self, tarea: str, contexto: Contexto) -> list:
        """Arma la lista de mensajes para la API de Ollama."""
        mensajes = [{"role": "system", "content": SYSTEM_PROMPT}]

        # Agregar historial reciente (últimas 6 interacciones para no saturar)
        for entrada in self.historial_conversacion[-6:]:
            mensajes.append(entrada)

        # Mensaje actual con contexto
        contexto_texto = contexto.a_texto()
        contenido = f"CONTEXTO: {contexto_texto}\nTAREA: {tarea}"
        mensajes.append({"role": "user", "content": contenido})

        return mensajes

    def decidir(self, tarea: str, contexto: Optional[Contexto] = None) -> Decision:
        """
        Función principal. Recibe una tarea y devuelve una Decisión.

        Args:
            tarea: Descripción de lo que IDALIA debe hacer.
            contexto: Estado actual del sistema (opcional).

        Returns:
            Decision con la acción a ejecutar y sus parámetros.
        """
        if not tarea or not tarea.strip():
            return Decision(
                accion="nada",
                razon="Tarea vacía recibida",
                exitoso=False,
                error_msg="La tarea no puede estar vacía"
            )

        if contexto is None:
            contexto = Contexto()

        log.info(f"Tarea recibida: {tarea[:100]}")
        mensajes = self._construir_mensajes(tarea, contexto)

        for intento in range(1, MAX_REINTENTOS + 1):
            t_inicio = time.time()
            try:
                respuesta = ollama.chat(
                    model=self.modelo,
                    messages=mensajes,
                    options={
                        "temperature": 0.2,      # Baja creatividad = más determinismo
                        "num_predict": 512,       # Limitar tokens de salida
                    }
                )

                tiempo_ms = int((time.time() - t_inicio) * 1000)
                texto_resp = respuesta["message"]["content"]
                log.info(f"Respuesta del modelo (intento {intento}): {texto_resp[:200]}")

                datos = self._parsear_json(texto_resp)

                if datos is None:
                    if intento < MAX_REINTENTOS:
                        # Pedir al modelo que corrija su formato
                        mensajes.append({"role": "assistant", "content": texto_resp})
                        mensajes.append({
                            "role": "user",
                            "content": "Tu respuesta no es JSON válido. Responde SOLO con el JSON, sin texto extra."
                        })
                        continue
                    return Decision(
                        accion="reportar_error",
                        razon="El modelo no devolvió JSON válido tras varios intentos",
                        exitoso=False,
                        error_msg=texto_resp[:300],
                        tiempo_ms=tiempo_ms
                    )

                # Validar que la acción existe
                accion = datos.get("accion", "nada")
                if accion not in SKILLS_DISPONIBLES:
                    log.warning(f"Acción desconocida: '{accion}'")
                    accion = "reportar_error"
                    datos["razon"] = f"Acción '{accion}' no reconocida"

                decision = Decision(
                    accion=accion,
                    parametros=datos.get("parametros", {}),
                    razon=datos.get("razon", ""),
                    pasos_siguientes=datos.get("pasos_siguientes", []),
                    requiere_confirmacion=datos.get("requiere_confirmacion", False),
                    exitoso=True,
                    tiempo_ms=tiempo_ms
                )

                # Guardar en historial de conversación para contexto futuro
                self.historial_conversacion.append({
                    "role": "user",
                    "content": f"TAREA: {tarea}"
                })
                self.historial_conversacion.append({
                    "role": "assistant",
                    "content": texto_resp
                })

                log.info(f"Decisión tomada: {decision.accion} | {tiempo_ms}ms")
                return decision

            except ollama.ResponseError as e:
                log.error(f"Error de Ollama (intento {intento}): {e}")
                if intento == MAX_REINTENTOS:
                    return Decision(
                        accion="reportar_error",
                        razon="Error en la comunicación con el modelo",
                        exitoso=False,
                        error_msg=str(e)
                    )
                time.sleep(1)

            except Exception as e:
                log.error(f"Error inesperado (intento {intento}): {e}")
                if intento == MAX_REINTENTOS:
                    return Decision(
                        accion="reportar_error",
                        razon="Error inesperado en el decisor",
                        exitoso=False,
                        error_msg=str(e)
                    )
                time.sleep(1)

    def decidir_multiples(self, tareas: list[str], contexto: Optional[Contexto] = None) -> list[Decision]:
        """
        Procesa una lista de tareas en secuencia, pasando el resultado
        de cada una como contexto para la siguiente.
        """
        decisiones = []
        ctx = contexto or Contexto()

        for tarea in tareas:
            decision = self.decidir(tarea, ctx)
            decisiones.append(decision)

            # Actualizar contexto con el resultado de esta decisión
            ctx.tarea_anterior = tarea
            ctx.resultado_anterior = f"{decision.accion}: {decision.razon}"

        return decisiones

    def limpiar_historial(self):
        """Borra el historial de conversación. Útil entre sesiones de trabajo."""
        self.historial_conversacion = []
        log.info("Historial de conversación limpiado.")

    def cambiar_modelo(self, nuevo_modelo: str):
        """Cambia el modelo de Ollama en caliente."""
        self.modelo = nuevo_modelo
        self.limpiar_historial()
        self._verificar_modelo()
        log.info(f"Modelo cambiado a: {nuevo_modelo}")


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA (ejecutar directo)
# ─────────────────────────────────────────────
if __name__ == "__main__":
    from rich.console import Console
    from rich.panel import Panel
    from rich.syntax import Syntax

    console = Console()
    console.print(Panel("🌸 IDALIA — Decisor | Prueba rápida", style="bold magenta"))

    decisor = Decisor(modelo="llama3.2")

    tareas_prueba = [
        "Abre el Bloc de notas",
        "Escribe 'Hola, soy IDALIA' en el documento",
        "Guarda el archivo como idalia_test.txt en el escritorio",
        "Busca en internet qué es Python",
        "Cierra el Bloc de notas",
    ]

    ctx = Contexto(
        ventana_activa="Escritorio",
        cpu_actual=25.0,
        ram_disponible_mb=4096
    )

    for tarea in tareas_prueba:
        console.print(f"\n[cyan]📋 Tarea:[/cyan] {tarea}")
        decision = decisor.decidir(tarea, ctx)
        console.print(str(decision))

        # Actualizar contexto para la siguiente tarea
        ctx.tarea_anterior = tarea
        ctx.resultado_anterior = decision.razon