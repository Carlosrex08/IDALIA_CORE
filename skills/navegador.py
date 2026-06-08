"""
skills/navegador.py
IDALIA - Módulo de navegación web: buscar, extraer contenido, descargar.
No usa Selenium (evita dependencias pesadas). Usa requests + BeautifulSoup.
"""

import re
import json
import time
import urllib.parse
from pathlib import Path
from typing import Optional

import requests
from bs4 import BeautifulSoup  # pip install beautifulsoup4

# ─────────────────────────────────────────────
# Configuración
# ─────────────────────────────────────────────
WORKSPACE = Path("workspace")
DESCARGAS = WORKSPACE / "descargas"
DESCARGAS.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-MX,es;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

TIMEOUT = 10  # segundos


# ─────────────────────────────────────────────
# Clase principal
# ─────────────────────────────────────────────
class Navegador:
    """
    Módulo de navegación web de IDALIA.
    Permite buscar en DuckDuckGo, obtener contenido de páginas web y descargar archivos.
    """

    def __init__(self):
        self.sesion = requests.Session()
        self.sesion.headers.update(HEADERS)
        self.historial_urls = []

    # ──────────────────────────────────────────
    # 1. BÚSQUEDA WEB
    # ──────────────────────────────────────────

    def buscar_web(self, consulta: str, max_resultados: int = 5) -> dict:
        """
        Busca en DuckDuckGo (no requiere API key).

        Args:
            consulta: Texto a buscar
            max_resultados: Cuántos resultados devolver

        Returns:
            dict con ok, resultados [{titulo, url, resumen}]
        """
        print(f"[Navegador] Buscando: {consulta}")

        # DuckDuckGo HTML (no API)
        url = "https://html.duckduckgo.com/html/"
        params = {"q": consulta, "kl": "es-419"}  # kl = región latinoamérica

        try:
            resp = self.sesion.post(url, data=params, timeout=TIMEOUT)
            resp.raise_for_status()

            soup = BeautifulSoup(resp.text, "html.parser")
            resultados = []

            for item in soup.select(".result"):
                titulo_tag = item.select_one(".result__title a")
                snippet_tag = item.select_one(".result__snippet")
                url_tag = item.select_one(".result__url")

                if not titulo_tag:
                    continue

                titulo = titulo_tag.get_text(strip=True)
                snippet = snippet_tag.get_text(strip=True) if snippet_tag else ""
                href = titulo_tag.get("href", "")

                # DDG usa redirecciones, extraer URL real
                url_real = self._extraer_url_ddg(href)

                if url_real:
                    resultados.append({
                        "titulo": titulo,
                        "url": url_real,
                        "resumen": snippet
                    })

                if len(resultados) >= max_resultados:
                    break

            return {
                "ok": True,
                "consulta": consulta,
                "total": len(resultados),
                "resultados": resultados
            }

        except Exception as e:
            print(f"[Navegador] Error buscando: {e}")
            return {"ok": False, "error": str(e), "resultados": []}

    def _extraer_url_ddg(self, href: str) -> Optional[str]:
        """Extrae la URL real del redirect de DuckDuckGo."""
        if not href:
            return None
        if href.startswith("http"):
            return href
        # DDG usa //duckduckgo.com/l/?uddg=URL_ENCODED
        if "uddg=" in href:
            try:
                params = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
                return urllib.parse.unquote(params.get("uddg", [""])[0])
            except Exception:
                pass
        return None

    # ──────────────────────────────────────────
    # 2. OBTENER CONTENIDO DE PÁGINA
    # ──────────────────────────────────────────

    def get_url(self, url: str, solo_texto: bool = True,
                max_chars: int = 5000) -> dict:
        """
        Obtiene el contenido de una URL.

        Args:
            url: URL a visitar
            solo_texto: Si True, devuelve solo el texto (sin HTML)
            max_chars: Limita caracteres devueltos

        Returns:
            dict con ok, url, titulo, contenido, links
        """
        print(f"[Navegador] Obteniendo: {url}")
        self.historial_urls.append(url)

        try:
            resp = self.sesion.get(url, timeout=TIMEOUT, allow_redirects=True)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"

            soup = BeautifulSoup(resp.text, "html.parser")

            # Quitar scripts, estilos y nav
            for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                tag.decompose()

            titulo = soup.title.string.strip() if soup.title else url

            if solo_texto:
                # Extraer texto limpio
                texto = soup.get_text(separator="\n", strip=True)
                # Eliminar líneas vacías duplicadas
                lineas = [l for l in texto.splitlines() if l.strip()]
                contenido = "\n".join(lineas)[:max_chars]
            else:
                contenido = resp.text[:max_chars]

            # Extraer links
            links = []
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if href.startswith("http"):
                    texto_link = a.get_text(strip=True)
                    if texto_link:
                        links.append({"texto": texto_link, "url": href})

            return {
                "ok": True,
                "url": url,
                "titulo": titulo,
                "contenido": contenido,
                "links": links[:20],  # máx 20 links
                "estado_http": resp.status_code
            }

        except requests.exceptions.Timeout:
            return {"ok": False, "error": "Timeout: la página tardó demasiado"}
        except requests.exceptions.ConnectionError:
            return {"ok": False, "error": "Sin conexión o URL inválida"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def buscar_y_leer(self, consulta: str, num_paginas: int = 1) -> dict:
        """
        Busca en la web y lee el contenido del primer resultado.
        Ideal para responder preguntas directamente.

        Args:
            consulta: Pregunta o tema a buscar
            num_paginas: Cuántos resultados leer

        Returns:
            dict con consulta, resumen (texto de las páginas leídas)
        """
        busqueda = self.buscar_web(consulta, max_resultados=num_paginas + 2)

        if not busqueda["ok"] or not busqueda["resultados"]:
            return {"ok": False, "error": "Sin resultados de búsqueda"}

        contenidos = []
        leidos = 0

        for resultado in busqueda["resultados"]:
            if leidos >= num_paginas:
                break

            pagina = self.get_url(resultado["url"], solo_texto=True, max_chars=2000)
            if pagina["ok"]:
                contenidos.append(
                    f"=== {resultado['titulo']} ===\n"
                    f"Fuente: {resultado['url']}\n"
                    f"{pagina['contenido']}\n"
                )
                leidos += 1
            time.sleep(0.5)  # no saturar

        return {
            "ok": True,
            "consulta": consulta,
            "paginas_leidas": leidos,
            "contenido": "\n\n".join(contenidos)
        }

    # ──────────────────────────────────────────
    # 3. DESCARGAR ARCHIVOS
    # ──────────────────────────────────────────

    def descargar(self, url: str, nombre: Optional[str] = None) -> dict:
        """
        Descarga un archivo desde una URL.

        Args:
            url: URL del archivo
            nombre: Nombre de archivo (si None, lo detecta de la URL)

        Returns:
            dict con ok, ruta, tamaño_bytes
        """
        if not nombre:
            nombre = url.split("/")[-1].split("?")[0] or "descarga"

        ruta = DESCARGAS / nombre

        try:
            resp = self.sesion.get(url, stream=True, timeout=30)
            resp.raise_for_status()

            total = 0
            with open(ruta, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
                    total += len(chunk)

            print(f"[Navegador] Descargado: {ruta} ({total} bytes)")
            return {
                "ok": True,
                "ruta": str(ruta),
                "nombre": nombre,
                "tamaño_bytes": total
            }

        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ──────────────────────────────────────────
    # 4. UTILIDADES
    # ──────────────────────────────────────────

    def verificar_conexion(self) -> bool:
        """Comprueba si hay conexión a internet."""
        try:
            self.sesion.get("https://www.google.com", timeout=5)
            return True
        except Exception:
            return False

    def extraer_datos_estructurados(self, url: str) -> dict:
        """
        Intenta extraer datos estructurados (JSON-LD, tablas, listas) de una página.
        Útil para Wikipedia, noticias, etc.
        """
        pagina = self.get_url(url, solo_texto=False, max_chars=50000)
        if not pagina["ok"]:
            return pagina

        soup = BeautifulSoup(pagina["contenido"], "html.parser")

        # JSON-LD
        json_ld = []
        for tag in soup.find_all("script", type="application/ld+json"):
            try:
                json_ld.append(json.loads(tag.string))
            except Exception:
                pass

        # Tablas
        tablas = []
        for table in soup.find_all("table")[:3]:
            filas = []
            for tr in table.find_all("tr"):
                fila = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
                if fila:
                    filas.append(fila)
            if filas:
                tablas.append(filas)

        return {
            "ok": True,
            "url": url,
            "titulo": pagina["titulo"],
            "json_ld": json_ld,
            "tablas": tablas
        }

    def ejecutar(self, accion: str, parametros: dict) -> dict:
        """
        Punto de entrada unificado — compatible con decisor.py

        Acciones:
            buscar_web        → {consulta, max_resultados?}
            get_url           → {url, solo_texto?, max_chars?}
            buscar_y_leer     → {consulta, num_paginas?}
            descargar         → {url, nombre?}
            verificar_conexion→ {}
        """
        mapa = {
            "buscar_web":        self.buscar_web,
            "get_url":           self.get_url,
            "buscar_y_leer":     self.buscar_y_leer,
            "descargar":         self.descargar,
            "verificar_conexion": lambda: {"ok": True, "conectado": self.verificar_conexion()},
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
navegador = Navegador()


# ─────────────────────────────────────────────
# Test
# ─────────────────────────────────────────────
if __name__ == "__main__":
    print("=== TEST NAVEGADOR ===")

    print("\n1. Verificar conexión:")
    print(navegador.verificar_conexion())

    print("\n2. Buscar en DuckDuckGo:")
    r = navegador.buscar_web("qué es Python programación", max_resultados=3)
    for res in r.get("resultados", []):
        print(f"  - {res['titulo']}: {res['url']}")

    print("\n3. Leer primera página:")
    if r.get("resultados"):
        pagina = navegador.get_url(r["resultados"][0]["url"], max_chars=500)
        print(f"  Título: {pagina.get('titulo')}")
        print(f"  Contenido: {pagina.get('contenido', '')[:200]}...")