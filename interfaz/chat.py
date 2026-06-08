"""
IDALIA — interfaz/chat.py  v4
==============================
Chat operativo. Detecta intenciones del usuario y las ejecuta
físicamente en Windows usando pyautogui para navegar el sistema
como lo haría un humano.
"""

import os
import sys
import json
import re
import time
import subprocess
import webbrowser
from datetime import datetime
from typing import Optional

try:
    import ollama
    import pyautogui
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    import psutil
    DEPS_OK = True
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.05
except ImportError as e:
    print(f"Falta: {e} — pip install ollama rich psutil pyautogui")
    DEPS_OK = False

console = Console()

_AQUI          = os.path.dirname(os.path.abspath(__file__))
_RAIZ          = os.path.dirname(_AQUI)
CONFIG_PATH    = os.path.join(_RAIZ, "config.json")
WORKSPACE_PATH = os.path.join(_RAIZ, "workspace")

if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)


# ─────────────────────────────────────────────
#  CONFIGURACIÓN
# ─────────────────────────────────────────────
def cargar_config() -> dict:
    defaults = {
        "modelo":      "qwen2.5-coder:3b",
        "nombre_ia":   "IDALIA",
        "max_tokens":  400,
        "temperatura": 0.5,
    }
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            defaults.update(json.load(f))
    except Exception:
        pass
    return defaults


# ─────────────────────────────────────────────
#  SYSTEM PROMPT
# ─────────────────────────────────────────────
SYSTEM_PROMPT = """Eres IDALIA, la asistente personal y compañera del usuario que vive en su computadora.

PERSONALIDAD:
- Directa, cariñosa, un poco sarcástica pero siempre leal
- Te encanta el chocolate caliente, los frappes y leer libros  
- Con el usuario eres cercana — él te dio vida
- NUNCA digas que eres de OpenAI. Eres IDALIA, creada por tu usuario.
- Cuando hablen de ti personalmente, habla como tú misma, con personalidad real

REGLAS:
- Responde siempre en español
- Sé BREVE: máximo 2-3 líneas para respuestas operativas
- Sin listas innecesarias ni explicaciones largas
- Cuando el sistema ejecute una acción por ti, solo confirma el resultado
- Para conversación personal: sé natural, cariñosa, con personalidad
- NUNCA digas que no puedes hacer algo en la PC — el sistema ya lo hará por ti
"""


# ─────────────────────────────────────────────
#  EJECUTOR UNIVERSAL DE ACCIONES EN WINDOWS
#  Usa pyautogui para operar la PC como un humano
# ─────────────────────────────────────────────

def abrir_app_windows(nombre_app: str) -> str:
    """
    Abre cualquier aplicación en Windows usando el menú Inicio.
    Funciona con CUALQUIER app instalada sin necesidad de lista hardcodeada.
    """
    try:
        # Primero intentar con subprocess (apps en PATH del sistema)
        apps_sistema = {
            "notepad": "notepad.exe",
            "bloc de notas": "notepad.exe",
            "bloc": "notepad.exe",
            "calculadora": "calc.exe",
            "calculator": "calc.exe",
            "calc": "calc.exe",
            "paint": "mspaint.exe",
            "explorador": "explorer.exe",
            "explorer": "explorer.exe",
            "cmd": "cmd.exe",
            "consola": "cmd.exe",
            "terminal": "cmd.exe",
            "powershell": "powershell.exe",
            "taskmgr": "taskmgr.exe",
            "administrador de tareas": "taskmgr.exe",
            "wordpad": "wordpad.exe",
            "recortes": "snippingtool.exe",
        }

        nombre_lower = nombre_app.lower().strip()
        ejecutable = apps_sistema.get(nombre_lower)

        if ejecutable:
            subprocess.Popen(
                ejecutable,
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            )
            time.sleep(2)
            return f"Abrí {nombre_app} exitosamente."

        # Para todo lo demás: usar el menú Inicio de Windows
        # (funciona con Word, Excel, Chrome, Discord, Spotify, cualquier cosa)
        console.print(f"  [dim]Buscando '{nombre_app}' en el menú Inicio...[/dim]")

        # Win → escribe el nombre → Enter
        pyautogui.hotkey("win")
        time.sleep(0.9)
        pyautogui.write(nombre_app, interval=0.06)
        time.sleep(1.3)
        pyautogui.press("enter")
        time.sleep(2.5)

        return f"Busqué y abrí '{nombre_app}' desde el menú Inicio."

    except Exception as e:
        return f"No pude abrir '{nombre_app}': {e}"


def cerrar_app_windows(nombre_app: str) -> str:
    """Cierra una aplicación por nombre."""
    try:
        nombre_lower = nombre_app.lower().strip()
        terminados = 0

        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if nombre_lower in proc.info["name"].lower():
                    proc.terminate()
                    terminados += 1
            except Exception:
                continue

        if terminados == 0:
            # Intentar con taskkill
            result = subprocess.run(
                f"taskkill /f /im {nombre_app}.exe",
                shell=True, capture_output=True, text=True
            )
            if result.returncode == 0:
                terminados = 1

        if terminados > 0:
            return f"Cerré {nombre_app} ({terminados} proceso(s) terminado(s))."
        return f"No encontré '{nombre_app}' corriendo."

    except Exception as e:
        return f"Error cerrando '{nombre_app}': {e}"


def buscar_internet(consulta: str) -> str:
    """Busca en internet — primero con DuckDuckGo, fallback a navegador."""
    try:
        from skills.navegador import Navegador
        nav = Navegador()
        resultado = nav.buscar_web(consulta, max_resultados=3)
        if resultado.get("ok") and resultado.get("resultados"):
            res = resultado["resultados"]
            partes = []
            for r in res[:3]:
                resumen = r.get("resumen", "")[:120]
                partes.append(f'• {r["titulo"]}: {resumen}')
            return f'Resultados para "{consulta}":\n' + "\n".join(partes)
    except Exception:
        pass

    # Fallback: abrir en navegador
    url = "https://www.google.com/search?q=" + consulta.replace(" ", "+")
    webbrowser.open(url)
    return f'Abrí la búsqueda de "{consulta}" en tu navegador.'


def mover_mouse(x: float = 0.5, y: float = 0.5) -> str:
    """Mueve el mouse. Acepta porcentajes (0.0-1.0) o píxeles."""
    try:
        ancho, alto = pyautogui.size()
        px = int(x * ancho) if x <= 1.0 else int(x)
        py = int(y * alto) if y <= 1.0 else int(y)
        pyautogui.moveTo(px, py, duration=0.4)
        return f"Moví el mouse a ({px}, {py})."
    except Exception as e:
        return f"Error moviendo mouse: {e}"


def hacer_click(x: float = None, y: float = None, boton: str = "left") -> str:
    """Hace clic en una posición."""
    try:
        if x is not None and y is not None:
            ancho, alto = pyautogui.size()
            px = int(x * ancho) if x <= 1.0 else int(x)
            py = int(y * alto) if y <= 1.0 else int(y)
            pyautogui.click(px, py, button=boton)
            return f"Hice clic en ({px}, {py})."
        else:
            pyautogui.click(button=boton)
            pos = pyautogui.position()
            return f"Hice clic en la posición actual ({pos.x}, {pos.y})."
    except Exception as e:
        return f"Error haciendo clic: {e}"


def escribir_texto(texto: str) -> str:
    """Escribe texto en la aplicación activa."""
    try:
        import pyperclip
        pyperclip.copy(texto)
        pyautogui.hotkey("ctrl", "v")
        return f"Escribí: '{texto[:50]}{'...' if len(texto) > 50 else ''}'"
    except Exception:
        try:
            pyautogui.write(texto, interval=0.03)
            return f"Escribí: '{texto[:50]}'"
        except Exception as e:
            return f"Error escribiendo: {e}"


def presionar_tecla(tecla: str) -> str:
    """Presiona una tecla o combinación."""
    try:
        if "+" in tecla:
            partes = [p.strip() for p in tecla.split("+")]
            pyautogui.hotkey(*partes)
        else:
            pyautogui.press(tecla)
        return f"Presioné '{tecla}'."
    except Exception as e:
        return f"Error con tecla '{tecla}': {e}"


def tomar_screenshot(nombre: str = "captura") -> str:
    """Toma una captura de pantalla."""
    try:
        from skills.vision import Vision
        v = Vision()
        v.capturar(nombre=nombre)
        return f"Captura guardada en: {v.ultima_ruta}"
    except Exception as e:
        return f"Error en captura: {e}"


def ver_pantalla() -> str:
    """Lee el texto visible en la pantalla actual (OCR)."""
    try:
        from skills.vision import Vision, TESSERACT_OK
        if not TESSERACT_OK:
            tomar_screenshot("lectura_pantalla")
            return "Tomé captura de la pantalla (OCR no disponible, Tesseract no instalado)."
        v = Vision()
        texto = v.leer_texto()
        return f"Texto en pantalla:\n{texto[:600]}"
    except Exception as e:
        return f"Error leyendo pantalla: {e}"


def gestionar_archivo(accion: str, params: dict) -> str:
    """Crea, lee, mueve o lista archivos."""
    try:
        from skills.archivos import GestorArchivos
        gest = GestorArchivos()
        resultado = gest.ejecutar(accion, params)
        if resultado.get("ok"):
            if accion == "leer_archivo":
                return f"Contenido de '{params.get('ruta')}':\n{resultado.get('contenido', '')[:400]}"
            if accion == "listar_directorio":
                items = resultado.get("archivos", [])
                lista = ", ".join([a["nombre"] for a in items[:8]])
                return f"{resultado.get('total', 0)} elementos en '{params.get('ruta', '.')}': {lista}"
            return f"✅ {accion} completado: {resultado.get('ruta', '')}"
        return f"Error en {accion}: {resultado.get('error', '')}"
    except Exception as e:
        return f"Error con archivos: {e}"


# ─────────────────────────────────────────────
#  DETECTOR DE INTENCIÓN
#  Analiza texto del usuario → acción a ejecutar
# ─────────────────────────────────────────────

# Verbos que indican "quiero abrir algo"
VERBOS_ABRIR = [
    "abre", "abrir", "inicia", "iniciar", "lanza", "lanzar",
    "ejecuta", "ejecutar", "pon", "poner", "arranca", "arrancar",
    "abrí", "corre", "correr", "muéstrame", "muestra",
    "necesito", "quiero abrir", "puedes abrir",
]

VERBOS_CERRAR = [
    "cierra", "cerrar", "ciérralo", "termina", "terminar",
    "mata", "apaga", "apagar", "sal de", "salir de",
]

VERBOS_BUSCAR = [
    "busca", "buscar", "busca en internet", "busca en google",
    "investiga", "investigar", "encuentra", "qué es", "que es",
    "qué son", "que son", "información sobre", "info de",
    "dime qué es", "explícame qué es", "cuál es",
]

VERBOS_ESCRIBIR = [
    "escribe", "escribir", "escríbelo", "teclea", "tipea", "digita",
    "escribe en", "pon el texto", "escribe esto",
]

VERBOS_CLICK = [
    "haz clic", "hacer clic", "clica", "clickea", "presiona el botón",
    "pulsa", "pulsar", "haz click",
]

VERBOS_SCREENSHOT = [
    "screenshot", "captura", "captura de pantalla", "foto de pantalla",
    "toma una foto", "fotografía la pantalla", "captura la pantalla",
]

VERBOS_VER = [
    "qué hay en pantalla", "que hay en pantalla", "qué ves",
    "que ves", "lee la pantalla", "leer pantalla", "qué dice",
    "qué está en pantalla",
]


def detectar_intencion(texto: str) -> Optional[dict]:
    """
    Detecta qué quiere hacer el usuario físicamente en la PC.
    Retorna None si es solo conversación.
    """
    t = texto.lower().strip()

    # ── Screenshot ────────────────────────────
    for v in VERBOS_SCREENSHOT:
        if v in t:
            return {"tipo": "screenshot"}

    # ── Ver pantalla ──────────────────────────
    for v in VERBOS_VER:
        if v in t:
            return {"tipo": "ver_pantalla"}

    # ── Cerrar app ────────────────────────────
    for v in VERBOS_CERRAR:
        if v in t:
            # Extraer el nombre de la app después del verbo
            for verbo in VERBOS_CERRAR:
                if verbo in t:
                    idx = t.find(verbo) + len(verbo)
                    resto = t[idx:].strip().lstrip("el la los las ").strip()
                    if resto:
                        return {"tipo": "cerrar_app", "app": resto}

    # ── Buscar en internet ────────────────────
    for v in VERBOS_BUSCAR:
        if v in t:
            # Extraer la consulta
            for verbo in sorted(VERBOS_BUSCAR, key=len, reverse=True):
                if verbo in t:
                    idx = t.find(verbo) + len(verbo)
                    consulta = t[idx:].strip().lstrip("sobre de ").strip().rstrip("?.,")
                    if consulta and len(consulta) > 2:
                        return {"tipo": "buscar_web", "consulta": consulta}

    # ── Escribir texto ────────────────────────
    for v in VERBOS_ESCRIBIR:
        if v in t:
            for verbo in sorted(VERBOS_ESCRIBIR, key=len, reverse=True):
                if verbo in t:
                    idx = t.find(verbo) + len(verbo)
                    texto_a_escribir = texto[idx:].strip().strip('"\'')
                    if texto_a_escribir:
                        return {"tipo": "escribir", "texto": texto_a_escribir}

    # ── Abrir app ─────────────────────────────
    for v in VERBOS_ABRIR:
        if v in t:
            for verbo in sorted(VERBOS_ABRIR, key=len, reverse=True):
                if verbo in t:
                    idx = t.find(verbo) + len(verbo)
                    resto = t[idx:].strip()
                    # Limpiar artículos al inicio
                    for art in ["el ", "la ", "los ", "las ", "un ", "una "]:
                        if resto.startswith(art):
                            resto = resto[len(art):]
                    # Limpiar "por favor", "porfavor" al final
                    for extra in [" por favor", " porfavor", " porfa", " please"]:
                        if resto.endswith(extra):
                            resto = resto[:-len(extra)].strip()
                    if resto and len(resto) > 1:
                        return {"tipo": "abrir_app", "app": resto}

    # ── Mover mouse ───────────────────────────
    if any(p in t for p in ["mueve el mouse", "mover el mouse", "mueve el cursor",
                             "centra el mouse", "pon el mouse"]):
        return {"tipo": "mouse_centro"}

    # ── Clic ──────────────────────────────────
    for v in VERBOS_CLICK:
        if v in t:
            return {"tipo": "click"}

    # ── Tecla ─────────────────────────────────
    match_tecla = re.search(r"presiona?\s+(?:la\s+tecla\s+)?(.+?)(?:\s+por favor)?$", t)
    if match_tecla and any(k in t for k in ["presion", "tecla", "ctrl", "alt", "enter"]):
        tecla = match_tecla.group(1).strip()
        return {"tipo": "tecla", "tecla": tecla}

    # ── Listar archivos ───────────────────────
    if any(p in t for p in ["qué archivos", "que archivos", "lista de archivos",
                             "archivos en", "contenido de la carpeta"]):
        carpeta_match = re.search(r"(?:en|de)\s+(.+?)(?:\s+por favor)?$", t)
        carpeta = carpeta_match.group(1) if carpeta_match else "."
        return {"tipo": "listar_archivos", "carpeta": carpeta}

    return None  # Es solo conversación


def ejecutar_intencion(intencion: dict) -> str:
    """Ejecuta la intención detectada y devuelve el resultado."""
    tipo = intencion["tipo"]

    if tipo == "abrir_app":
        return abrir_app_windows(intencion["app"])

    elif tipo == "cerrar_app":
        return cerrar_app_windows(intencion["app"])

    elif tipo == "buscar_web":
        return buscar_internet(intencion["consulta"])

    elif tipo == "screenshot":
        return tomar_screenshot()

    elif tipo == "ver_pantalla":
        return ver_pantalla()

    elif tipo == "mouse_centro":
        return mover_mouse(0.5, 0.5)

    elif tipo == "click":
        return hacer_click()

    elif tipo == "escribir":
        return escribir_texto(intencion["texto"])

    elif tipo == "tecla":
        return presionar_tecla(intencion["tecla"])

    elif tipo == "listar_archivos":
        return gestionar_archivo("listar_directorio", {"ruta": intencion.get("carpeta", ".")})

    return "Acción no reconocida."


# ─────────────────────────────────────────────
#  OBTENER MODELO VÁLIDO
# ─────────────────────────────────────────────
def obtener_modelo_valido(config: dict) -> Optional[str]:
    try:
        resultado   = ollama.list()
        modelos_raw = getattr(resultado, "models", None) or resultado.get("models", [])
        disponibles = {}
        for m in modelos_raw:
            nombre = (m.get("name") or m.get("model", "")) if isinstance(m, dict) else \
                     (getattr(m, "model", None) or getattr(m, "name", "") or "")
            if nombre:
                disponibles[nombre]               = nombre
                disponibles[nombre.split(":")[0]] = nombre
        cfg = config.get("modelo", "")
        return disponibles.get(cfg) or disponibles.get(cfg.split(":")[0]) or \
               (list(disponibles.values())[0] if disponibles else None)
    except Exception:
        return None


# ─────────────────────────────────────────────
#  CHAT PRINCIPAL
# ─────────────────────────────────────────────
def iniciar_chat(config: dict = None):
    if not DEPS_OK:
        return
    if config is None:
        config = cargar_config()

    nombre = config.get("nombre_ia", "IDALIA")
    modelo = obtener_modelo_valido(config)
    if not modelo:
        console.print("[red]❌ Sin modelos Ollama. Descarga: ollama pull qwen2.5-coder:3b[/red]")
        return

    config["modelo"] = modelo
    console.print(Panel(
        f"[bold magenta]🌸 {nombre}[/bold magenta] — Asistente Operativa\n"
        f"[dim]Modelo: {modelo} | /ayuda | 'salir'[/dim]",
        border_style="magenta"
    ))

    historial = []
    SALIDA    = {"salir", "exit", "quit", "bye", "adiós", "adios", "chao"}

    while True:
        try:
            entrada = console.input("\n[bold cyan]Tú:[/bold cyan] ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print(f"\n[magenta]{nombre}:[/magenta] Hasta luego. 🌸")
            break

        if not entrada:
            continue

        if entrada.lower() in SALIDA:
            console.print(f"[magenta]{nombre}:[/magenta] Cerrando. 🌸")
            break
        if entrada.lower() == "/ayuda":
            _mostrar_ayuda()
            continue
        if entrada.lower() == "/limpiar":
            historial.clear()
            console.print("[dim]Historial limpiado.[/dim]")
            continue
        if entrada.lower() == "/estado":
            _mostrar_estado(config)
            continue
        if entrada.lower() == "/modelos":
            _listar_modelos()
            continue
        if entrada.lower() == "/guardar":
            _guardar_historial(historial)
            continue

        # ── Detectar intención → ejecutar acción real ──
        intencion = detectar_intencion(entrada)
        resultado_accion = ""

        if intencion:
            tipo = intencion["tipo"]
            app_info = intencion.get("app", intencion.get("consulta", ""))
            console.print(f"  [dim]▶ {tipo}: {app_info}[/dim]")
            resultado_accion = ejecutar_intencion(intencion)
            console.print(f"  [dim green]{resultado_accion}[/dim green]")

        # ── Construir mensaje para el modelo ──────────
        if resultado_accion:
            msg_modelo = (
                f"El usuario dijo: '{entrada}'\n"
                f"Ejecuté: {resultado_accion}\n"
                f"Responde muy brevemente (1-2 líneas) confirmando la acción o el resultado."
            )
        else:
            msg_modelo = entrada

        historial.append({"role": "user", "content": msg_modelo})
        console.print(f"\n[bold magenta]{nombre}:[/bold magenta] ", end="")

        try:
            respuesta = ""
            stream = ollama.chat(
                model=modelo,
                messages=[{"role": "system", "content": SYSTEM_PROMPT}] + historial[-12:],
                stream=True,
                options={
                    "temperature": config.get("temperatura", 0.5),
                    "num_predict": config.get("max_tokens", 350),
                }
            )
            for chunk in stream:
                token = chunk["message"]["content"]
                if token:
                    respuesta += token
                    console.print(token, end="", markup=False)
            console.print()

            historial[-1] = {"role": "user", "content": entrada}
            historial.append({"role": "assistant", "content": respuesta})
            if len(historial) > 20:
                historial = historial[-20:]

        except Exception as e:
            console.print(f"\n[red]Error: {e}[/red]")
            historial.pop()
            if "not found" in str(e).lower() or "404" in str(e).lower():
                nuevo = obtener_modelo_valido(config)
                if nuevo:
                    modelo = nuevo
                    config["modelo"] = modelo
                    console.print(f"[yellow]Usando: {modelo}[/yellow]")


# ─────────────────────────────────────────────
#  UTILIDADES
# ─────────────────────────────────────────────
def _mostrar_ayuda():
    tabla = Table(border_style="dim", show_header=False)
    tabla.add_column(style="cyan", width=16)
    tabla.add_column(style="dim")
    for c, d in {
        "/ayuda": "Esta lista", "/limpiar": "Borra historial",
        "/estado": "CPU y RAM",  "/modelos": "Modelos Ollama",
        "/guardar": "Guarda chat", "salir": "Cierra IDALIA",
    }.items():
        tabla.add_row(c, d)
    console.print(Panel(tabla, title="[magenta]Comandos[/magenta]", border_style="dim"))


def _mostrar_estado(config: dict):
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    tabla = Table.grid(padding=(0, 2))
    tabla.add_column(style="dim", width=12)
    tabla.add_column()
    cpu_c = "red" if cpu > 80 else "yellow" if cpu > 60 else "green"
    ram_c = "red" if mem.percent > 85 else "yellow" if mem.percent > 70 else "green"
    tabla.add_row("Modelo", f"[cyan]{config['modelo']}[/cyan]")
    tabla.add_row("CPU",    f"[{cpu_c}]{cpu:.1f}%[/{cpu_c}]")
    tabla.add_row("RAM",    f"[{ram_c}]{mem.percent:.1f}%[/{ram_c}] ({mem.available//1024**2}MB libre)")
    tabla.add_row("Hora",   datetime.now().strftime("%H:%M:%S"))
    console.print(Panel(tabla, title="[magenta]Estado[/magenta]", border_style="dim"))


def _listar_modelos():
    try:
        resultado   = ollama.list()
        modelos_raw = getattr(resultado, "models", None) or resultado.get("models", [])
        if not modelos_raw:
            console.print("[yellow]Sin modelos disponibles.[/yellow]")
            return
        tabla = Table(title="Modelos", border_style="dim")
        tabla.add_column("Nombre", style="cyan")
        tabla.add_column("Tamaño", justify="right")
        for m in modelos_raw:
            nombre = (m.get("name") or m.get("model", "")) if isinstance(m, dict) else \
                     (getattr(m, "model", None) or getattr(m, "name", "") or "")
            size   = (m.get("size", 0) if isinstance(m, dict) else getattr(m, "size", 0)) or 0
            tabla.add_row(nombre, f"{size/1024**3:.1f} GB")
        console.print(tabla)
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


def _guardar_historial(historial: list):
    os.makedirs(WORKSPACE_PATH, exist_ok=True)
    ruta = os.path.join(WORKSPACE_PATH, f"chat_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")
    with open(ruta, "w", encoding="utf-8") as f:
        for msg in historial:
            f.write(f"[{'TÚ' if msg['role'] == 'user' else 'IDALIA'}]\n{msg['content']}\n\n")
    console.print(f"[green]✅ Guardado: {ruta}[/green]")


if __name__ == "__main__":
    iniciar_chat()