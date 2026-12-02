"""Regresiones del flujo sin acceder a SUGO, Drive ni credenciales reales."""
import asyncio
import importlib
import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd

from app.config import PROGRESS_STATUS_COLUMN
from app.core import progress
from app.core.text import calcular_plazo_dias, normalizar_operaciones
from app.sugo.alta_personas import registro_alta_persona
from app.sugo.documentos import cargar_oficio_sugo
from app.sugo.selectors import select_best_option

workflow = importlib.import_module("app.workflows.orchestrator")


class DatosTests(unittest.TestCase):
    def test_operaciones_actuales_e_historicas(self):
        self.assertEqual(normalizar_operaciones(["ANÁLISIS", "aseguramiento"]), ["analisis", "aseguramiento"])
        self.assertEqual(normalizar_operaciones("jurídico, analisis"), ["juridico", "analisis"])
        self.assertEqual(normalizar_operaciones([]), [])
        self.assertEqual(normalizar_operaciones(None), ["analisis"])
        with self.assertRaises(ValueError):
            normalizar_operaciones(["desconocida"])

    def test_plazos_numericos_y_datos_invalidos(self):
        self.assertEqual(calcular_plazo_dias({"cantidad": "25", "unidad": "horas"}), 2)
        self.assertEqual(calcular_plazo_dias({"cantidad": "5", "unidad": "días"}), 5)
        for cantidad in ("texto", -1, float("nan"), float("inf")):
            with self.subTest(cantidad=cantidad), self.assertRaises(ValueError):
                calcular_plazo_dias({"cantidad": cantidad, "unidad": "horas"})

    def test_clientes_malformados_no_se_sustituyen_por_lista_vacia(self):
        for valor in ({"nombre": "Persona"}, "JSON inválido", [None]):
            with self.subTest(valor=valor), self.assertRaises(ValueError):
                progress._parse_clientes_objetivo(valor)

    def test_ids_de_progreso_invalidos(self):
        for ids in (["a", "a"], ["a", None], ["a", " "]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                progress.asegurar_ids_progreso(pd.DataFrame({"id_progreso": ids}))

    def test_guardado_atomico_conserva_checkpoint_si_falla(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "progreso.csv"
            ruta.write_text("checkpoint anterior")
            with patch.object(progress, "DIST_DIR", Path(carpeta)), patch.object(progress, "TEMP_FILE", ruta):
                with patch.object(pd.DataFrame, "to_csv", side_effect=OSError("sin espacio")):
                    with self.assertRaises(OSError):
                        progress.guardar_progreso(pd.DataFrame({"a": [1]}))
            self.assertEqual(ruta.read_text(), "checkpoint anterior")
            self.assertEqual(list(Path(carpeta).iterdir()), [ruta])

    def test_reanudacion_distingue_ocurrencias_y_normaliza_nulos(self):
        with tempfile.TemporaryDirectory() as carpeta:
            raiz = Path(carpeta)
            entrada = raiz / "entrada.json"
            entrada.write_text(json.dumps([
                {"oficio_autoridad": "A", "folio_sugo": None},
                {"oficio_autoridad": "A"},
            ]))
            with patch.object(progress, "DIST_DIR", raiz), patch.object(progress, "TEMP_FILE", raiz / "progreso.csv"):
                df = progress.cargar_oficios(entrada)
                self.assertEqual(df.at[0, "folio_sugo"], "")
                progress.marcar_progreso(df, 1, "error", "pendiente documento", "123", "captura_finalizada")
                recargado = progress.cargar_oficios(entrada)
                self.assertEqual(recargado.at[0, "folio_sugo"], "")
                self.assertEqual(recargado.at[1, "folio_sugo"], "123")
                self.assertEqual(recargado.at[1, "fase_proceso"], "captura_finalizada")


class FlujoTests(unittest.IsolatedAsyncioTestCase):
    def pagina_formulario(self, fallo):
        page = MagicMock()
        campo = MagicMock()
        campo.first = campo
        campo.filter.return_value = campo
        campo.locator.return_value = campo
        for metodo in ("wait_for", "click", "fill", "press_sequentially", "check", "uncheck"):
            setattr(campo, metodo, AsyncMock())
        page.locator.return_value = campo
        page.goto = AsyncMock()
        page.fill = AsyncMock()
        page.wait_for_selector = AsyncMock()
        page.wait_for_function = AsyncMock()

        async def evaluar(script):
            if script == fallo:
                raise RuntimeError("fallo simulado del portal")

        page.evaluate = AsyncMock(side_effect=evaluar)
        contexto = MagicMock()
        contexto.__aenter__ = AsyncMock()
        contexto.__aexit__ = AsyncMock(return_value=False)
        page.expect_navigation.return_value = contexto
        return page

    async def procesar(self, fase="", folio="", fallo=None):
        self.df = pd.DataFrame([{
            "oficio_autoridad": "PRUEBA", "fase_proceso": fase, "folio_sugo": folio,
            "tipo_operacion": ["analisis", "aseguramiento"],
            "url_archivo": "https://drive.google.com/file/d/prueba/view",
            PROGRESS_STATUS_COLUMN: "",
        }])
        respuestas = {
            "registro_alta_oficio": {"status": "ok", "folio_sugo": "123"},
            "registro_alta_persona": {"status": "ok"},
            "registro_finalizar_captura": {"status": "ok"},
            "descargar_archivo": {"status": "ok", "ruta": "documento.pdf"},
            "cargar_oficio_sugo": {"status": "ok"},
        }
        if fallo:
            respuestas[fallo] = {"status": "error", "message": "fallo simulado"}
        with tempfile.TemporaryDirectory() as carpeta, ExitStack() as stack:
            stack.enter_context(patch.object(progress, "guardar_progreso"))
            self.mocks = {nombre: stack.enter_context(patch.object(workflow, nombre, new_callable=AsyncMock, return_value=valor))
                          for nombre, valor in respuestas.items()}
            await workflow.procesar_oficio(self.df, 0, self.df.iloc[0], 1, 1, MagicMock(), MagicMock(),
                                          Path(carpeta), asyncio.Lock(), 1)

    async def test_flujo_completo(self):
        await self.procesar()
        self.assertEqual(self.df.at[0, "fase_proceso"], "archivo_cargado")
        self.assertEqual(self.df.at[0, PROGRESS_STATUS_COLUMN], "ok")
        self.assertEqual(self.mocks["registro_alta_persona"].call_args.kwargs["tipo_operacion"], ["analisis", "aseguramiento"])

    async def test_reanudar_solo_documento(self):
        await self.procesar("captura_finalizada", "123")
        for nombre in ("registro_alta_oficio", "registro_alta_persona", "registro_finalizar_captura"):
            self.mocks[nombre].assert_not_awaited()
        self.mocks["cargar_oficio_sugo"].assert_awaited_once()

    async def test_no_finalizar_personas_incompletas(self):
        await self.procesar(fallo="registro_alta_persona")
        self.assertEqual(self.df.at[0, "fase_proceso"], "personas_en_proceso")
        self.assertEqual(self.df.at[0, "folio_sugo"], "123")
        self.mocks["registro_finalizar_captura"].assert_not_awaited()
        self.mocks["cargar_oficio_sugo"].assert_not_awaited()

    async def test_no_repetir_altas_inciertas(self):
        for fase, folio in (("alta_en_proceso", ""), ("personas_en_proceso", "123"), ("personas_alta", "")):
            with self.subTest(fase=fase), self.assertRaises(ValueError):
                await self.procesar(fase, folio)
            self.mocks["registro_alta_oficio"].assert_not_awaited()

    async def test_error_descarga_conserva_fase_para_reanudar(self):
        await self.procesar(fallo="descargar_archivo")
        self.assertEqual(self.df.at[0, "fase_proceso"], "captura_finalizada")
        self.assertEqual(self.df.at[0, PROGRESS_STATUS_COLUMN], "error")
        self.mocks["cargar_oficio_sugo"].assert_not_awaited()

    async def test_error_carga_conserva_folio(self):
        await self.procesar(fallo="cargar_oficio_sugo")
        self.assertEqual(self.df.at[0, "folio_sugo"], "123")
        self.assertEqual(self.df.at[0, "fase_proceso"], "captura_finalizada")

    async def test_archivo_ya_cargado_no_repite_operaciones(self):
        await self.procesar("archivo_cargado", "123")
        for mock in self.mocks.values():
            mock.assert_not_awaited()

    async def test_cliente_invalido_se_rechaza_antes_de_navegar(self):
        page = AsyncMock()
        result = await registro_alta_persona(page, folio_sugo="123", instrucciones_oficio="",
                                             tipo_operacion=[], clientes_objetivo=[None])
        self.assertEqual(result["status"], "error")
        page.goto.assert_not_awaited()

    async def test_fallo_de_insercion_intenta_registro_por_defecto(self):
        page = self.pagina_formulario("anadePer()")
        with patch("app.sugo.alta_personas.asyncio.sleep", new_callable=AsyncMock):
            result = await registro_alta_persona(page, folio_sugo="123", instrucciones_oficio="",
                                                 tipo_operacion=["analisis"],
                                                 clientes_objetivo=[{"tipo_persona": "moral", "nombre": "Prueba"}])
        self.assertEqual(result["status"], "error")
        self.assertIn("No se pudo insertar el cliente por defecto", result["message"])
        self.assertEqual(sum(c.args[0] == "anadePer()" for c in page.evaluate.call_args_list), 2)
        self.assertNotIn("#btnGuardar2", [c.args[0] for c in page.locator.call_args_list])

    async def test_fallo_de_cuenta_continua_y_guarda_personas(self):
        page = self.pagina_formulario("validarRegistro()")
        async def confirmar_guardado():
            if page.on.called:
                dialog = MagicMock(message="Guardado correctamente")
                dialog.accept = AsyncMock()
                await page.on.call_args.args[1](dialog)

        page.locator.return_value.click.side_effect = confirmar_guardado
        with patch("app.sugo.alta_personas.asyncio.sleep", new_callable=AsyncMock):
            result = await registro_alta_persona(page, folio_sugo="123", instrucciones_oficio="",
                                                 tipo_operacion=["analisis"],
                                                 clientes_objetivo=[{"tipo_persona": "moral", "nombre": "Prueba", "cuentas_especificas": ["123"]}])
        self.assertEqual(result["status"], "ok")
        self.assertIn("#btnGuardar2", [c.args[0] for c in page.locator.call_args_list])

    async def test_busqueda_inversa_agota_metodos_y_usa_registro_por_defecto(self):
        page = self.pagina_formulario("anadePer()")
        with patch("app.sugo.alta_personas.asyncio.sleep", new_callable=AsyncMock):
            result = await registro_alta_persona(page, folio_sugo="123", instrucciones_oficio="",
                                                 tipo_operacion=["analisis"],
                                                 clientes_objetivo=[{"cuentas_especificas": ["123"]}])
        self.assertEqual(result["status"], "error")
        inserciones = [c for c in page.evaluate.call_args_list if c.args[0] == "anadePer()"]
        self.assertEqual(len(inserciones), 4)
        self.assertIn("No se pudo insertar el cliente por defecto", result["message"])
        self.assertNotIn("#btnGuardar2", [c.args[0] for c in page.locator.call_args_list])

    async def test_selector_no_elige_opcion_para_valor_vacio(self):
        page = AsyncMock()
        page.evaluate.return_value = ["Única opción"]
        with self.assertRaises(ValueError):
            await select_best_option(page, "#lista", "")
        page.select_option.assert_not_awaited()

    async def test_carga_rechaza_archivo_inexistente(self):
        page = AsyncMock()
        result = await cargar_oficio_sugo(page, folio_sugo="123", archivo_oficio="/no-existe/documento.pdf")
        self.assertEqual(result["status"], "error")
        page.goto.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
