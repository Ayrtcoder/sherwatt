# Requisitos — Sherwatt

Qué debe hacer la app y cómo sabemos que está bien. No habla de tecnología: eso
está en `design.md`.

## Contexto

- **Usuario:** gerente general de una empresa con varias sedes (cadenas de comida
  rápida, bancos, tiendas por departamento) que gasta más de S/ 50 000 al mes
  en energía. No tiene conocimientos de electricidad.
- **Lo que pidió el CEO de Zeia:** detectar fallas, mostrar dónde se gasta más y
  dar soluciones claras y sencillas, que funcionen para cualquier sede.
- **Solución esperada (página del reto):** prototipo web o chatbot con un agente de
  IA que lea los diagramas unifilares y el consumo, detecte patrones y explique
  las recomendaciones.
- **Datos de prueba:** tienda Oechsle Salaverry, abril a septiembre de 2026
  (CSV de consumo por minuto, 6 recibos de Kallpa, plano eléctrico en 7 hojas).

## Historias de usuario

- **H1.** Como gerente, quiero ver mis sedes ordenadas por cuánta plata puedo
  recuperar, para saber por dónde empezar.
- **H2.** Como gerente, quiero agregar una sede subiendo sus archivos, sin tener
  que configurar nada técnico.
- **H3.** Como gerente, quiero saber en qué se va la plata de una sede, por área y
  por tipo de cobro.
- **H4.** Como gerente, quiero saber qué está fallando en una sede y cuánto me cuesta.
- **H5.** Como gerente, quiero una lista corta de qué hacer, con quién lo hace,
  cuánto ahorra y qué tan urgente es.
- **H6.** Como gerente, quiero preguntar en lenguaje normal y recibir respuestas
  claras con su prueba.

## Requisitos funcionales

Cada requisito tiene criterios de aceptación (CA). Los valores de Salaverry son
los esperados con los datos entregados; las pruebas los verifican con la
tolerancia indicada.

### R1. Mis sedes (H1)

- La pantalla lista las sedes con: nombre, estado (procesando, lista, con error),
  gasto mensual promedio en S/, plata recuperable al año en S/ y número de fallas.
- Ordenadas por plata recuperable, de mayor a menor.
- **CA1.1:** con la base de demo, aparece Salaverry en estado "lista".
- **CA1.2:** su gasto mensual promedio es de unos S/ 143 800 (±2 %), con el tipo
  de cambio de referencia de S/ 3,45 por dólar.

### R2. Agregar sede (H2)

- El gerente ingresa el nombre de la sede y sube:
  - el consumo en CSV o comprimido en ZIP (formato de exportación de Zeia);
  - el plano eléctrico en PDF o imagen (una o varias hojas);
  - uno o varios recibos en PDF.
- El procesamiento corre en segundo plano y la pantalla muestra el avance por
  etapas (consumo, plano, recibos, análisis).
- Si un archivo no se puede leer, el mensaje dice cuál y por qué, en lenguaje simple.
- **CA2.1:** subir los archivos de Salaverry crea una sede nueva que, al terminar,
  muestra los mismos resultados que la sede de demo.
- **CA2.2:** un ZIP sin CSV adentro muestra: "El archivo de consumo no contiene un
  CSV. Sube el archivo que exporta Zeia."

### R3. Lectura del plano (agente)

- El agente convierte el plano en un árbol: transformadores → tableros generales
  → tableros → equipos, con la potencia de diseño cuando aparezca.
- Cada elemento queda como "confirmado" o "a confirmar".
- El árbol se vincula con los medidores del consumo por nombre; lo que no
  coincide se marca para revisión.
- **CA3.1:** en Salaverry, el árbol incluye los transformadores TR-1 (630 kVA) y
  TR-2 (1 250 kVA), y los tableros TG-TR1, TG-TR2 y TGE-TR1.
- **CA3.2:** el tablero TG-TR2 queda vinculado a sus 8 medidores: Chiller 1,
  Chiller 2, TF-BAHP, TF-BAHS, TF-UMAS 1, TF-UMAS 2, TF-VM y SUBTD TG-TR2.
- **CA3.3 (etapa 2, opcional):** el plano también se acepta en DWG.

### R4. Lectura de recibos (agente)

- El agente extrae de cada recibo: mes, energía (MWh y precio), demanda en
  horario caro y fuera de él, potencia contratada, cada cargo con su monto y
  moneda, y los totales.
- Python valida que la suma de los cargos coincida con el total del recibo
  (tolerancia S/ 1 o USD 1). Si no coincide, el recibo queda "a revisar".
- **CA4.1:** los 6 recibos de Salaverry pasan la validación.
- **CA4.2:** precio de la energía por mes (USD/MWh): abr 38,59 · may 39,15 ·
  jun 39,20 · jul 103,85 · ago 110,67 · set 127,52.
- **CA4.3:** solo por la subida del precio, se paga de más, con IGV: julio
  S/ 60 300, agosto S/ 64 000 y septiembre S/ 77 000 (±1 %); unos S/ 67 100 al
  mes en promedio.

### R5. Limpieza del consumo

- Unidades convertidas a kW/kVAr; duplicados eliminados; medidores que miden lo
  mismo detectados; intervalos de 15 minutos.
- **CA5.1:** en Salaverry se eliminan 795 filas duplicadas.
- **CA5.2:** "Red normal" y "Llave General TGE-TR1" se detectan como el mismo
  circuito (correlación ≥ 0,99) y se cuentan una sola vez.
- **CA5.3:** la energía medida cubre entre 80 % y 83 % de la facturada cada mes.

### R6. Pantalla "¿En qué se va tu plata?" (H3)

- Gasto en soles por área (cada tablero general y "sin medir") y por tipo de
  cobro (electricidad, cargos por demanda, multas y otros), por mes.
- Indica que el reparto por área es estimado.
- **CA6.1:** en Salaverry, reparto de los 6 meses (±2 puntos): aire acondicionado
  43,63 % (S/ 62 740 al mes), tienda (TG-TR1) 27,35 % (S/ 39 330), sin medir
  16,46 % (S/ 23 665), emergencia (TGE-TR1) 12,56 % (S/ 18 064).
- **CA6.2:** recibo total de septiembre: unos S/ 192 600 (±1 %).

### R7. Pantalla "Lo que está fallando" (H4)

- Lista de hallazgos ordenados por plata en juego. Cada uno con título simple,
  explicación, monto en S/, certeza y evidencia consultable.
- Hallazgos esperados en Salaverry (ver detectores en `design.md`):
  - **CA7.1 Equipo antimulta que no rinde:** el banco de condensadores de TG-TR2
    compensa una mediana de 55–65 kVAr en horario de tienda, frente a 129 kVAR
    de sus escalones. Multa de S/ 946 a S/ 1 526 al mes con IGV. Certeza:
    rendimiento confirmado, causa a verificar.
  - **CA7.2 Equipo apagado varios días:** Chiller 2 sin funcionar en horario de
    tienda 14 días: 1, 2 y 10 de mayo; 1, 2, 3, 4, 8, 9, 15, 16, 17, 18 y 19 de
    agosto.
  - **CA7.3 Noches fuera de lo normal:** con el horario cerrado detectado de los
    datos (23:00 a 8:00) y contando solo noches con al menos 85 % de datos,
    28 noches superan el doble de la noche típica (mediana
    de unos 37 kW); la peor, la del 18 al 19 de mayo, con unos 154 kW en promedio.
    Ahorro posible: unos S/ 2 400 al mes con IGV (julio a septiembre, a precio
    de septiembre) si cada noche bajara a la de las mejores (unos 7 kW).
  - **CA7.4 Cerca del límite del contrato:** de 686 kW contratados, la demanda
    máxima llegó a 676,52 kW en septiembre (98,6 %) y a 667,90 kW en junio
    (97,4 %).
  - **CA7.5 Cobro sobre más de lo medido:** en abril y mayo, el cargo VAD de
    horario caro se cobró sobre 647 kW, más que la demanda máxima real en ese
    horario (559,46 kW en abril, +15,6 %; 589,44 kW en mayo, +9,8 %). En los
    demás meses la diferencia es menor a 5 % y no se reporta. Certeza: probable,
    a verificar con el proveedor.

### R8. Pantalla "Qué hacer" (H5)

- Acciones derivadas de los hallazgos, cada una con: qué hacer, quién lo hace,
  costo estimado (o "por cotizar"), ahorro estimado en S/ y urgencia
  (ya / este mes / planificar).
- **CA8.1:** las acciones se ordenan por urgencia y, dentro de cada urgencia,
  por ahorro anual (las de ahorro desconocido al final). En Salaverry, las dos
  primeras son revisar qué queda prendido con la tienda cerrada (hasta unos
  S/ 29 000 al año) y revisar el equipo que evita la multa (unos S/ 15 400 al
  año).
- **CA8.2:** ninguna acción usa siglas sin explicar en su título.
- **CA8.3:** en Salaverry aparece la acción de probar con un solo equipo de frío
  (chiller) en horas de poca carga: los dos funcionan juntos el 82 % del
  horario de tienda, con promedios de 89 y 77 kW frente a 275 kW de diseño
  cada uno. Certeza: probable, a verificar con mantenimiento.

### R9. Chat (H6)

- Responde preguntas sobre la sede en lenguaje simple y en español.
- Obtiene los números consultando herramientas (funciones de Python); cita de
  dónde salen.
- Si no tiene el dato, lo dice.
- **CA9.1:** a "¿Por qué pagué más en septiembre si consumí menos?" responde que
  desde julio cada unidad de electricidad cuesta casi el triple que entre abril
  y junio (promedio de 114 frente a 39 USD/MWh), con las cifras de CA4.2.
- **CA9.2:** a una pregunta fuera de tema, responde que solo puede ayudar con la
  energía de las sedes.

### R10. Revisor de claridad (agente)

- Antes de guardar los textos de las 3 pantallas, un agente revisa que no haya
  siglas sin explicar, que los montos estén en soles y que cada hallazgo tenga
  certeza y evidencia. Si algo falla, devuelve el texto al asesor (máximo 2 veces).
- **CA10.1:** ningún título visible de Salaverry contiene "kVAr", "VAD", "HVAC",
  "UMA" o "kW".

## Requisitos no funcionales

- **NF1. Números solo desde Python:** toda cifra visible sale de código probado.
- **NF2. Cualquier sede:** ningún nombre, valor o fecha de Salaverry escrito en el código.
- **NF3. Rendimiento:** procesar una sede completa tarda menos de 10 minutos; cada
  pantalla carga en menos de 2 segundos con la sede ya procesada.
- **NF4. Costo:** analizar una sede cuesta menos de USD 1 en llamadas a la IA; una
  pregunta del chat, menos de USD 0,05.
- **NF5. Demo sin internet:** con la sede de demo cargada, las 3 pantallas
  funcionan sin conexión (el chat y "agregar sede" sí necesitan internet).
- **NF6. Seguridad:** ningún secreto en el repositorio; `.env.example` documenta
  las variables.
- **NF7. Proveedor de IA intercambiable:** cambiar de Gemini a Claude es cambiar
  `LLM_PROVIDER` en `.env`.
- **NF8. Reproducible:** con el repositorio y `python -m scripts.cargar_demo`,
  cualquier persona obtiene la sede de demo sin datos crudos ni claves de IA.
- **NF9. Escalable:** agregar un detector nuevo es agregar un archivo en
  `services/detectors/` y registrarlo, sin tocar el resto.

## Fuera de alcance

- Usuarios, inicio de sesión y permisos.
- App para celular.
- Conexión en tiempo real con medidores (Zeia entrega los datos).
- Control automático de equipos.
- Costos reales de proveedores para las inversiones (se muestran "por cotizar").
- Despliegue en internet (opcional, no da puntos).
