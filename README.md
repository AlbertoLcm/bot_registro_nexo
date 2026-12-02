# RPA de registro en SUGO

El flujo carga oficios desde un arreglo JSON, registra el oficio y las personas,
finaliza la captura y adjunta el documento descargado de Google Drive.
Usa Chrome instalado y requiere acceso a SUGO y una sesión de Drive autorizada.

Instala `requirements.txt` y configura `usuario_sugo.json` con `user` y `password`.
Ejecuta `python main.py` para abrir la interfaz o
`python main.py --cli --headless` para procesar `oficios.json` en modo oculto.
La fecha de recepción se establece al día actual por la regla de negocio existente.

## Datos y progreso

`tipo_operacion` acepta arreglos como `["analisis", "aseguramiento"]` y cadenas
históricas separadas por comas. Un arreglo vacío significa solo registro y no
selecciona operaciones. Un valor ausente o una cadena vacía usa `analisis`.
Las categorías desconocidas y las listas de clientes malformadas producen error.

El progreso se guarda en `dist/resultados_temp.csv` mediante reemplazo atómico.
Cada fila conserva `folio_sugo`, `fase_proceso`, estado y mensaje. Para lotes que
se reordenen o tengan números de oficio repetidos, proporciona un `id_progreso`
único y estable por registro; sin él, se genera por oficio, expediente y ocurrencia.
Conserva una copia del progreso antes de corregirlo manualmente.

| Fase | Comportamiento al reintentar |
| --- | --- |
| `pendiente` o vacía, sin folio | Inicia el alta del oficio. |
| `oficio_alta` con folio | Continúa con personas. |
| `personas_alta` con folio | Continúa con finalización. |
| `captura_finalizada` con folio | Descarga y carga el documento. |
| `archivo_cargado` | Marca el registro como completado sin repetir operaciones. |
| `alta_en_proceso` o `personas_en_proceso` | Requiere revisión de SUGO antes de repetir altas. |

Una captura interrumpida o fallida puede haber creado datos en el servidor sin
confirmación local. En esos casos, el bot conserva la fase en proceso y no repite
el alta automáticamente. Revisa el oficio en SUGO y ajusta el folio y la fase al
último paso confirmado. Si no hubo alta, restablece `pendiente`; si hay personas
parciales, concílialas en SUGO antes de volver a ejecutar esa fase. Los registros
con estado `ok` se omiten.

## Validación local

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q app main.py tests
```

Las pruebas usan archivos temporales y simulan el portal; no realizan altas ni
descargas reales. Los selectores, permisos, ventanas y mensajes deben comprobarse
también con una sesión real de SUGO, IMAX y Drive en el entorno autorizado.
