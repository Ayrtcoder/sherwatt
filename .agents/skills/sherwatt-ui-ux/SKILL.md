---
name: sherwatt-ui-ux
description: Diseña y revisa la experiencia de usuario de Sherwatt, incluidos los recorridos entre pantallas, formularios, estados, gráficos, evidencia y chat contextual.
---

# Experiencia de usuario de Sherwatt

Lee [AGENTS.md](../../../AGENTS.md), la tarea vigente en [specs/tasks.md](../../../specs/tasks.md), sus criterios en [specs/requirements.md](../../../specs/requirements.md) y las secciones 8 a 10 de [specs/design.md](../../../specs/design.md). Respeta las rutas, pestañas, funcionalidades y contratos vigentes. Consulta [sherwatt-design-system](../sherwatt-design-system/SKILL.md) para las decisiones visuales.

## Guía al usuario hacia la siguiente acción

- Define un objetivo y una acción principal reconocibles por pantalla. Usa español cotidiano y profesional. El usuario debe poder identificar de inmediato qué pasa, cuánto dinero representa en soles y qué puede hacer. Explica por qué podría estar pasando cuando haya respaldo. Quita pasos y decisiones que no ayuden a completar el recorrido.
- Presenta primero la conclusión en lenguaje sencillo. Ofrece evidencia, fuentes y detalles técnicos bajo demanda para que el mismo recorrido sirva a personas con distintos niveles de experiencia digital, administradores y especialistas. Conserva las cifras, unidades, periodos y precisión de origen.
- Distingue hechos medidos, estimaciones, causas posibles y recomendaciones. Expresa los ahorros como potenciales y atribuye problemas a equipos concretos solo cuando haya evidencia. Si el análisis no detectó hallazgos, describe ese resultado sin afirmar que la sede está libre de problemas. Usa únicamente funcionalidades, métricas y datos respaldados por las especificaciones y el contrato.

## Respeta los recorridos de la sede

- Mantén nombres, orden y señales de ubicación consistentes entre «Mis sedes», «Agregar sede» y el detalle. Conserva las tres pestañas del detalle y haz que cada una se entienda sin consultar el chat.
- **¿En qué se va tu plata?** Muestra el gasto por área y tipo de cobro e identifica el reparto estimado. En cada gráfico, usa un título claro, unidades, leyenda cuando haya series que distinguir y una interpretación textual breve respaldada por los datos. Distingue las series o estados mediante etiquetas, patrones o marcadores además del color.
- **Lo que está fallando.** Ordena los hallazgos por impacto económico. Explica el efecto y la certeza, y permite consultar la evidencia desde el hallazgo.
- **Qué hacer.** Ordena por urgencia y luego por ahorro anual, con el ahorro desconocido al final de cada grupo. Indica qué acción concreta y viable se puede tomar, quién la realiza, cuánto cuesta o si está por cotizar, y cuánto podría ahorrarse si el dato está disponible.
- **Chat.** Mantén las preguntas y respuestas en el contexto de la sede. Muestra las fuentes y comunica con claridad cuándo falta un dato. El chat complementa el análisis de las pestañas.

## Haz recuperables los estados y los errores

- En formularios, explica junto a cada campo qué se pide y qué archivos se aceptan. Si hay un error, identifica el campo o archivo afectado, explica el problema y ofrece la corrección en lenguaje sencillo. Conserva las entradas válidas cuando sea posible. Evita códigos, excepciones y términos internos como mensaje principal.
- Distingue carga, error, éxito y ausencia de datos cuando correspondan. Indica el siguiente paso disponible. En «Agregar sede», diferencia la recepción de archivos de la finalización del análisis y muestra el avance por las etapas previstas.
- Revisa que la navegación, la acción principal, los mensajes y el acceso a la evidencia sigan siendo utilizables en pantallas estrechas, con teclado y con lector de pantalla.

## Nivel ejecutivo en cada recorrido

- Da la bienvenida en Mis sedes. Distingue el establecimiento, los archivos y el avance en Agregar sede.
- Muestra el monto mensual y las barras por área en gasto. Ofrece la tabla mensual y las explicaciones completas bajo demanda.
- Adapta iconos y comparaciones al tipo de caso. Conserva el resumen, las mediciones originales y el alcance en Ver pistas.
- Muestra el ahorro potencial de la sede cuando esté disponible. Permite acceder a todas las acciones del caso en su orden original y volver al caso desde una acción.
