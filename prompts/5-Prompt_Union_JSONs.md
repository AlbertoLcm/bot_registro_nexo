Tarea: Fusionar objetos JSON en un único JSON final.

Reglas de procesamiento:

1. Entrada: Identifica y procesa todos los objetos JSON proporcionados.

2. Conservación estricta: Conserva la totalidad de las propiedades y valores presentes en los JSON. No inventes, infieras, corrijas ni elimines datos salvo la supresión de duplicados exactos.

3. Propiedades únicas: Si una propiedad existe únicamente en uno de los JSON, consérvala sin cambios.

4. Colisiones de propiedades (presentes en dos o más JSON):

5. Objetos: Si la propiedad contiene objetos JSON, fusiona sus claves y valores de manera recursiva.

6. Arrays: Si la propiedad contiene arrays, concatena todos los elementos y elimina únicamente los duplicados exactos.

7. Valores idénticos: Si el valor es exacto entre las entradas, conserva una sola instancia.

8. Valores distintos: Si los valores difieren y no pueden fusionarse sin pérdida de datos, consérvalos todos dentro de un array (eliminando duplicados si los hubiera).

9. Validación: Verifica que la estructura resultante sea un JSON estrictamente válido.

10. Formato de salida: Devuelve exclusivamente el texto del JSON final. Queda prohibido incluir explicaciones, saludos, bloques de código Markdown (como ```json), o cualquier texto adicional.
