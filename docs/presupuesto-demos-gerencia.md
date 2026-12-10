# Presupuesto de consumo tecnológico — demostraciones de Manglara

Fecha: 7 de diciembre de 2026
Tipo de documento: nota para gerencia (decisión de presupuesto)
Todos los montos son pesos colombianos (COP), sin IVA.

## 1. Decisión que se solicita

Aprobar un presupuesto de **COP 2,4 millones** para financiar el consumo tecnológico de las demostraciones de Manglara a 2.000 estudiantes, con un **tope duro configurado en la cuenta de Google de COP 5,8 millones** que ningún escenario puede superar.

| Concepto | Valor |
|---|---|
| Presupuesto solicitado (escenario alto, 50 sesiones) | **COP 2.365.000** |
| Tope duro — peor caso posible, 50 sesiones | **COP 5.815.000** |
| Si cada grupo recibe las dos demostraciones (100 sesiones): solicitado / tope | COP 4.369.000 / COP 11.271.000 |

La propuesta comercial habla de dos demostraciones de 45 minutos para grupos de hasta 40 estudiantes. Eso son 50 grupos para los 2.000 estudiantes. Si cada grupo recibe las dos demostraciones, son 100 sesiones. Este documento cubre ambas lecturas; falta confirmar cuál aplica.

## 2. Qué se mide y por qué cuesta lo que cuesta

Manglara habla con el estudiante mediante Gemini Live, el servicio de voz en tiempo real de Google. Google cobra por tokens (fragmentos de texto o audio), y en cada intervención de Manglara cobra **todo el contexto acumulado**: las instrucciones de Manglara, su conocimiento del currículo y lo que ya se habló. Por eso el costo depende de dos cosas: cuántas intervenciones hay en la sesión y cuánto pesa el contexto en cada una.

Tarifas oficiales de Google para el modelo en uso, convertidas con la TRM de COP 3.460 por dólar (promedio del año corrido, conservadora):

| Concepto | COP por millón de tokens |
|---|---|
| Entrada de texto (instrucciones y conocimiento de Manglara) | 2.595 |
| Entrada de audio (lo que se ha hablado) | 10.380 |
| Salida de audio (la voz de Manglara) | 41.520 |

El modelo en uso es `gemini-3.1-flash-live-preview`, que tiene el mismo precio que Gemini 4 Live. Se eligió porque su voz suena más natural.

## 3. Consumo real medido

Se midió una conversación real con la versión optimizada de Manglara. Fue una sola conversación, de unos 3 minutos de voz y 6 intervenciones.

| Dato medido | Resultado |
|---|---|
| Contexto inicial por intervención | 12.378 tokens |
| Contexto en la sexta intervención | 15.473 tokens |
| Crecimiento por intervención | unos 620 tokens |
| Voz generada por Manglara, promedio por intervención | unos 400 tokens |
| Ritmo de la conversación | cerca de 2 intervenciones por minuto |
| Costo de esa conversación | **COP 392 a COP 953** |

El rango existe porque el registro de Google no separa cuántos tokens de entrada son texto y cuántos son audio. COP 392 supone que las instrucciones se cobran como texto y solo la conversación como audio. COP 953 supone que todo se cobra como audio, que es la lectura conservadora. Por minuto de voz, esto da entre COP 144 y COP 350.

Esta optimización redujo el contexto base de unos 16.100 a unos 12.000 tokens por intervención (25 % menos) y limita el crecimiento del contexto en sesiones largas.

## 4. Proyección de una sesión de 45 minutos

Se proyecta con los datos medidos. La compresión de contexto activada limita el contexto a un máximo de unos 24.000 tokens. Cada escenario se calcula con las dos lecturas de cobro (mixta y todo audio).

| Escenario | Qué supone | Costo por sesión (mixto – audio) |
|---|---|---|
| A. Esperado | 2 intervenciones por minuto (90 en 45 min), igual a lo medido | COP 11.000 – 19.400 |
| B. Alto | 4 intervenciones por minuto (180). Grupo activo, varias personas hablando | COP 23.300 – 40.100 |
| C. Peor caso posible | 8 intervenciones por minuto (360, una cada 7,5 s), con el contexto siempre en su tope máximo y respuestas largas | COP 75.500 – 109.100 |

El escenario C describe un salón con mucho ruido, donde el micrófono detecta una intervención nueva cada pocos segundos y la conversación nunca baja del tope. Es un límite de diseño, no una expectativa.

## 5. Presupuesto total

### 50 sesiones (una demostración por grupo)

| Rubro | Esperado (A) | Solicitado (B, audio) | Peor caso (C, audio) |
|---|---|---|---|
| Consumo de las 50 sesiones | 550.600 – 971.000 | 2.004.500 | 5.455.700 |
| Ensayos previos (10 sesiones, escenario A audio) | 194.000 | 194.000 | 194.000 |
| Servidor, un mes (mínima configuración comercial) | 165.600 | 165.600 | 165.600 |
| **Total** | **910.000 – 1.331.000** | **2.364.100** | **5.815.300** |

### 100 sesiones (las dos demostraciones por grupo)

| Rubro | Esperado (A) | Solicitado (B, audio) | Peor caso (C, audio) |
|---|---|---|---|
| Consumo de las 100 sesiones | 1.101.100 – 1.941.900 | 4.009.000 | 10.911.500 |
| Ensayos previos (10 sesiones) | 194.000 | 194.000 | 194.000 |
| Servidor, un mes | 165.600 | 165.600 | 165.600 |
| **Total** | **1.460.700 – 2.301.500** | **4.368.600** | **11.271.100** |

Rubros no incluidos por ser despreciables o no medidos: la búsqueda en las cartillas (consultas de texto cortas, estimadas por debajo de COP 100 por sesión) y el IVA.

## 6. Controles para que el gasto no pase del tope

El peor caso solo ocurre si fallan los controles. Estos son los que se aplican:

1. **Tope de gasto en la cuenta de Google:** cuota diaria y alerta al 50 % y 80 % del presupuesto aprobado. Es el control que garantiza el tope duro.
2. **Compresión de contexto activada:** ya está en el código, para la llamada individual y para reuniones. Mantiene el contexto bajo unos 24.000 tokens aunque la sesión se alargue.
3. **Duración máxima de sesión de 45 minutos** y cierre automático por inactividad (Google ya cierra a los 2 minutos sin voz).
4. **Prompt y conocimiento recortados:** ya aplicado. Si se quiere bajar más, mover la introducción del currículo a búsqueda ahorra unos 2.700 tokens por intervención (cerca de 14 % del contexto medio).
5. **Ensayo general con 40 personas simuladas** antes de la primera demostración, leyendo el consumo real por intervención.

## 7. Límites de estas cifras

- La medición real es una sola conversación de unos 3 minutos con una persona. Un grupo de 40 estudiantes no se ha probado; por eso el presupuesto solicitado usa el escenario alto, el doble del ritmo medido.
- Google no desglosa texto y audio en su registro de consumo. Los rangos "mixto – audio" cubren esa incertidumbre; el presupuesto solicitado usa la lectura más cara.
- El modelo `gemini-3.1-flash-live-preview` es una versión preliminar. Google puede cambiar su precio o retirarlo; si eso pasa, hay que cambiar de modelo y repetir la medición.
- La compresión de contexto solo se activa pasados unos 24.000 tokens, cerca de 10 minutos de conversación continua. Esa parte no se ha probado en una sesión larga real.
- Las proyecciones asumen que la voz de las demostraciones es la configurada hoy (Zephyr, con el modelo 3.1).

## 8. Fuentes

- Tarifas: página oficial de precios de Gemini API (Google AI Studio), consultada el 7 de diciembre de 2026.
- TRM y costo de servidor: `docs/precios-colombia.md` (TRM promedio del año corrido COP 3.460; servidor mínimo comercial COP 165.600 al mes).
- Consumo: registro del servidor de desarrollo, línea `turn complete (tokens: …)`, conversación del 7 de diciembre de 2026.
