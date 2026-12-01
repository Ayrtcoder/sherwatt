# Plano eléctrico de Oechsle Salaverry: lectura de referencia (F3)

Lectura hecha a mano del plano entregado por Zeia, para comparar contra la salida
del lector de plano con IA (B8). Fuente principal: lámina **TxD_SA-IE-02**
("Diagrama unifilar del sistema eléctrico en media tensión 22,9 kV"), revisión A,
19-07-2021, elaborada por ITS Electromecatrónica.

Regla de uso: cuando el plano da dos cifras distintas para lo mismo, se anotan las
dos. La app no elige: aplica la regla de D§6 y deja el elemento "a confirmar".

## Láminas del plano

Cada lámina es un PDF de una página, A1 (841 × 594 mm). "Layout1" es el archivo
`Diagrama unifilar-Layout1_BN.pdf` (versión en blanco y negro), y así las demás.

| Archivo | Lámina | Contenido |
| --- | --- | --- |
| Layout1 | IE-01 | Leyenda y cuadros de carga (copiados de "Tienda San Borja, junio 2012": no son de Salaverry) |
| Layout5 | IE-02 | **Diagrama unifilar general**: media tensión, transformadores, tableros generales y bancos de condensadores |
| Layout2 | IE-03 | Diagrama unifilar de alumbrado, pisos 1 a 3 (TD-A1, TD-A2, TD-A3) |
| Layout6 | IE-04 | Diagrama unifilar de alumbrado: piso 4 (TD-A4) y alumbrado de emergencia (TDE-A1 a TDE-A4) |
| Layout3 | IE-05 | Diagrama unifilar de tomacorrientes |
| Layout7 | IE-06 | Diagrama unifilar de fuerza |
| Layout4 | IE-07 | Diagrama unifilar de sistema estabilizado (cómputo) |

## Elementos (lámina IE-02)

| Elemento (como aparece en el plano) | Tipo | Se alimenta de | Potencia o capacidad | Observaciones |
| --- | --- | --- | --- | --- |
| Celda de llegada N.º 1 | celda de media tensión | S.E. del centro comercial | 24 kV, 630 A, 20 kA | Cable N2XSY 3-1x50 mm², 18/30 kV |
| Celda de salida N.º 1 y N.º 2 | celdas de media tensión | Celda de llegada | 24 kV, 630 A, 20 kA | Fusibles: 63 A (N.º 1) y 100 A (N.º 2) |
| TR-1 (celda de transformación N.º 1, tienda) | transformador | Celda de salida N.º 1 (fusible 63 A), media tensión 22,9 kV | **630 kVA**, 22,9 / 0,40-0,23 kV, YNyn6, Vcc 6 % | |
| TR-2 (celda de transformación N.º 2, aire acondicionado) | transformador | Celda de salida N.º 2 (fusible 100 A), media tensión 22,9 kV | **1 250 kVA**, 22,9 / 0,46 kV, YNd5, Vcc 6 % | |
| TG-TR1 (sala de ventas, normal, tienda) | tablero general | TR-1 | Carga instalada 672,08 kW; máxima demanda 602,81 kW | Interruptor general 3x1600 A. La suma de sus 8 alimentadores da 430,4 kW, no 672,08 |
| TG-TR2 (TF-AA), aire acondicionado, normal | tablero general | TR-2 | Carga instalada 1 009,32 kW; máxima demanda **1 005,47 kW** | Interruptor general 3x2000 A. Sus alimentadores suman 827,43 kW (745,83 directos + 81,60 de SUBTD), no 1 009,32. Medido en 2026: máximo 394 kW |
| TGE-TR1 (emergencia) | tablero general | TTA-TR1 | Carga instalada 253,04 kW; máxima demanda 237,39 kW | Interruptor general 3x800 A. Sus alimentadores suman 261,34 kW (8,3 kW más que la carga instalada) |
| TTA-TR1 (sala de ventas, transferencia automática) | tablero de transferencia | Barra de TG-TR1 y grupo electrógeno | Dos interruptores 3x800 A | Alimenta a TGE-TR1. En el mismo plano también se llama "TTA-TI (tienda)" |
| Grupo electrógeno (TG-E) | grupo electrógeno | — | **300 kW prime**, 3 fases, 60 Hz, 380-220 V, cos φ 0,80 | Interruptor 800 A regulable |
| Banco de condensadores de TG-TR1 | banco de condensadores | TG-TR1 | Título: **100 kVAR**, 380 V. Escalones: 3 × 20 kVAR = **60 kVAR** | Escalón 1 fijo (CPF), escalones 2 y 3 automáticos (C1.1, C2.1) |
| Banco de condensadores de TG-TR2 | banco de condensadores | TG-TR2 | Título: **220,8 kVAR**, 460 V. Escalones: 5 × 25,8 kVAR = **129 kVAR** | Escalón 1 fijo (CPF), escalones 2 a 5 automáticos (C11, C21, C31, C41) |

### Alimentadores de TG-TR2 (aire acondicionado)

| Alimentador | Equipo | Potencia de diseño |
| --- | --- | --- |
| AA-01 (TDF-CH) | Chiller 1 | **275 kW** |
| AA-02 (TDF-CH) | Chiller 2 | **275 kW** |
| AA1.01 | TF-BAHP | 33,57 kW |
| (sin código) | TF-BAHS | 44,76 kW |
| AA1.04 | TF-UMAS1 (equipo UMA-1-02) | 55,95 kW |
| AA1.05 | TF-UMAS2 (equipo UMA-1-03) | 55,95 kW |
| AA1.06 | TF-VM (equipo UMA-1-04) | 5,60 kW |
| C-8 | SUBTD-TG-TR2 (a través de un transformador seco de 80 kVA, 460/400-230 V) | Alimenta a TDF-AA1 (59,10 kW) y TDF-F (22,50 kW) |

Los 8 alimentadores coinciden con los 8 medidores de TG-TR2 del CSV de Zeia
(Chiller 1, Chiller 2, TF-BAHP, TF-BAHS, TF-UMAS 1, TF-UMAS 2, TF-VM y
SUBTD TG-TR2 (TF-AA1)).

### Alimentadores de TG-TR1 (tienda)

| N.º | Tablero | Potencia de diseño |
| --- | --- | --- |
| 1 | TD-A1 | 86 kW |
| 2 | TD-A2 | 86 kW |
| 3 | TD-T1 | 29,56 kW |
| 4 | TD-A4 | 86 kW |
| 5 | TD-A3 | 86 kW |
| 6 | TD-T2 | 29,56 kW |
| 7 | TD-T3 | 24,90 kW |
| 8 | TD-TFIN | 2,38 kW |
| 9, 10 | Reserva | — |
| 11 | Cargador batería GE | — |
| 12 | RESISTENCIA CALEFAC. G.E. (así impreso) | — |

### Alimentadores de TGE-TR1 (emergencia)

| N.º | Tablero | Potencia de diseño |
| --- | --- | --- |
| 1E | TDE-A1 | 17,14 kW |
| 2E | TDE-A2 | 20,24 kW |
| 3E | TDE-A3 | 21,33 kW |
| 4E | TDE-A4 | 21,33 kW |
| 5E | TD-UPS1 | 31,30 kW |
| 6E | TD-UPS2 | 14,00 kW |
| 7E | TDF-AAE | 23,45 kW |
| 8E | TD-CR1 | 2,30 kW |
| 9E | TD-CR2 | 2,30 kW |
| 10E | TD-FE | 104,75 kW |
| 13E | INTERRUPTOR POTENCIA | — |
| 14E | Alumbrado sala técnica | 1,60 kW |
| 15E | Tomacorrientes sala técnica | 1,60 kW |

1E a 15E son números de alimentador, no códigos: en `plano_referencia.json` van
como alias. 13E, 14E y 15E no tienen código propio.

## Contradicciones del plano

| Qué | Cifra 1 | Cifra 2 | Cifra 3 | Dónde |
| --- | --- | --- | --- | --- |
| Banco de TG-TR2 | 220,8 kVAR (título del banco) | 216 kVAR (esquema de montante) | 129 kVAR (suma de 5 escalones de 25,8) | IE-02 |
| Banco de TG-TR1 | 100 kVAR (título y montante) | 60 kVAR (suma de 3 escalones de 20) | — | IE-02 |
| Transformador de SUBTD-TG-TR2 | 80 kVA, tipo seco (junto a SUBTD-TG-TR2) | 400 kVA (esquema de montante) | — | IE-02 |
| Tensión de TG-TR1 | 0,40-0,23 kV (secundario de TR-1) y 380 V (banco) | 460 V (esquema de montante) | — | IE-02 |
| Carga de TG-TR1 | 672,08 kW (carga instalada del tablero) | 430,4 kW (suma de sus 8 alimentadores) | — | IE-02 |
| Carga de TG-TR2 | 1 009,32 kW (carga instalada del tablero) | 827,43 kW (suma de alimentadores, incluido SUBTD) | — | IE-02 |
| Cuadros de carga | Los 3 cuadros de IE-01 (resumen, TG-TR1, TG-TR2) dicen "Tienda San Borja, junio 2012", 380-220 V; el resumen pone TR de 800 kVA (TG-TR1) y 630 kVA (TG-TR2) | IE-02: TR-1 630 kVA, TR-2 1250 kVA a 460 V | — | IE-01 vs IE-02 |

## Diseño frente a lo medido (para el detector plano_vs_real)

Lo medido sale de `consumo_15min` (promedios de 15 minutos, del 1 de abril al 30 de
septiembre de 2026).

| Elemento | Diseño | Medido en 2026 (CSV de Zeia) |
| --- | --- | --- |
| TG-TR2 (aire acondicionado) | 1 005,47 kW de máxima demanda | Máximo 394 kW (cada 15 minutos) |
| TG-TR1 (tienda) | 602,81 kW de máxima demanda | Máximo 154 kW |
| TGE-TR1 (emergencia) | 237,39 kW de máxima demanda | Máximo 74 kW |
| Chiller 1 y Chiller 2 | 275 kW cada uno | Máximos 191 y 194 kW; promedio en horario de tienda (intervalos de 9:00 a 20:45): 89 y 77 kW |
| TD-A1 a TD-A4 (alumbrado por piso) | 86 kW cada uno | Máximos: TD-A1 50,3; TD-A2 45,7; TD-A3 38,4; TD-A4 37,5 kW |
| TD-FE | 104,75 kW | Máximo 29,6 kW (un solo pico; el siguiente valor más alto es 22,5 kW) |

## Detalles menores (no cambian ningún cálculo)

- En la leyenda de IE-02, el número 4 es TR-1 y el 5 es TR-2; en el dibujo, TR-1 lleva el 5 y TR-2 el 4.
- A la salida de cada transformador el dibujo pone un interruptor 3x1250 A (Masterpact), con
  transformadores de corriente de 1250/5 A (TR-1) y 2000/5 A (TR-2). Los interruptores generales
  de los tableros son 3x1600 A (TG-TR1) y 3x2000 A (TG-TR2).
- La leyenda pide medidores "similares al PM 710"; junto a los tableros dice PM 820.
