# Fundamentos visuales de Sherwatt

## Identidad y jerarquía

Combina una estética moderna, cercana y ligera con formalidad corporativa. Toma de ZEIA la inspiración para el carácter energético y desarrolla una identidad propia con tipografía, composición y recursos gráficos de Sherwatt. Usa el tono de detective energético cuando ayude a entender la interfaz, por ejemplo «casos» para hallazgos y «pistas» para la evidencia. El modo claro es el principal. Mantén una composición minimalista y reserva los gradientes para momentos puntuales de identidad. Evita copiar elementos de marca de ZEIA y evita brillos y efectos futuristas exagerados.

Haz visible el objetivo principal de cada pantalla mediante el título, el contenido prioritario y la acción principal cuando corresponda. Usa tarjetas para agrupar información relacionada y gráficos para responder preguntas concretas. Reduce tarjetas, gráficos o adornos cuando compitan con el objetivo principal. En los gráficos, identifica las series con etiquetas y, cuando haga falta, marcadores o patrones. Acompaña cada gráfico con un resumen legible que indique su conclusión y las unidades de sus datos.

## Tokens de color

Centraliza los valores en el tema Tailwind/shadcn mediante variables CSS. Los componentes consumen roles semánticos y estados del tema. Valida cada combinación antes de asignarle un uso.

| Rol semántico | Color | Valor | Uso previsto |
| --- | --- | --- | --- |
| Texto principal e identidad | Deep Petrol | `#123B43` | Títulos, texto principal y marca propia |
| Acento de marca | Energy Cyan | `#00AEC5` | Acentos puntuales de identidad |
| Acción principal | Active Teal | `#007C83` | Fondo de acciones principales con texto blanco |
| Acento suave | Smart Mint | `#87DEC5` | Fondos de énfasis suave con texto oscuro validado |
| Superficie | Surface | `#FFFFFF` | Tarjetas, paneles y contenido elevado |
| Fondo | Background | `#F5F8F8` | Fondo general en modo claro |
| Separación | Border | `#DDE7E7` | Separadores y bordes decorativos |
| Texto secundario | Secondary Text | `#52676C` | Descripciones y metadatos legibles |
| Ahorro | Success | `#16866B` | Señal visual de ahorro, acompañada de texto |
| A verificar | Warning | `#B7791F` | Señal de revisión o causa por confirmar |
| Falla | Critical | `#C24141` | Señal de falla o error, acompañada de texto |

Define roles de primer plano, fondo, borde y foco para los estados que lo requieran. Cuando un color de estado tenga contraste insuficiente para texto, usa un texto oscuro validado y conserva el color como acento donde corresponda. Usa un borde o indicador con contraste suficiente cuando sea necesario para identificar un control.

## Tipografía, espaciado y superficies

| Familia de tokens | Roles propuestos |
| --- | --- |
| Tipografía | Plus Jakarta Sans para títulos e identidad. Inter para texto, montos, datos y componentes. Empaqueta ambas fuentes localmente para la demo sin conexión. |
| Espaciado | Base de 4 px. Usa 4 u 8 px para elementos relacionados, 12 o 16 px dentro de controles y tarjetas, y 24 o 32 px entre grupos o secciones. |
| Bordes | Radio de 8 px para controles, 12 px para tarjetas y paneles. Usa el token de separación para contornos decorativos y un token de foco específico para interacción. |
| Sombras | Define roles para superficie plana, elevación suave y capa superpuesta. Reserva las sombras suaves para diferenciar capas cuando la separación visual lo necesite. |

Reutiliza los tokens del tema en cada componente y agrega un rol compartido cuando el patrón lo justifique. Evita valores puntuales de color, espaciado, radio y sombra en los componentes.

## Verificación de accesibilidad

- Comprueba el contraste de cada par real de primer plano y fondo según [WCAG 2.2 AA](https://www.w3.org/TR/WCAG22/). Usa al menos 4,5:1 para texto normal, 3:1 para texto grande y 3:1 para las partes de controles e indicadores y los elementos gráficos necesarios para entender la información. En un gradiente, verifica la zona de menor contraste bajo el contenido. Incluye los estados interactivos que correspondan.
- Como referencia, el texto blanco sobre Active Teal alcanza 4,99:1. Sobre Energy Cyan alcanza 2,67:1 y sobre Warning alcanza 3,64:1. Usa otra combinación validada para texto normal en estos dos últimos fondos.
- Recorre las interacciones con teclado. Comprueba el orden de foco, la activación de controles y la visibilidad del foco, incluso junto a paneles fijos. Cuando haya diálogos, comprueba el cierre con Escape y el retorno del foco al control que los abrió.
- Combina etiquetas visibles e iconografía Lucide para estados y certeza. Diferencia el impacto estimado del confirmado con texto explícito. Usa el color como refuerzo y proporciona un nombre accesible para todo control representado solo por un ícono.

## Gráficos y divulgación progresiva

- Usa el tratamiento común de ejes, cuadrícula, tooltip y foco. Fondo blanco, borde suave, radio de control, sombra de superficie y cursor teñido de teal.
- Usa rellenos sin contornos oscuros y redondea los extremos externos de las pilas. Distingue series con etiquetas o patrones además del color. Conserva el foco visible para teclado y respeta el movimiento reducido.
- Muestra las mediciones originales, fuentes, unidades y alcance en el detalle técnico. Revisa las interacciones a 320 y 1280 px.

## Montos y fechas

- Muestra los montos en soles con espacios entre miles y sin decimales, como «S/ 67 108». Usa `formatSoles` también en tablas, gráficos y evidencias monetarias. Distingue cero, negativo y monto ausente. La presentación conserva el valor de origen.
- Conserva los decimales de las mediciones técnicas. Presenta las fechas de evidencia en español respetando el día registrado. Para un perfil agrupado por hora, identifica la hora como parte del perfil.
