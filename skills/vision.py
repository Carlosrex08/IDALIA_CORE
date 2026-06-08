"""
IDALIA — skills/vision.py
==========================
Módulo de visión: captura de pantalla, OCR y análisis visual.

Requiere (opcionales, IDALIA avisará si faltan):
  - pytesseract + Tesseract-OCR instalado en el sistema
  - ollama con un modelo visual (llava, moondream, llava-phi3)
"""

import os
import time
import base64
import json
import io
from datetime import datetime
from pathlib import Path
from typing import Optional

import pyautogui
from PIL import Image, ImageGrab, ImageEnhance, ImageFilter

# ── OCR opcional — no rompe si no está instalado ─────────────────────────────
try:
    import pytesseract
    TESSERACT_OK = True
except ImportError:
    TESSERACT_OK = False

# ── pygetwindow opcional ──────────────────────────────────────────────────────
try:
    import pygetwindow as gw
    PYGETWINDOW_OK = True
except ImportError:
    PYGETWINDOW_OK = False

# ─────────────────────────────────────────────
#  CONFIGURACIÓN
# ─────────────────────────────────────────────
# Ruta del proyecto (absoluta, sin importar desde dónde se ejecute)
_RAIZ = Path(os.path.dirname(os.path.abspath(__file__))).parent
SCREENSHOT_DIR = _RAIZ / "workspace" / "screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

# Leer config.json para modelo de visión
_CONFIG = {}
try:
    with open(_RAIZ / "config.json", encoding="utf-8") as _f:
        _CONFIG = json.load(_f)
except Exception:
    pass

MODELO_VISION = _CONFIG.get("modelo_vision", "llava")  # FIX: no hardcodear

# Resolución de pantalla
ANCHO, ALTO = pyautogui.size()


# ─────────────────────────────────────────────
#  CLASE PRINCIPAL
# ─────────────────────────────────────────────
class Vision:
    """
    Módulo de visión de IDALIA.
    Captura pantalla, extrae texto (OCR) y analiza con IA visual.
    """

    def __init__(self):
        self.ultima_captura: Optional[Image.Image] = None
        self.ultima_ruta: Optional[Path] = None
        self.contador = 0

        if not TESSERACT_OK:
            print(
                "[Vision] ⚠️  pytesseract no instalado. OCR no disponible.\n"
                "          Instala con: pip install pytesseract\n"
                "          + Tesseract-OCR: https://github.com/UB-Mannheim/tesseract/wiki"
            )

    # ──────────────────────────────────────────
    #  1. CAPTURA DE PANTALLA
    # ──────────────────────────────────────────
    def capturar(
        self,
        region=None,
        guardar: bool = True,
        nombre: str = None
    ) -> Image.Image:
        """
        Captura toda la pantalla o una región.

        Args:
            region: (x, y, ancho, alto) o None para pantalla completa
            guardar: Si True, guarda en workspace/screenshots/
            nombre: Nombre del archivo sin extensión

        Returns:
            Objeto PIL Image
        """
        if region:
            x, y, w, h = region
            img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        else:
            img = ImageGrab.grab()

        self.ultima_captura = img
        self.contador += 1

        if guardar:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            nombre_archivo = nombre or f"captura_{ts}_{self.contador}"
            ruta = SCREENSHOT_DIR / f"{nombre_archivo}.png"
            img.save(ruta)
            self.ultima_ruta = ruta

        return img

    def capturar_ventana_activa(self) -> Image.Image:
        """Captura solo la ventana actualmente enfocada."""
        if PYGETWINDOW_OK:
            try:
                ventana = gw.getActiveWindow()
                if ventana:
                    region = (ventana.left, ventana.top, ventana.width, ventana.height)
                    return self.capturar(region=region, guardar=True, nombre="ventana_activa")
            except Exception as e:
                print(f"[Vision] Error capturando ventana activa: {e}")
        return self.capturar()  # fallback pantalla completa

    # ──────────────────────────────────────────
    #  2. OCR — LEER TEXTO
    # ──────────────────────────────────────────
    def leer_texto(
        self,
        imagen: Optional[Image.Image] = None,
        region=None,
        idioma: str = "spa+eng",
        mejorar: bool = True
    ) -> str:
        """
        Extrae texto de una imagen con Tesseract OCR.

        Args:
            imagen: PIL Image (si None, captura ahora)
            region: Capturar solo esta región (x, y, w, h)
            idioma: Idiomas Tesseract (spa=español, eng=inglés)
            mejorar: Preprocesar imagen para mejor resultado

        Returns:
            Texto extraído, o mensaje de error si OCR no está disponible
        """
        # FIX: verificar que Tesseract esté disponible
        if not TESSERACT_OK:
            return "[OCR no disponible — instala pytesseract y Tesseract-OCR]"

        if imagen is None:
            imagen = self.capturar(region=region, guardar=False)

        if mejorar:
            imagen = self._preprocesar_para_ocr(imagen)

        try:
            config_tess = "--oem 3 --psm 6"
            texto = pytesseract.image_to_string(imagen, lang=idioma, config=config_tess)
            return texto.strip()
        except Exception as e:
            print(f"[Vision] Error OCR: {e}")
            return f"[Error OCR: {e}]"

    def leer_texto_region(self, x: int, y: int, ancho: int, alto: int) -> str:
        """Atajo: leer texto de una región de pantalla."""
        return self.leer_texto(region=(x, y, ancho, alto))

    def _preprocesar_para_ocr(self, img: Image.Image) -> Image.Image:
        """Mejora la imagen para que Tesseract lea mejor."""
        img = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
        img = img.convert("L")
        img = ImageEnhance.Contrast(img).enhance(2.0)
        img = img.filter(ImageFilter.SHARPEN)
        return img

    # ──────────────────────────────────────────
    #  3. BUSCAR IMAGEN EN PANTALLA
    # ──────────────────────────────────────────
    def buscar_imagen(
        self,
        ruta_template: str,
        confianza: float = 0.8,
        region=None,
        timeout: float = 5.0
    ) -> Optional[tuple]:
        """
        Busca un template de imagen dentro de la pantalla.

        Returns:
            (x, y) del centro si se encontró, o None
        """
        if not Path(ruta_template).exists():
            print(f"[Vision] Template no encontrado: {ruta_template}")
            return None

        inicio = time.time()
        while time.time() - inicio < timeout:
            try:
                ubicacion = pyautogui.locateOnScreen(
                    ruta_template,
                    confidence=confianza,
                    region=region
                )
                if ubicacion:
                    centro = pyautogui.center(ubicacion)
                    return (centro.x, centro.y)
            except pyautogui.ImageNotFoundException:
                pass
            except Exception as e:
                print(f"[Vision] Error buscando imagen: {e}")
                break
            time.sleep(0.5)

        return None

    def esperar_imagen(
        self,
        ruta_template: str,
        timeout: float = 10.0,
        confianza: float = 0.8
    ) -> Optional[tuple]:
        """Espera hasta que una imagen aparezca en pantalla."""
        return self.buscar_imagen(ruta_template, confianza=confianza, timeout=timeout)

    # ──────────────────────────────────────────
    #  4. DETECTAR CAMBIOS EN PANTALLA
    # ──────────────────────────────────────────
    def pantalla_cambio(self, intervalo: float = 0.5, region=None) -> bool:
        """Detecta si la pantalla cambió entre dos capturas."""
        antes   = self.capturar(region=region, guardar=False)
        time.sleep(intervalo)
        despues = self.capturar(region=region, guardar=False)
        diff    = self._diferencia_imagenes(antes, despues)
        return diff > 5.0

    def _diferencia_imagenes(self, img1: Image.Image, img2: Image.Image) -> float:
        """Porcentaje de diferencia entre dos imágenes."""
        if img1.size != img2.size:
            img2 = img2.resize(img1.size)
        arr1 = list(img1.convert("RGB").getdata())
        arr2 = list(img2.convert("RGB").getdata())
        diferencias  = sum(abs(a - b) for p1, p2 in zip(arr1, arr2) for a, b in zip(p1, p2))
        max_posible  = len(arr1) * 3 * 255
        return (diferencias / max_posible) * 100 if max_posible > 0 else 0.0

    # ──────────────────────────────────────────
    #  5. ANÁLISIS CON IA VISUAL
    # ──────────────────────────────────────────
    def analizar_con_ia(
        self,
        pregunta: str,
        imagen: Optional[Image.Image] = None,
        region=None
    ) -> str:
        """
        Envía una captura al modelo de visión de Ollama para análisis.

        Requiere un modelo con visión: llava, llava-phi3, moondream.
        El modelo se lee de config.json → "modelo_vision".
        """
        import ollama

        if imagen is None:
            imagen = self.capturar(region=region, guardar=True)

        # Convertir imagen a bytes para Ollama
        buffer = io.BytesIO()
        imagen.save(buffer, format="PNG")
        datos_imagen = buffer.getvalue()

        try:
            respuesta = ollama.chat(
                model=MODELO_VISION,  # FIX: usa config en lugar de hardcodear "llava"
                messages=[{
                    "role": "user",
                    "content": pregunta,
                    "images": [datos_imagen]
                }]
            )
            return respuesta["message"]["content"]

        except Exception as e:
            print(f"[Vision-IA] Error con modelo '{MODELO_VISION}': {e}")
            print(f"[Vision-IA] ¿Tienes instalado el modelo? Ejecuta: ollama pull {MODELO_VISION}")
            # Fallback: intentar con OCR si Tesseract está disponible
            if TESSERACT_OK:
                texto = self.leer_texto(imagen)
                return f"[Fallback OCR] Texto detectado: {texto}"
            return f"[Error análisis IA: {e}]"

    # ──────────────────────────────────────────
    #  6. UTILIDADES
    # ──────────────────────────────────────────
    def obtener_color_pixel(self, x: int, y: int) -> tuple:
        """Color RGB del píxel en (x, y)."""
        img = self.capturar(guardar=False)
        return img.getpixel((x, y))

    def imagen_a_base64(self, imagen: Optional[Image.Image] = None) -> str:
        """Convierte imagen a base64 (para APIs externas)."""
        if imagen is None:
            imagen = self.ultima_captura or self.capturar(guardar=False)
        buffer = io.BytesIO()
        imagen.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode("utf-8")

    # ──────────────────────────────────────────
    #  7. EJECUTAR (interfaz unificada para el Decisor)
    # ──────────────────────────────────────────
    def ejecutar(self, accion: str, parametros: dict) -> dict:
        """
        Punto de entrada unificado — compatible con decisor.py

        Acciones:
            tomar_screenshot  → {region?: [x,y,w,h], nombre?: str}
            leer_texto        → {region?: [x,y,w,h]}
            buscar_imagen     → {template: str, confianza?: float}
            detectar_cambio   → {intervalo?: float}
            analizar_con_ia   → {pregunta: str, region?: [x,y,w,h]}
        """
        try:
            # ── tomar_screenshot ─────────────────
            if accion == "tomar_screenshot":
                region = parametros.get("region")
                nombre = parametros.get("nombre")
                img = self.capturar(region=region, guardar=True, nombre=nombre)
                return {
                    "ok":         True,
                    "ruta":       str(self.ultima_ruta),
                    "resolucion": img.size,
                }

            # ── leer_texto ───────────────────────
            # FIX: "captura_pantalla" era un alias incorrecto que llamaba leer_texto
            # pero sin capturar primero. Ahora ambos hacen lo mismo correctamente.
            elif accion in ("leer_texto", "captura_pantalla"):
                region = parametros.get("region")
                texto  = self.leer_texto(region=region)
                return {"ok": True, "texto": texto}

            # ── buscar_imagen ────────────────────
            elif accion in ("buscar_imagen", "buscar_en_pantalla"):
                template   = parametros.get("template", "")
                confianza  = parametros.get("confianza", 0.8)
                pos        = self.buscar_imagen(template, confianza=confianza)
                return {"ok": pos is not None, "posicion": pos}

            # ── detectar_cambio ──────────────────
            elif accion == "detectar_cambio":
                intervalo = parametros.get("intervalo", 0.5)
                cambio    = self.pantalla_cambio(intervalo=intervalo)
                return {"ok": True, "cambio": cambio}

            # ── analizar_con_ia ──────────────────
            elif accion == "analizar_con_ia":
                pregunta  = parametros.get("pregunta", "¿Qué hay en la pantalla?")
                region    = parametros.get("region")
                respuesta = self.analizar_con_ia(pregunta, region=region)
                return {"ok": True, "respuesta": respuesta}

            else:
                return {"ok": False, "error": f"Acción desconocida: {accion}"}

        except Exception as e:
            return {"ok": False, "error": str(e)}


# ─────────────────────────────────────────────
#  INSTANCIA GLOBAL
# ─────────────────────────────────────────────
vision = Vision()


# ─────────────────────────────────────────────
#  PRUEBA RÁPIDA
# ─────────────────────────────────────────────
if __name__ == "__main__":
    print(f"=== TEST VISION ===")
    print(f"Pantalla: {ANCHO}x{ALTO}")
    print(f"Tesseract OCR: {'✅ disponible' if TESSERACT_OK else '⚠️  no instalado'}")
    print(f"pygetwindow: {'✅ disponible' if PYGETWINDOW_OK else '⚠️  no instalado'}")
    print(f"Modelo visión: {MODELO_VISION}")

    # Captura
    img = vision.capturar(nombre="test_vision")
    print(f"\nCaptura guardada: {vision.ultima_ruta}")

    # OCR
    if TESSERACT_OK:
        texto = vision.leer_texto(img)
        print(f"OCR ({len(texto)} chars): {texto[:200]}...")
    else:
        print("OCR omitido (Tesseract no disponible)")

    # Test via ejecutar()
    r = vision.ejecutar("tomar_screenshot", {"nombre": "test_ejecutar"})
    print(f"\nejecutar() → {r}")