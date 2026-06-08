"""
IDALIA — skills/motor.py
========================
Control físico de la computadora: mouse y teclado.
IDALIA usa este módulo para moverse por la pantalla y escribir,
igual que lo haría una persona con manos.

Requiere: pyautogui, keyboard, pyperclip
"""

import pyautogui
import pyperclip
import keyboard
import time
import math
import random
import logging
from typing import Optional, Tuple, Union
from dataclasses import dataclass

# ─────────────────────────────────────────────
#  LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    filename="idalia_motor.log",
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("motor")


# ─────────────────────────────────────────────
#  CONFIGURACIÓN GLOBAL
# ─────────────────────────────────────────────

# Seguridad: si el mouse llega a una esquina, PyAutoGUI lanza excepción
pyautogui.FAILSAFE = True

# Pausa mínima entre acciones (evita saturar el sistema)
pyautogui.PAUSE = 0.05

# Resolución de pantalla
ANCHO, ALTO = pyautogui.size()

# Velocidades de movimiento del mouse
class Velocidad:
    INSTANTANEA = 0.0    # Sin animación (comandos internos)
    RAPIDA      = 0.15   # Movimiento rápido visible
    NORMAL      = 0.35   # Movimiento natural
    LENTA       = 0.7    # Movimiento cuidadoso (precisión)

# Teclas especiales permitidas
TECLAS_ESPECIALES = {
    "enter", "esc", "escape", "tab", "space", "backspace", "delete", "del",
    "up", "down", "left", "right",
    "home", "end", "pageup", "pagedown",
    "f1","f2","f3","f4","f5","f6","f7","f8","f9","f10","f11","f12",
    "ctrl", "alt", "shift", "win", "windows", "command",
    "insert", "printscreen", "scrolllock", "pause",
    "numlock", "capslock",
    "volumeup", "volumedown", "volumemute",
}

# Combinaciones de teclado comunes
ATAJOS = {
    "copiar":          "ctrl+c",
    "pegar":           "ctrl+v",
    "cortar":          "ctrl+x",
    "deshacer":        "ctrl+z",
    "rehacer":         "ctrl+y",
    "seleccionar_todo":"ctrl+a",
    "guardar":         "ctrl+s",
    "guardar_como":    "ctrl+shift+s",
    "nuevo":           "ctrl+n",
    "abrir":           "ctrl+o",
    "cerrar":          "ctrl+w",
    "buscar":          "ctrl+f",
    "imprimir":        "ctrl+p",
    "pantalla_completa":"f11",
    "alt_tab":         "alt+tab",
    "cerrar_ventana":  "alt+f4",
    "escritorio":      "win+d",
    "explorador":      "win+e",
    "ejecutar":        "win+r",
    "captura":         "win+shift+s",
    "admin_tareas":    "ctrl+shift+esc",
}


# ─────────────────────────────────────────────
#  ESTRUCTURA DE RESULTADO
# ─────────────────────────────────────────────
@dataclass
class ResultadoMotor:
    exitoso: bool
    accion: str
    detalle: str = ""
    posicion: Optional[Tuple[int, int]] = None
    error: str = ""

    def __str__(self):
        icono = "✅" if self.exitoso else "❌"
        pos = f" | pos: {self.posicion}" if self.posicion else ""
        err = f" | ⚠️ {self.error}" if self.error else ""
        return f"{icono} [{self.accion}] {self.detalle}{pos}{err}"


# ─────────────────────────────────────────────
#  UTILIDADES INTERNAS
# ─────────────────────────────────────────────
def _dentro_de_pantalla(x: int, y: int) -> bool:
    """Verifica que las coordenadas están dentro de la pantalla."""
    margen = 5
    return margen <= x <= ANCHO - margen and margen <= y <= ALTO - margen


def _normalizar_coordenadas(x: Union[int, float], y: Union[int, float]) -> Tuple[int, int]:
    """
    Acepta coordenadas absolutas o porcentuales (0.0–1.0).
    Ej: (0.5, 0.5) = centro de pantalla.
    """
    if isinstance(x, float) and 0.0 <= x <= 1.0:
        x = int(x * ANCHO)
    if isinstance(y, float) and 0.0 <= y <= 1.0:
        y = int(y * ALTO)
    return int(x), int(y)


def _trayectoria_bezier(
    ox: int, oy: int,
    dx: int, dy: int,
    pasos: int = 20
) -> list[Tuple[int, int]]:
    """
    Genera una trayectoria curva entre dos puntos usando Bézier cuadrático.
    Imita el movimiento humano del mouse: no va en línea recta.
    """
    # Punto de control aleatorio (crea la curva)
    cx = (ox + dx) / 2 + random.randint(-80, 80)
    cy = (oy + dy) / 2 + random.randint(-80, 80)

    puntos = []
    for i in range(pasos + 1):
        t = i / pasos
        # Fórmula Bézier cuadrático: B(t) = (1-t)²P0 + 2(1-t)tP1 + t²P2
        px = (1 - t)**2 * ox + 2 * (1 - t) * t * cx + t**2 * dx
        py = (1 - t)**2 * oy + 2 * (1 - t) * t * cy + t**2 * dy
        puntos.append((int(px), int(py)))
    return puntos


def _pausa_humana(base: float = 0.05, variacion: float = 0.03):
    """Pequeña pausa aleatoria para simular latencia humana."""
    time.sleep(base + random.uniform(0, variacion))


# ─────────────────────────────────────────────
#  MÓDULO MOUSE
# ─────────────────────────────────────────────
class Mouse:
    """
    Control completo del mouse.
    IDALIA calcula trayectorias, no solo teletransporta el cursor.
    """

    @staticmethod
    def posicion() -> Tuple[int, int]:
        """Devuelve la posición actual del cursor."""
        return pyautogui.position()

    @staticmethod
    def mover(
        x: Union[int, float],
        y: Union[int, float],
        velocidad: float = Velocidad.NORMAL,
        curva: bool = True
    ) -> ResultadoMotor:
        """
        Mueve el cursor a (x, y).

        Args:
            x, y: Coordenadas absolutas o porcentuales (0.0–1.0).
            velocidad: Duración del movimiento en segundos.
            curva: Si True, usa trayectoria Bézier (más natural).
        """
        x, y = _normalizar_coordenadas(x, y)

        if not _dentro_de_pantalla(x, y):
            return ResultadoMotor(
                exitoso=False,
                accion="mouse_mover",
                error=f"Coordenadas ({x},{y}) fuera de pantalla ({ANCHO}x{ALTO})"
            )

        try:
            if velocidad == Velocidad.INSTANTANEA or not curva:
                pyautogui.moveTo(x, y, duration=velocidad)
            else:
                # Movimiento con curva Bézier
                ox, oy = pyautogui.position()
                distancia = math.hypot(dx := x - ox, dy := y - oy)
                pasos = max(10, int(distancia / 15))
                puntos = _trayectoria_bezier(ox, oy, x, y, pasos)
                demora = velocidad / len(puntos)

                for px, py in puntos:
                    pyautogui.moveTo(px, py, duration=0)
                    time.sleep(demora)

            log.info(f"Mouse movido a ({x},{y})")
            return ResultadoMotor(
                exitoso=True,
                accion="mouse_mover",
                detalle=f"Cursor en ({x},{y})",
                posicion=(x, y)
            )
        except pyautogui.FailSafeException:
            return ResultadoMotor(
                exitoso=False,
                accion="mouse_mover",
                error="FailSafe activado: mouse en esquina de pantalla"
            )
        except Exception as e:
            log.error(f"Error al mover mouse: {e}")
            return ResultadoMotor(exitoso=False, accion="mouse_mover", error=str(e))

    @staticmethod
    def click(
        x: Optional[Union[int, float]] = None,
        y: Optional[Union[int, float]] = None,
        boton: str = "left",
        doble: bool = False,
        velocidad: float = Velocidad.NORMAL
    ) -> ResultadoMotor:
        """
        Hace clic en una posición. Si no se dan coordenadas, hace clic donde está.

        Args:
            x, y: Posición. None = posición actual.
            boton: "left", "right", "middle".
            doble: True para doble clic.
            velocidad: Velocidad de movimiento previo.
        """
        try:
            if x is not None and y is not None:
                resultado_mov = Mouse.mover(x, y, velocidad)
                if not resultado_mov.exitoso:
                    return resultado_mov
                x, y = resultado_mov.posicion
            else:
                x, y = pyautogui.position()

            _pausa_humana(0.05, 0.05)  # Pequeña pausa antes de hacer clic

            if doble:
                pyautogui.doubleClick(button=boton)
                accion = f"doble_click_{boton}"
            else:
                pyautogui.click(button=boton)
                accion = f"click_{boton}"

            log.info(f"{accion} en ({x},{y})")
            return ResultadoMotor(
                exitoso=True,
                accion=accion,
                detalle=f"Clic en ({x},{y})",
                posicion=(x, y)
            )
        except Exception as e:
            log.error(f"Error al hacer clic: {e}")
            return ResultadoMotor(exitoso=False, accion="click", error=str(e))

    @staticmethod
    def click_derecho(
        x: Optional[Union[int, float]] = None,
        y: Optional[Union[int, float]] = None
    ) -> ResultadoMotor:
        """Atajo para clic derecho."""
        return Mouse.click(x, y, boton="right")

    @staticmethod
    def doble_click(
        x: Optional[Union[int, float]] = None,
        y: Optional[Union[int, float]] = None
    ) -> ResultadoMotor:
        """Atajo para doble clic."""
        return Mouse.click(x, y, doble=True)

    @staticmethod
    def scroll(
        cantidad: int,
        x: Optional[int] = None,
        y: Optional[int] = None,
        direccion: str = "vertical"
    ) -> ResultadoMotor:
        """
        Hace scroll en la pantalla.

        Args:
            cantidad: Positivo = arriba/derecha. Negativo = abajo/izquierda.
            x, y: Posición donde hacer scroll. None = posición actual.
            direccion: "vertical" o "horizontal".
        """
        try:
            if x is not None and y is not None:
                Mouse.mover(x, y, Velocidad.RAPIDA, curva=False)

            if direccion == "horizontal":
                pyautogui.hscroll(cantidad)
            else:
                pyautogui.scroll(cantidad)

            sentido = "↑" if cantidad > 0 else "↓"
            log.info(f"Scroll {sentido} {abs(cantidad)} en ({x},{y})")
            return ResultadoMotor(
                exitoso=True,
                accion="scroll",
                detalle=f"Scroll {sentido} {abs(cantidad)} unidades"
            )
        except Exception as e:
            log.error(f"Error en scroll: {e}")
            return ResultadoMotor(exitoso=False, accion="scroll", error=str(e))

    @staticmethod
    def arrastrar(
        x_inicio: int, y_inicio: int,
        x_fin: int, y_fin: int,
        velocidad: float = Velocidad.NORMAL
    ) -> ResultadoMotor:
        """
        Hace click sostenido y arrastra de un punto a otro.
        Útil para mover ventanas, seleccionar texto, etc.
        """
        try:
            Mouse.mover(x_inicio, y_inicio, Velocidad.NORMAL)
            pyautogui.mouseDown()
            time.sleep(0.1)
            Mouse.mover(x_fin, y_fin, velocidad)
            time.sleep(0.05)
            pyautogui.mouseUp()

            log.info(f"Arrastrado ({x_inicio},{y_inicio}) → ({x_fin},{y_fin})")
            return ResultadoMotor(
                exitoso=True,
                accion="arrastrar",
                detalle=f"({x_inicio},{y_inicio}) → ({x_fin},{y_fin})",
                posicion=(x_fin, y_fin)
            )
        except Exception as e:
            log.error(f"Error al arrastrar: {e}")
            return ResultadoMotor(exitoso=False, accion="arrastrar", error=str(e))

    @staticmethod
    def ir_al_centro() -> ResultadoMotor:
        """Mueve el cursor al centro exacto de la pantalla."""
        return Mouse.mover(ANCHO // 2, ALTO // 2, Velocidad.RAPIDA, curva=False)


# ─────────────────────────────────────────────
#  MÓDULO TECLADO
# ─────────────────────────────────────────────
class Teclado:
    """
    Control del teclado.
    Puede escribir texto, presionar teclas y combinarlas.
    """

    @staticmethod
    def escribir(
        texto: str,
        intervalo: float = 0.04,
        humano: bool = True
    ) -> ResultadoMotor:
        """
        Escribe un texto caracter por caracter.

        Args:
            texto: Lo que se va a escribir.
            intervalo: Tiempo entre caracteres en segundos.
            humano: Si True, agrega variación aleatoria para parecer humano.
        """
        if not texto:
            return ResultadoMotor(
                exitoso=False,
                accion="escribir",
                error="Texto vacío"
            )

        try:
            # pyautogui.typewrite no maneja bien caracteres especiales en español
            # Usamos pyperclip para texto con acentos/ñ y luego pegamos
            tiene_especiales = any(
                c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 "
                         ".,;:!?-_()[]{}'\"/\\@#$%^&*+=<>|~`\n\t"
                for c in texto
            )

            if tiene_especiales or len(texto) > 100:
                # Método clipboard: más rápido y confiable para texto largo/especial
                pyperclip.copy(texto)
                time.sleep(0.1)
                pyautogui.hotkey("ctrl", "v")
                log.info(f"Texto pegado via clipboard ({len(texto)} chars)")
            else:
                # Método caracter a caracter para texto corto
                for char in texto:
                    pyautogui.typewrite(char, interval=0)
                    if humano:
                        time.sleep(intervalo + random.uniform(-0.01, 0.02))
                    else:
                        time.sleep(intervalo)

            log.info(f"Texto escrito: '{texto[:50]}{'...' if len(texto) > 50 else ''}'")
            return ResultadoMotor(
                exitoso=True,
                accion="escribir",
                detalle=f"{len(texto)} caracteres escritos"
            )
        except Exception as e:
            log.error(f"Error al escribir: {e}")
            return ResultadoMotor(exitoso=False, accion="escribir", error=str(e))

    @staticmethod
    def tecla(
        tecla_o_combo: str,
        repeticiones: int = 1,
        pausa_entre: float = 0.1
    ) -> ResultadoMotor:
        """
        Presiona una tecla o combinación.

        Args:
            tecla_o_combo: Tecla simple ("enter") o combo ("ctrl+c").
                           También acepta alias definidos en ATAJOS.
            repeticiones: Cuántas veces presionar.
            pausa_entre: Pausa entre repeticiones.

        Ejemplos:
            Teclado.tecla("enter")
            Teclado.tecla("ctrl+c")
            Teclado.tecla("copiar")       # usa alias de ATAJOS
            Teclado.tecla("up", 3)        # flecha arriba 3 veces
        """
        # Resolver alias
        combo = ATAJOS.get(tecla_o_combo.lower(), tecla_o_combo.lower())

        try:
            for i in range(repeticiones):
                if "+" in combo:
                    # Combinación de teclas
                    partes = [p.strip() for p in combo.split("+")]
                    pyautogui.hotkey(*partes)
                else:
                    pyautogui.press(combo)

                if repeticiones > 1 and i < repeticiones - 1:
                    time.sleep(pausa_entre)

            rep_txt = f" x{repeticiones}" if repeticiones > 1 else ""
            log.info(f"Tecla presionada: {combo}{rep_txt}")
            return ResultadoMotor(
                exitoso=True,
                accion="tecla",
                detalle=f"'{combo}'{rep_txt}"
            )
        except Exception as e:
            log.error(f"Error en tecla '{combo}': {e}")
            return ResultadoMotor(exitoso=False, accion="tecla", error=str(e))

    @staticmethod
    def mantener_tecla(tecla: str, duracion: float = 0.5) -> ResultadoMotor:
        """
        Mantiene una tecla presionada por N segundos.
        Útil para scroll rápido, selección con shift, etc.
        """
        try:
            pyautogui.keyDown(tecla)
            time.sleep(duracion)
            pyautogui.keyUp(tecla)

            log.info(f"Tecla '{tecla}' mantenida {duracion}s")
            return ResultadoMotor(
                exitoso=True,
                accion="mantener_tecla",
                detalle=f"'{tecla}' por {duracion}s"
            )
        except Exception as e:
            log.error(f"Error manteniendo tecla '{tecla}': {e}")
            return ResultadoMotor(exitoso=False, accion="mantener_tecla", error=str(e))

    @staticmethod
    def seleccionar_todo() -> ResultadoMotor:
        """Atajo: Ctrl+A."""
        return Teclado.tecla("seleccionar_todo")

    @staticmethod
    def copiar() -> ResultadoMotor:
        """Atajo: Ctrl+C."""
        return Teclado.tecla("copiar")

    @staticmethod
    def pegar() -> ResultadoMotor:
        """Atajo: Ctrl+V."""
        return Teclado.tecla("pegar")

    @staticmethod
    def cortar() -> ResultadoMotor:
        """Atajo: Ctrl+X."""
        return Teclado.tecla("cortar")

    @staticmethod
    def deshacer() -> ResultadoMotor:
        """Atajo: Ctrl+Z."""
        return Teclado.tecla("deshacer")

    @staticmethod
    def guardar() -> ResultadoMotor:
        """Atajo: Ctrl+S."""
        return Teclado.tecla("guardar")

    @staticmethod
    def enter() -> ResultadoMotor:
        """Presiona Enter."""
        return Teclado.tecla("enter")

    @staticmethod
    def escape() -> ResultadoMotor:
        """Presiona Escape."""
        return Teclado.tecla("esc")

    @staticmethod
    def tab(veces: int = 1) -> ResultadoMotor:
        """Presiona Tab N veces."""
        return Teclado.tecla("tab", repeticiones=veces)


# ─────────────────────────────────────────────
#  MÓDULO PORTAPAPELES
# ─────────────────────────────────────────────
class Portapapeles:
    """Lectura y escritura del portapapeles del sistema."""

    @staticmethod
    def copiar(texto: str) -> ResultadoMotor:
        """Copia texto al portapapeles."""
        try:
            pyperclip.copy(texto)
            log.info(f"Copiado al portapapeles: '{texto[:50]}'")
            return ResultadoMotor(
                exitoso=True,
                accion="portapapeles_copiar",
                detalle=f"{len(texto)} caracteres copiados"
            )
        except Exception as e:
            return ResultadoMotor(exitoso=False, accion="portapapeles_copiar", error=str(e))

    @staticmethod
    def pegar() -> Tuple[ResultadoMotor, str]:
        """
        Lee el contenido actual del portapapeles.

        Returns:
            (ResultadoMotor, texto_copiado)
        """
        try:
            texto = pyperclip.paste()
            log.info(f"Leído del portapapeles: '{texto[:50]}'")
            return (
                ResultadoMotor(
                    exitoso=True,
                    accion="portapapeles_pegar",
                    detalle=f"{len(texto)} caracteres leídos"
                ),
                texto
            )
        except Exception as e:
            return ResultadoMotor(exitoso=False, accion="portapapeles_pegar", error=str(e)), ""

    @staticmethod
    def limpiar() -> ResultadoMotor:
        """Vacía el portapapeles."""
        return Portapapeles.copiar("")


# ─────────────────────────────────────────────
#  CLASE MOTOR (punto de entrada unificado)
# ─────────────────────────────────────────────
class Motor:
    """
    Punto de entrada principal del módulo.
    Agrupa Mouse, Teclado y Portapapeles bajo una sola interfaz.

    Uso desde el Decisor:
        motor = Motor()
        motor.ejecutar("mouse_click",   {"x": 500, "y": 300})
        motor.ejecutar("escribir",      {"texto": "Hola IDALIA"})
        motor.ejecutar("tecla",         {"tecla": "ctrl+s"})
    """

    def __init__(self):
        self.mouse       = Mouse()
        self.teclado     = Teclado()
        self.portapapeles = Portapapeles()
        self.pantalla_ancho = ANCHO
        self.pantalla_alto  = ALTO
        log.info(f"Motor iniciado. Pantalla: {ANCHO}x{ALTO}")

    def ejecutar(self, accion: str, parametros: dict) -> ResultadoMotor:
        """
        Recibe el JSON del Decisor y lo traduce a movimientos reales.

        Args:
            accion: Nombre del skill (igual que en decisor.py).
            parametros: Diccionario con los datos necesarios.

        Returns:
            ResultadoMotor con el resultado de la acción.
        """
        p = parametros  # alias corto

        try:
            # ── MOUSE ──────────────────────────────
            if accion == "mouse_mover":
                return Mouse.mover(
                    p.get("x", ANCHO // 2),
                    p.get("y", ALTO // 2),
                    p.get("velocidad", Velocidad.NORMAL),
                    p.get("curva", True)
                )

            elif accion == "mouse_click":
                return Mouse.click(
                    p.get("x"), p.get("y"),
                    p.get("boton", "left"),
                    p.get("doble", False),
                    p.get("velocidad", Velocidad.NORMAL)
                )

            elif accion == "mouse_click_derecho":
                return Mouse.click_derecho(p.get("x"), p.get("y"))

            elif accion == "mouse_doble_click":
                return Mouse.doble_click(p.get("x"), p.get("y"))

            elif accion == "mouse_scroll":
                return Mouse.scroll(
                    p.get("cantidad", -3),
                    p.get("x"), p.get("y"),
                    p.get("direccion", "vertical")
                )

            elif accion == "mouse_arrastrar":
                return Mouse.arrastrar(
                    p["x_inicio"], p["y_inicio"],
                    p["x_fin"], p["y_fin"],
                    p.get("velocidad", Velocidad.NORMAL)
                )

            # ── TECLADO ────────────────────────────
            elif accion == "escribir":
                return Teclado.escribir(
                    p.get("texto", ""),
                    p.get("intervalo", 0.04),
                    p.get("humano", True)
                )

            elif accion == "tecla":
                return Teclado.tecla(
                    p.get("tecla", "enter"),
                    p.get("repeticiones", 1),
                    p.get("pausa_entre", 0.1)
                )

            elif accion == "mantener_tecla":
                return Teclado.mantener_tecla(
                    p.get("tecla", "shift"),
                    p.get("duracion", 0.5)
                )

            # ── PORTAPAPELES ───────────────────────
            elif accion == "copiar_texto":
                return Portapapeles.copiar(p.get("texto", ""))

            elif accion == "pegar_texto":
                resultado, texto = Portapapeles.pegar()
                resultado.detalle += f" → '{texto[:30]}'"
                return resultado

            # ── UTILIDADES ─────────────────────────
            elif accion == "esperar":
                segundos = p.get("segundos", 1)
                time.sleep(segundos)
                return ResultadoMotor(
                    exitoso=True,
                    accion="esperar",
                    detalle=f"Esperé {segundos}s"
                )

            elif accion == "posicion_actual":
                x, y = Mouse.posicion()
                return ResultadoMotor(
                    exitoso=True,
                    accion="posicion_actual",
                    detalle=f"Cursor en ({x},{y})",
                    posicion=(x, y)
                )

            else:
                return ResultadoMotor(
                    exitoso=False,
                    accion=accion,
                    error=f"Acción '{accion}' no reconocida por Motor"
                )

        except KeyError as e:
            return ResultadoMotor(
                exitoso=False,
                accion=accion,
                error=f"Parámetro faltante: {e}"
            )
        except Exception as e:
            log.error(f"Error ejecutando '{accion}': {e}")
            return ResultadoMotor(exitoso=False, accion=accion, error=str(e))

    def info_pantalla(self) -> dict:
        """Devuelve información sobre la pantalla actual."""
        x, y = Mouse.posicion()
        return {
            "ancho": ANCHO,
            "alto": ALTO,
            "cursor_x": x,
            "cursor_y": y,
            "centro_x": ANCHO // 2,
            "centro_y": ALTO // 2,
        }


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA (ejecutar directo)
# ─────────────────────────────────────────────
if __name__ == "__main__":
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()
    console.print(Panel("🌸 IDALIA — Motor | Prueba rápida", style="bold magenta"))

    motor = Motor()

    # Info de pantalla
    info = motor.info_pantalla()
    tabla = Table(title="Pantalla detectada")
    tabla.add_column("Propiedad", style="cyan")
    tabla.add_column("Valor", style="green")
    for k, v in info.items():
        tabla.add_row(k, str(v))
    console.print(tabla)

    # Pruebas básicas (sin mover el mouse demasiado)
    pruebas = [
        ("posicion_actual",    {}),
        ("mouse_mover",        {"x": 0.5, "y": 0.5, "velocidad": 0.3}),  # centro de pantalla
        ("esperar",            {"segundos": 0.5}),
        ("copiar_texto",       {"texto": "IDALIA operativa ✅"}),
        ("pegar_texto",        {}),
    ]

    for accion, params in pruebas:
        resultado = motor.ejecutar(accion, params)
        console.print(f"  {resultado}")
        time.sleep(0.3)

    console.print("\n[bold green]Motor OK. IDALIA lista para operar.[/bold green]")