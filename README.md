# cielo-rayo

Rayos detectados sobre Chile por el satélite GOES-19 (sensor GLM de NOAA, datos de dominio público).
Cada 5 minutos se publica `rayos.json` en el release `live`:

`https://github.com/crazyfaceman/cielo-rayo/releases/download/live/rayos.json`

Formato: `{"generated": epoch, "cells": [[lat, lon, cantidad, epoch], ...]}` — rayos de los últimos ~40 minutos agrupados en celdas de ~4 km.

## Historial (7 días)

`https://github.com/crazyfaceman/cielo-rayo/releases/download/historial/rayos-AAAA-MM-DD.json.gz` (un archivo por día UTC; formato en `history.py`).

## Nubes

`https://github.com/crazyfaceman/cielo-rayo/releases/download/live/nubes.bin.gz` (cada 10 min; formato en `nubes.py`).
