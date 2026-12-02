"""Descarga de documentos desde Google Drive usando Playwright."""
import asyncio
import os
from pathlib import Path
from playwright.async_api import Page


async def descargar_archivo(
    page_drive: Page,
    url_archivo: str,
    carpeta_destino: str = "."
):
    detectar_descarga = None
    detectar_pestana = None
    contexto = None
    paginas_temporales = []
    try:
        if not isinstance(url_archivo, str) or not url_archivo.strip():
            raise ValueError("Falta la URL del archivo de Drive.")
        os.makedirs(carpeta_destino, exist_ok=True)

        await page_drive.goto(url_archivo, wait_until="domcontentloaded", timeout=80_000)

        selector_descarga = (
            'button[aria-label="Descargar"], '
            'div[aria-label="Descargar"], '
            'button[aria-label="Download"], '
            'div[aria-label="Download"]'
        )

        boton = page_drive.locator(selector_descarga).first
        await boton.wait_for(state="visible", timeout=80_000)

        loop = asyncio.get_running_loop()
        descarga_futura = loop.create_future()

        def detectar_descarga(download):
            if not descarga_futura.done():
                descarga_futura.set_result(download)

        def detectar_pestana(nueva_pagina):
            paginas_temporales.append(nueva_pagina)
            nueva_pagina.on("download", detectar_descarga)

        contexto = page_drive.context

        page_drive.on("download", detectar_descarga)
        contexto.on("page", detectar_pestana)

        await boton.click(timeout=20_000)

        download = await asyncio.wait_for(descarga_futura, timeout=80)
        nombre_original = Path(download.suggested_filename.replace("\\", "/")).name
        if nombre_original in {"", ".", ".."}:
            raise ValueError("Drive no proporcionó un nombre de archivo válido.")
        ruta_completa = os.path.join(carpeta_destino, nombre_original)

        await download.save_as(ruta_completa)

        return {
            "status": "ok",
            "message": "Archivo descargado correctamente desde Drive.",
            "ruta": ruta_completa
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Ocurrió un error al descargar: {e}",
            "ruta": ""
        }

    finally:
        if detectar_descarga:
            page_drive.remove_listener("download", detectar_descarga)

        if contexto and detectar_pestana:
            contexto.remove_listener("page", detectar_pestana)

        for pagina in paginas_temporales:
            if detectar_descarga:
                pagina.remove_listener("download", detectar_descarga)
