"""Alta de personas físicas, morales y cuentas vinculadas al oficio."""
import asyncio
import re
import unicodedata
from playwright.async_api import Page
from app.config import URL_ALTA_PERSONA
from app.core.logging import _error, _info, _log_indent, _ok, _subsection, _warn
from app.core.text import normalizar_operaciones, normalizar_texto


def limpiar_nombre(texto: str, estricto: bool = True) -> str:
    if not texto:
        return ""

    texto = str(texto).strip().upper()
    texto = re.sub(
        r"([^n\u0300-\u036f]|n(?!\u0303(?![\u0300-\u036f])))[\u0300-\u036f]+",
        r"\1",
        unicodedata.normalize("NFD", texto),
        0,
        re.I,
    )
    texto = unicodedata.normalize("NFC", texto)

    if estricto:
        texto = re.sub(r"[^A-Z0-9Ñ\s&]", "", texto)
    else:
        texto = re.sub(r"['\"`´’‘“”]", "", texto)

    return re.sub(r"\s+", " ", texto).strip()


def limpiar_rfc(rfc: str) -> str:
    if not rfc:
        return ""
    return re.sub(r"[^A-Z0-9Ñ&]", "", str(rfc).upper())


async def registro_alta_persona(
    page: Page,
    *,
    folio_sugo: str,
    instrucciones_oficio: str,
    tipo_operacion: str | list[str],
    clientes_objetivo: list[dict],
):
    try:
        opciones = normalizar_operaciones(tipo_operacion)
        if not isinstance(clientes_objetivo, list) or any(not isinstance(c, dict) for c in clientes_objetivo):
            raise ValueError("clientes_objetivo debe ser un arreglo de objetos.")
        _subsection("Instrucciones y personas", f"Folio SUGO: {folio_sugo}")
        with _log_indent():
            _info("Abriendo formulario de alta de personas.")
            await page.goto(URL_ALTA_PERSONA, wait_until="domcontentloaded", timeout=60_000)

            _info("Buscando oficio por folio SUGO.")
            checkbox = page.locator("#porFolio")
            await checkbox.wait_for(state="visible")
            await checkbox.click()
            await page.fill("#noFolio", folio_sugo)
            await page.evaluate("buscar()")

            await page.locator("#tablaResultados").wait_for(state="visible", timeout=50_000)
            fila = page.locator("#tablaResultados tr").filter(
                has=page.locator("td").filter(
                    has_text=re.compile(r"^\s*" + re.escape(folio_sugo) + r"\s*$")
                )
            )
            radio_btn = fila.locator("input[type='radio']").first

            try:
                await radio_btn.wait_for(state="visible", timeout=10_000)
            except Exception:
                _error(f"El folio '{folio_sugo}' no se encontró en la tabla.")
                return {
                    "status": "error",
                    "message": f"El folio '{folio_sugo}' no se encontró en la tabla.",
                }

            async with page.expect_navigation(wait_until="domcontentloaded", timeout=15_000):
                await radio_btn.click()
            _ok("Oficio localizado y seleccionado.")

            _info("Capturando instrucciones del oficio.")
            await page.locator("#Observaciones").fill("")
            if instrucciones_oficio:
                await page.locator("#Observaciones").press_sequentially(str(instrucciones_oficio))
            await asyncio.sleep(0.5)
            await page.locator("#btnGuardar").wait_for(state="visible")
            await page.locator("#btnGuardar").click()
            await asyncio.sleep(0.5)
            _ok("Instrucciones guardadas.")

            if not clientes_objetivo:
                _info("Lista de clientes objetivo vacía. Agregando registro por defecto (No detectado).")
                clientes_objetivo = [{"tipo_persona": "moral", "nombre": "No detectado"}]

            _info(f"Clientes objetivo a procesar: {len(clientes_objetivo)}")

            algun_registro_insertado = False
            contador_clientes = 0  # Solo se incrementa cuando un registro entra realmente a la tabla

            for numero_cliente, cliente in enumerate(clientes_objetivo, start=1):
                tipo_persona = str(cliente.get("tipo_persona") or "").strip().lower()
                nombre_cliente = limpiar_nombre(cliente.get("nombre"), estricto=True)
                rfc = limpiar_rfc(cliente.get("rfc"))

                etiqueta_cliente = nombre_cliente or rfc or f"Cliente #{numero_cliente} (sin nombre)"

                cuentas_raw = cliente.get("cuentas_especificas") or []
                if isinstance(cuentas_raw, (str, int)):
                    cuentas_raw = [cuentas_raw]

                cuentas_especificas = [
                    re.sub(r"[^A-Za-z0-9]", "", str(cuenta))
                    for cuenta in cuentas_raw
                    if cuenta is not None and str(cuenta).strip() != ""
                ]
                cuentas_especificas = [c for c in cuentas_especificas if c]

                _subsection(f"Cliente {numero_cliente}/{len(clientes_objetivo)}", etiqueta_cliente)

                with _log_indent():
                    if nombre_cliente:
                        cliente_insertado = False
                        indice_cliente_actual = contador_clientes

                        # --- PASO 1: Captura del nombre ---
                        try:
                            if tipo_persona == "moral":
                                _info("Capturando persona moral.")
                                await asyncio.sleep(0.5)
                                await page.locator("#moralR").click()
                                await asyncio.sleep(0.5)
                                await page.locator("#razonS").fill("")
                                await page.locator("#razonS").press_sequentially(nombre_cliente)

                            elif tipo_persona in ("fisica", "física"):
                                _info("Capturando persona física.")
                                await asyncio.sleep(0.5)
                                await page.locator("#fisicaR").click()

                                partes = nombre_cliente.split()
                                cantidad = len(partes)

                                if cantidad >= 3:
                                    nombre = " ".join(partes[:-2])
                                    apellido_paterno = partes[-2]
                                    apellido_materno = partes[-1]
                                elif cantidad == 2:
                                    nombre = partes[0]
                                    apellido_paterno = partes[1]
                                    apellido_materno = ""
                                else:
                                    nombre = partes[0] if partes else ""
                                    apellido_paterno = ""
                                    apellido_materno = ""

                                await asyncio.sleep(0.5)
                                await page.locator("#nombreC").fill("")
                                if nombre:
                                    await page.locator("#nombreC").press_sequentially(nombre)

                                await asyncio.sleep(0.5)
                                await page.locator("#paternoC").fill("")
                                if apellido_paterno:
                                    await page.locator("#paternoC").press_sequentially(apellido_paterno)

                                await asyncio.sleep(0.5)
                                await page.locator("#maternoC").fill("")
                                if apellido_materno:
                                    await page.locator("#maternoC").press_sequentially(apellido_materno)

                            else:
                                raise ValueError(f"Tipo de persona inválido: '{tipo_persona}'")

                            await asyncio.sleep(0.5)
                            await page.locator("#rfc").fill("")
                            if rfc:
                                await page.locator("#rfc").press_sequentially(rfc)

                            await asyncio.sleep(0.5)

                            async with page.expect_navigation(timeout=10_000):
                                await page.evaluate("anadePer()")

                            _ok(f"Cliente agregado: {etiqueta_cliente}")
                            cliente_insertado = True
                            algun_registro_insertado = True
                            contador_clientes += 1
                            await asyncio.sleep(0.5)

                        except Exception as e:
                            return {"status": "error", "message": f"No se confirmó el registro de '{etiqueta_cliente}': {e}. Revisar antes de reintentar."}

                        # --- PASO 2: Capturar las cuentas específicas SOLO si el cliente se insertó ---
                        if cliente_insertado and cuentas_especificas:
                            en_pantalla_cuentas = False
                            try:
                                selector_clientes = f"#radio1{indice_cliente_actual}"
                                checkbox_cliente = page.locator(selector_clientes)
                                await checkbox_cliente.wait_for(state="visible", timeout=10_000)
                                await checkbox_cliente.click()
                                await asyncio.sleep(0.5)

                                await page.wait_for_selector("#btnAgregarC")
                                async with page.expect_navigation(timeout=10_000):
                                    await page.evaluate("agregaCtas()")
                                en_pantalla_cuentas = True

                                for count_cuenta, cuenta in enumerate(cuentas_especificas, start=1):
                                    _subsection(f"Cuenta {count_cuenta}/{len(cuentas_especificas)}")
                                    try:
                                        campo_cuenta = page.locator("#noCuenta")
                                        await campo_cuenta.wait_for(state="visible")
                                        await campo_cuenta.fill("")
                                        await campo_cuenta.press_sequentially(cuenta)
                                        await asyncio.sleep(0.3)

                                        campo_inst = page.locator("#instruccion")
                                        await campo_inst.fill("")
                                        await campo_inst.press_sequentially(
                                            f'Cuenta detectada para el cliente "{nombre_cliente}"'
                                        )
                                        await asyncio.sleep(0.3)

                                        async with page.expect_navigation(timeout=10_000):
                                            await page.evaluate("validarRegistro()")

                                        _ok(f"Cuenta agregada: {cuenta}")
                                        await asyncio.sleep(0.3)
                                    except Exception as e:
                                        return {"status": "error", "message": f"No se confirmó la cuenta {cuenta}: {e}. Revisar antes de reintentar."}

                            except Exception as e:
                                return {"status": "error", "message": f"Fallo en cuentas de '{etiqueta_cliente}': {e}"}

                            finally:
                                if en_pantalla_cuentas:
                                    try:
                                        async with page.expect_navigation(timeout=10_000):
                                            await page.evaluate("regresar()")
                                    except Exception as e:
                                        _error(f"No se pudo regresar de la pantalla de cuentas: {e}")
                                        raise RuntimeError(f"Fallo al regresar de la pantalla de cuentas: {e}") from e

                    # --- CONDICIONAL: Sin nombre, búsqueda inversa por cuenta/tarjeta/contrato ---
                    else:
                        if cuentas_especificas:
                            _info(f"Cuentas específicas a consultar: {len(cuentas_especificas)}")

                            metodos_busqueda = [
                                ("cuenta", "#radioCuenta", "#consultaC"),
                                ("tarjeta", "#radioTarjeta", "#consultaTar"),
                                ("contrato", "#radioContrato", "#consultaCon"),
                            ]

                            for cuenta in cuentas_especificas:
                                localizado = False

                                for nombre_metodo, selector_radio, selector_input in metodos_busqueda:
                                    _info(f"Consultando por {nombre_metodo}: {cuenta}")

                                    try:
                                        checkbox = page.locator(selector_radio)
                                        await checkbox.wait_for(state="visible")
                                        await checkbox.click()
                                        await asyncio.sleep(0.5)

                                        campo_input = page.locator(selector_input)
                                        await campo_input.fill("")
                                        await campo_input.press_sequentially(cuenta)

                                        # 1ra navegación: Búsqueda con noMenor()
                                        async with page.expect_navigation(timeout=10_000):
                                            await page.evaluate("noMenor()")

                                        # Verificar si el sistema pobló los campos tras la búsqueda
                                        await page.wait_for_function(
                                            "() => (document.getElementById('razonS')?.value.trim() || '') !== '' || (document.getElementById('nombreC')?.value.trim() || '') !== ''",
                                            timeout=5_000,
                                        )

                                        # 2da navegación: Agregar persona con anadePer()
                                        try:
                                            async with page.expect_navigation(timeout=10_000):
                                                await page.evaluate("anadePer()")
                                        except Exception as exc:
                                            return {
                                                "status": "error",
                                                "message": f"No se confirmó el registro para {cuenta}: {exc}. Revisar antes de reintentar.",
                                            }

                                        _ok(f"Registro agregado exitosamente como {nombre_metodo}: {cuenta}")
                                        localizado = True
                                        algun_registro_insertado = True
                                        contador_clientes += 1
                                        break

                                    except Exception:
                                        texto_error_sistema = "No se detectó el mensaje de éxito (Timeout)"
                                        try:
                                            await page.wait_for_selector("#BTACEPTAR", timeout=5_000)
                                            texto_error_sistema = await page.locator(
                                                ".TextoAlerta .txtAlertArqVN"
                                            ).inner_text()

                                            async with page.expect_navigation(timeout=10_000):
                                                await page.click("#BTACEPTAR")
                                        except Exception:
                                            pass
                                        finally:
                                            _warn(
                                                f"Sin éxito en {nombre_metodo} para {cuenta} ({texto_error_sistema}). Probando siguiente opción..."
                                            )

                                if not localizado:
                                    return {"status": "error", "message": f"No se pudo localizar '{cuenta}' en ninguno de los 3 métodos."}

                                await asyncio.sleep(1)

                        else:
                            return {"status": "error", "message": f"Cliente {numero_cliente} sin nombre ni cuentas para registrar."}

            # VALIDACIÓN FINAL (RESPALDO)
            if not algun_registro_insertado:
                _warn("Ningún cliente o cuenta pudo ser insertado. Capturando 'No detectado' en Persona Moral por defecto.")
                try:
                    await asyncio.sleep(0.5)
                    await page.locator("#moralR").click()
                    await asyncio.sleep(0.5)
                    await page.locator("#razonS").fill("")
                    await page.locator("#razonS").press_sequentially("No detectado")
                    await asyncio.sleep(0.5)
                    await page.locator("#rfc").fill("")
                    await asyncio.sleep(0.5)

                    async with page.expect_navigation(timeout=10_000):
                        await page.evaluate("anadePer()")

                    _ok("Registro por defecto ('No detectado') agregado exitosamente.")
                except Exception as e:
                    return {
                        "status": "error",
                        "message": f"Fallo crítico: No se pudo insertar el cliente por defecto ('No detectado'): {e}",
                    }

            # SELECCIÓN DE TIPO DE OPERACIÓN (siempre se ejecuta)
            _info("Seleccionando tipo de operación.")

            SELECTORES = {
                "juridico": "#chJuridico",
                "aseguramiento": "#chAseguramiento",
                "analisis": "#chAnalisis",
            }

            seleccionados = []
            for selector in SELECTORES.values():
                await page.locator(selector).uncheck()
            for opcion in opciones:
                selector = SELECTORES.get(opcion)
                if selector:
                    await page.locator(selector).check()
                    seleccionados.append(opcion)
                else:
                    _warn(f"Opción desconocida ignorada: '{opcion}'.")

            if seleccionados:
                _info(f"Tipo de operación seleccionado: {', '.join(seleccionados)}.")
            else:
                _info("Oficio de solo registro: sin tipo de operación, conforme a la clasificación.")

            await asyncio.sleep(0.5)

            dialog_handled = asyncio.Event()
            mensaje_dialogo = ""

            async def handle_dialog(dialog):
                nonlocal mensaje_dialogo
                mensaje_dialogo = dialog.message.strip()
                await dialog.accept()
                dialog_handled.set()

            page.on("dialog", handle_dialog)
            try:
                _info("Guardando alta de personas.")
                await page.locator("#btnGuardar2").click()

                error_encontrado = False
                texto_error_sistema = "No se detectó el mensaje de éxito (Timeout)"

                for _ in range(15):
                    if dialog_handled.is_set():
                        break

                    if await page.is_visible(".TextoAlerta .txtAlertArqVN"):
                        error_encontrado = True
                        texto_error_sistema = await page.locator(".TextoAlerta .txtAlertArqVN").inner_text()
                        _warn(f"Aviso del sistema detectado: {texto_error_sistema}")

                        try:
                            await page.wait_for_selector("#BTACEPTAR", timeout=5_000)
                            await page.click("#BTACEPTAR")
                        except Exception as e:
                            _warn(f"No se pudo clickear BTACEPTAR: {e}")
                        break

                    await asyncio.sleep(1)
            finally:
                page.remove_listener("dialog", handle_dialog)

            if error_encontrado:
                _error(f"Error al capturar clientes: {texto_error_sistema}")
                return {
                    "status": "error",
                    "message": f"Error al capturar cliente: {texto_error_sistema}",
                }

            if dialog_handled.is_set():
                dialogo_normalizado = normalizar_texto(mensaje_dialogo)
                if any(texto in dialogo_normalizado for texto in ("error", "incorrect", "fall", "no se pudo")):
                    return {
                        "status": "error",
                        "message": f"SUGO rechazó el alta de personas: {mensaje_dialogo}",
                    }
                _ok(f"Alerta aceptada correctamente: {mensaje_dialogo}")
            else:
                return {
                    "status": "error",
                    "message": "No se confirmó el guardado del alta de personas.",
                }

        return {
            "status": "ok",
            "message": "Alta de personas realizada correctamente",
        }

    except Exception as e:
        _error(f"Alta de personas falló: {e}")
        return {
            "status": "error",
            "message": f"Ocurrió un error inesperado en alta de personas: {e}",
        }
