"""
IDALIA — Punto de entrada principal
=====================================
Ejecuta: python idalia.py
         python idalia.py --chat
         python idalia.py --kernel
         python idalia.py --test
"""

import sys
import os
import json
import time
import argparse

# ── Verificación de dependencias antes de importar todo ──────────────────────
def verificar_dependencias():
    faltantes = []
    requeridas = ["ollama", "pyautogui", "psutil", "rich"]
    for lib in requeridas:
        try:
            __import__(lib)
        except ImportError:
            faltantes.append(lib)
    if faltantes:
        print(f"❌ Librerías faltantes: {', '.join(faltantes)}")
        print(f"   Instala con: pip install {' '.join(faltantes)}")
        sys.exit(1)

verificar_dependencias()

import psutil
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

console = Console()

# ── Raíz del proyecto (siempre absoluta)
RAIZ = os.path.dirname(os.path.abspath(__file__))

# ── Cargar configuración ──────────────────────────────────────────────────────
CONFIG_PATH = os.path.join(RAIZ, "config.json")

def cargar_config() -> dict:
    defaults = {
        "modelo":           "qwen2.5",
        "nombre_ia":        "IDALIA",
        "idioma":           "es",
        "max_tokens":       1024,
        "temperatura":      0.7,
        "estado_inicial":   "idle",
        "workspace":        "workspace/",
        "modelo_vision":    "llava",
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                datos = json.load(f)
                defaults.update(datos)
        except Exception as e:
            console.print(f"[yellow]⚠️ Error leyendo config.json: {e}[/yellow]")
    else:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(defaults, f, indent=2, ensure_ascii=False)
        console.print(f"[green]✅ config.json creado.[/green]")
    return defaults

CONFIG = cargar_config()


# ─────────────────────────────────────────────
#  HELPER OLLAMA — compatible con Python 3.14
# ─────────────────────────────────────────────
def _obtener_nombres_modelos() -> list[str]:
    """
    Extrae nombres de modelos de ollama.list() de forma segura.
    
    La librería ollama devuelve objetos distintos según la versión:
      - Versiones viejas: lista de dicts con clave "name"
      - Versiones nuevas: lista de objetos Model con atributo .model o .name
    Esta función maneja todos los casos sin crashear.
    """
    import ollama
    resultado = ollama.list()
    
    # resultado puede ser un objeto ListResponse o un dict
    modelos_raw = []
    if hasattr(resultado, "models"):
        modelos_raw = resultado.models          # objeto ListResponse
    elif isinstance(resultado, dict):
        modelos_raw = resultado.get("models", [])
    
    nombres = []
    for m in modelos_raw:
        if isinstance(m, dict):
            # formato viejo: {"name": "qwen2.5:latest", ...}
            nombre = m.get("name") or m.get("model", "")
        else:
            # formato nuevo: objeto Model con atributos
            nombre = getattr(m, "model", None) or getattr(m, "name", "") or ""
        if nombre:
            nombres.append(nombre.split(":")[0])  # quitar el tag ":latest"
    
    return nombres


# ── Verificar Ollama ──────────────────────────────────────────────────────────
def verificar_ollama() -> bool:
    try:
        nombres = _obtener_nombres_modelos()
        modelo_cfg = CONFIG["modelo"].split(":")[0]
        
        if modelo_cfg not in nombres:
            console.print(f"[yellow]⚠️  Modelo '{CONFIG['modelo']}' no encontrado.[/yellow]")
            console.print(f"[dim]   Disponibles: {', '.join(nombres) if nombres else 'ninguno'}[/dim]")
            if nombres:
                CONFIG["modelo"] = nombres[0]
                console.print(f"[green]   Usando '{CONFIG['modelo']}' en su lugar.[/green]")
            else:
                console.print(f"[cyan]   Descarga uno: ollama pull qwen2.5[/cyan]")
                return False
        return True
    except Exception as e:
        console.print(f"[red]❌ Ollama no responde: {e}[/red]")
        console.print("[cyan]   Ejecuta 'ollama serve' en otra terminal.[/cyan]")
        return False


# ── Asegurar estructura de carpetas y __init__.py ────────────────────────────
def asegurar_estructura():
    carpetas = [
        "brain", "skills", "tareas", "interfaz",
        "workspace", "workspace/archivos",
        "workspace/screenshots", "workspace/logs", "workspace/descargas"
    ]
    for carpeta in carpetas:
        os.makedirs(os.path.join(RAIZ, carpeta), exist_ok=True)

    for pkg in ["brain", "skills", "tareas", "interfaz"]:
        init = os.path.join(RAIZ, pkg, "__init__.py")
        if not os.path.exists(init):
            with open(init, "w") as f:
                f.write(f"# {pkg} package\n")


# ─────────────────────────────────────────────
#  MODO CHAT
# ─────────────────────────────────────────────
def modo_chat():
    import ollama

    console.print(Panel(
        f"[bold magenta]🌸 IDALIA — Chat[/bold magenta]\n"
        f"[dim]Modelo: {CONFIG['modelo']} | Escribe /ayuda o 'salir'[/dim]",
        border_style="magenta"
    ))

    historial = []

    system_prompt = (
        "Eres IDALIA, una IA asistente operativa que vive en la computadora del usuario. "
        "Eres directa, eficiente, un poco sarcástica pero amable. "
        "Ayudas con tareas de computadora, código, búsquedas y conversación. "
        "Respondes en español. No rellenas, vas al punto."
    )

    SALIDA   = {"salir", "exit", "quit", "adiós", "adios", "bye"}
    COMANDOS = {
        "/ayuda":   "Muestra comandos",
        "/limpiar": "Borra el historial",
        "/estado":  "CPU y RAM actual",
        "/modelos": "Lista modelos disponibles",
        "salir":    "Cierra IDALIA",
    }

    while True:
        try:
            entrada = console.input("\n[bold cyan]Tú:[/bold cyan] ").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[magenta]IDALIA:[/magenta] Hasta luego. 🌸")
            break

        if not entrada:
            continue

        if entrada.lower() in SALIDA:
            console.print("[magenta]IDALIA:[/magenta] Cerrando. 🌸")
            break

        if entrada.lower() == "/ayuda":
            for cmd, desc in COMANDOS.items():
                console.print(f"  [cyan]{cmd}[/cyan] — {desc}")
            continue

        if entrada.lower() == "/limpiar":
            historial.clear()
            console.print("[dim]Historial limpiado.[/dim]")
            continue

        if entrada.lower() == "/estado":
            cpu = psutil.cpu_percent(interval=0.5)
            ram = psutil.virtual_memory()
            console.print(
                f"  CPU: [{'red' if cpu > 80 else 'green'}]{cpu:.1f}%[/{'red' if cpu > 80 else 'green'}] | "
                f"RAM libre: {ram.available // 1024**2}MB | "
                f"Modelo: {CONFIG['modelo']}"
            )
            continue

        if entrada.lower() == "/modelos":
            try:
                nombres = _obtener_nombres_modelos()
                console.print(f"  Modelos disponibles: [cyan]{', '.join(nombres) or 'ninguno'}[/cyan]")
            except Exception as e:
                console.print(f"  [red]Error: {e}[/red]")
            continue

        historial.append({"role": "user", "content": entrada})
        console.print("[magenta]IDALIA:[/magenta] ", end="")

        try:
            respuesta_completa = ""
            stream = ollama.chat(
                model=CONFIG["modelo"],
                messages=[{"role": "system", "content": system_prompt}] + historial[-12:],
                stream=True,
                options={
                    "temperature": CONFIG.get("temperatura", 0.7),
                    "num_predict": CONFIG.get("max_tokens", 1024),
                }
            )
            for chunk in stream:
                token = chunk["message"]["content"]
                if token:
                    respuesta_completa += token
                    console.print(token, end="", markup=False)

            console.print()
            historial.append({"role": "assistant", "content": respuesta_completa})

            if len(historial) > 20:
                historial = historial[-20:]

        except Exception as e:
            console.print(f"\n[red]Error: {e}[/red]")
            if "connection" in str(e).lower():
                console.print("[dim]¿Está corriendo 'ollama serve'?[/dim]")


# ─────────────────────────────────────────────
#  MODO TEST
# ─────────────────────────────────────────────
def modo_test():
    console.print(Panel("🧪 IDALIA — Prueba de componentes", border_style="cyan"))
    resultados = []

    # Ollama — con el helper corregido
    try:
        nombres = _obtener_nombres_modelos()
        resultados.append(("Ollama", f"✅ OK — modelos: {', '.join(nombres) or 'ninguno (descarga uno)'}"))
    except Exception as e:
        resultados.append(("Ollama", f"❌ No responde: {e} — ejecuta 'ollama serve'"))

    # Módulos brain
    for modulo in ["brain.estados", "brain.memoria", "brain.decisor", "brain.kernel"]:
        try:
            __import__(modulo)
            resultados.append((modulo, "✅ OK"))
        except Exception as e:
            resultados.append((modulo, f"❌ {str(e)[:80]}"))

    # Skills
    for modulo in ["skills.motor", "skills.vision", "skills.archivos",
                   "skills.navegador", "skills.ventanas", "skills.sistema", "skills.lanzador"]:
        try:
            __import__(modulo)
            resultados.append((modulo, "✅ OK"))
        except Exception as e:
            resultados.append((modulo, f"⚠️  {str(e)[:80]}"))

    # Tareas
    for modulo in ["tareas.cola", "tareas.ejecutor"]:
        try:
            __import__(modulo)
            resultados.append((modulo, "✅ OK"))
        except Exception as e:
            resultados.append((modulo, f"❌ {str(e)[:80]}"))

    # Interfaz
    try:
        __import__("interfaz.chat")
        resultados.append(("interfaz.chat", "✅ OK"))
    except Exception as e:
        resultados.append(("interfaz.chat", f"⚠️  {str(e)[:80]}"))

    # Sistema
    try:
        cpu = psutil.cpu_percent(interval=0.5)
        ram = psutil.virtual_memory()
        resultados.append(("Sistema", f"✅ CPU:{cpu:.1f}% RAM:{ram.percent:.1f}%"))
    except Exception as e:
        resultados.append(("Sistema", f"❌ {e}"))

    tabla = Table(title="Resultados", border_style="cyan", show_header=True)
    tabla.add_column("Componente", style="bold", min_width=25)
    tabla.add_column("Estado")
    for nombre, estado in resultados:
        color = "green" if "✅" in estado else ("yellow" if "⚠️" in estado else "red")
        tabla.add_row(nombre, f"[{color}]{estado}[/{color}]")
    console.print(tabla)

    errores  = [r for r in resultados if "❌" in r[1]]
    warnings = [r for r in resultados if "⚠️" in r[1]]

    if errores:
        console.print(f"\n[red]{len(errores)} error(es) críticos.[/red]")
        for nombre, estado in errores:
            console.print(f"  [red]• {nombre}: {estado}[/red]")
    if warnings:
        console.print(f"[yellow]{len(warnings)} advertencia(s) — módulos opcionales no disponibles.[/yellow]")
    if not errores:
        console.print("\n[bold green]✅ Todo listo. Ejecuta: python idalia.py --chat[/bold green]")


# ─────────────────────────────────────────────
#  MODO KERNEL
# ─────────────────────────────────────────────
def modo_kernel():
    console.print(Panel(
        "[bold magenta]🌸 IDALIA — Kernel operativo[/bold magenta]\n"
        f"[dim]Modelo: {CONFIG['modelo']} | Ctrl+C para detener[/dim]",
        border_style="magenta"
    ))

    try:
        from brain.kernel import Kernel
        from tareas.cola  import FuenteTarea
    except ImportError as e:
        console.print(f"[red]❌ Error importando módulos: {e}[/red]")
        console.print("[dim]Ejecuta primero: python idalia.py --test[/dim]")
        sys.exit(1)

    kernel = Kernel(CONFIG)

    kernel.agregar_tarea(
        "Verifica que el sistema está operativo y reporta el estado",
        fuente=FuenteTarea.SISTEMA,
    )

    console.print("[green]✅ Kernel iniciado. Procesando tareas...[/green]")
    console.print("[dim]Presiona Ctrl+C para detener.[/dim]\n")

    kernel.iniciar(en_hilo=True)

    try:
        ciclo = 0
        while True:
            ciclo += 1
            time.sleep(2)
            est      = kernel.estado()
            cola_est = est["cola"]

            if ciclo % 5 == 0:
                console.print(
                    f"[dim][{ciclo*2:04d}s] {est['estado']} | "
                    f"✅{cola_est['completadas']} "
                    f"⏳{cola_est['pendientes']} "
                    f"❌{cola_est['fallidas']} | "
                    f"Ciclos: {est['ciclos']}[/dim]"
                )

    except KeyboardInterrupt:
        console.print("\n[yellow]🌸 Deteniendo IDALIA...[/yellow]")
        kernel.detener()
        console.print("[green]Apagada limpiamente.[/green]")


# ─────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="IDALIA — IA Asistente Personal",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modos:
  python idalia.py           → chat (por defecto)
  python idalia.py --chat    → chat interactivo
  python idalia.py --kernel  → kernel operativo
  python idalia.py --test    → prueba todos los componentes
        """
    )
    parser.add_argument("--chat",   action="store_true")
    parser.add_argument("--kernel", action="store_true")
    parser.add_argument("--test",   action="store_true")
    args = parser.parse_args()

    console.print(Panel(
        f"[bold magenta]🌸 IDALIA[/bold magenta] [dim]— IA Asistente Personal[/dim]\n"
        f"[dim]Modelo: {CONFIG['modelo']} | Python {sys.version.split()[0]}[/dim]",
        border_style="magenta"
    ))

    asegurar_estructura()

    if not args.test:
        if not verificar_ollama():
            console.print("\n[bold red]Ollama no está corriendo.[/bold red]")
            console.print("\n[cyan]Pasos para solucionarlo:[/cyan]")
            console.print("  1. Descarga Ollama de [link]https://ollama.com[/link] si no lo tienes")
            console.print("  2. Abre una terminal CMD nueva (no PowerShell)")
            console.print("  3. Escribe: [bold]ollama serve[/bold]")
            console.print("  4. Deja esa terminal abierta")
            console.print("  5. En esta terminal vuelve a correr IDALIA")
            console.print("\n  Si ya tienes Ollama pero sin modelos:")
            console.print("  [bold]ollama pull qwen2.5[/bold]  ← recomendado (4GB)")
            console.print("  [bold]ollama pull llama3.2[/bold]  ← alternativa más ligera (2GB)")
            sys.exit(1)

    if args.test:
        modo_test()
    elif args.kernel:
        modo_kernel()
    else:
        modo_chat()


if __name__ == "__main__":
    main()