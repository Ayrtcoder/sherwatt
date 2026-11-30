# Datos de prueba

`consumo_recorte.csv.gz`: recorte del consumo de Oechsle Salaverry exportado por
Zeia. Trae 5 días completos (2026-05-18, 2026-05-19, 2026-07-21, 2026-07-22 y
2026-08-01) con las filas tal como vienen, incluidas las repetidas, y las 8
columnas que usa la ingesta más "Dispositivo".

Se arma desde `backend/` con:

```
python -m scripts.crear_recorte "../data/crudo/Data Zeia Prueba - 2026-04-01 al 2026-09-30.csv" tests/fixtures/consumo_recorte.csv.gz --dias 2026-05-18 2026-05-19 2026-07-21 2026-07-22 2026-08-01
```
