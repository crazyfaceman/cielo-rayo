"""
Rayos sobre Chile desde el satélite GOES-19 (NOAA GLM, dominio público).
Baja los archivos de los últimos ~40 min del bucket público de NOAA en AWS
y escribe rayos.json: [[lat, lon, epoch], ...] dentro de la zona de Chile.
"""
import concurrent.futures as cf
import datetime as dt
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import netCDF4
import numpy as np

BUCKET = "https://noaa-goes19.s3.amazonaws.com"
WINDOW_MIN = 40
# Chile continental + franja de Argentina (para ver tormentas que se acercan)
LAT_MIN, LAT_MAX, LON_MIN, LON_MAX = -56.5, -17.0, -78.0, -64.0
CELL = 0.04
NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}


def list_keys(prefix):
    keys, token = [], None
    while True:
        url = f"{BUCKET}/?list-type=2&prefix={prefix}" + (f"&continuation-token={urllib.parse.quote(token)}" if token else "")
        root = ET.fromstring(urllib.request.urlopen(url, timeout=30).read())
        keys += [c.find("s3:Key", NS).text for c in root.findall("s3:Contents", NS)]
        nxt = root.find("s3:NextContinuationToken", NS)
        if nxt is None:
            return keys
        token = nxt.text


def start_of(key):
    m = re.search(r"_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})", key)
    y, doy, hh, mm, ss = map(int, m.groups())
    return dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(days=doy - 1, hours=hh, minutes=mm, seconds=ss)


def download(key):
    try:
        return key, urllib.request.urlopen(f"{BUCKET}/{key}", timeout=60).read()
    except Exception as e:
        print("error", key, e, file=sys.stderr)
        return key, None


def flashes(key, raw):
    # HDF5 no es seguro con hilos: se descarga en paralelo pero se lee de a uno.
    with netCDF4.Dataset("f", memory=raw) as ds:
        lat = np.asarray(ds.variables["flash_lat"][:], dtype=float)
        lon = np.asarray(ds.variables["flash_lon"][:], dtype=float)
        # Solo rayos de buena calidad (0 = bueno): descarta reflejos del sol y otras falsas detecciones.
        q = ds.variables.get("flash_quality_flag")
        good = np.asarray(q[:]) == 0 if q is not None else np.ones(lat.shape, bool)
    ok = good & (lat >= LAT_MIN) & (lat <= LAT_MAX) & (lon >= LON_MIN) & (lon <= LON_MAX)
    t = int(start_of(key).timestamp())
    return [[round(a, 3), round(b, 3), t] for a, b in zip(lat[ok], lon[ok])]


def main(out):
    now = dt.datetime.now(dt.timezone.utc)
    since = now - dt.timedelta(minutes=WINDOW_MIN)
    keys = []
    for h in (since, now):
        keys += list_keys(f"GLM-L2-LCFA/{h:%Y}/{h.timetuple().tm_yday:03d}/{h:%H}/")
    keys = sorted({k for k in keys if start_of(k) >= since})
    out_f = []
    with cf.ThreadPoolExecutor(16) as ex:
        for key, raw in ex.map(download, keys):
            if raw is None:
                continue
            try:
                out_f += flashes(key, raw)
            except Exception as e:  # un archivo malo no debe botar todo
                print("error", key, e, file=sys.stderr)
    # Se agrupan en celdas de ~4 km: [lat, lon, cantidad, último epoch]. Así el archivo pesa poco.
    cells = {}
    for la, lo, t in out_f:
        k = (round(la / CELL) * CELL, round(lo / CELL) * CELL)
        c = cells.get(k)
        cells[k] = [1, t] if c is None else [c[0] + 1, max(c[1], t)]
    flat = [[round(k[0], 2), round(k[1], 2), v[0], v[1]] for k, v in cells.items()]
    data = {"generated": int(now.timestamp()), "source": "NOAA GOES-19 GLM", "files": len(keys),
            "format": "lat,lon,count,epoch", "cells": flat}
    with open(out, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    print(f"{len(keys)} archivos, {len(out_f)} rayos en {len(flat)} celdas")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "rayos.json")
