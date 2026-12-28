"""
Nubes sobre Chile desde el satélite GOES-19 (NOAA ABI, dominio público), cada 10 minutos.
Une la máscara de nubes (ABI-L2-ACMF) con el espesor óptico (ABI-L2-CODF).
Escribe nubes.bin.gz: una línea JSON {"gen","t","lat0","lon0","step","rows","cols"} y luego rows*cols bytes
(de norte a sur, de oeste a este): 0 sin dato · 1 despejado · 2 nube alta y delgada (deja pasar el sol) · 3 nube densa
· 4 nube baja y delgada (tapa a medias). La altura viene de ABI-L2-ACHAF.
Uso: python nubes.py            una vez, sin subir
     python nubes.py --loop N   durante N segundos: cada imagen nueva se sube al release "live"
"""
import datetime as dt
import gzip
import json
import subprocess
import sys
import time

import netCDF4
import numpy as np

from fetch_glm import download, list_keys, start_of

OUT = "nubes.bin.gz"
LAT0, LAT1, LON0, LON1, STEP = -17.0, -56.5, -76.5, -66.0, 0.03
HIGH = 5000.0   # m: sobre esto, la nube delgada es un cirro
THIN = 3.6      # espesor óptico bajo el cual la nube es delgada (criterio ISCCP para cirros)
UTC = dt.timezone.utc


def latest(prod, near=None):
    """Imagen más nueva del producto; con near, la de esa misma hora de inicio."""
    now = dt.datetime.now(UTC)
    for h in (0, 1):
        t = now - dt.timedelta(hours=h)
        ks = list_keys(f"{prod}/{t:%Y}/{t.timetuple().tm_yday:03d}/{t:%H}/")
        if near is not None:
            ks = [k for k in ks if abs((start_of(k) - near).total_seconds()) < 120]
        if ks:
            return max(ks, key=start_of)
    return None


def pixels(ds):
    """Fila y columna del satélite para cada punto de la grilla (fórmula oficial GOES-R)."""
    p = ds["goes_imager_projection"]
    a, b, H = p.semi_major_axis, p.semi_minor_axis, p.perspective_point_height + p.semi_major_axis
    lats = np.arange(LAT0, LAT1, -STEP); lons = np.arange(LON0, LON1, STEP)
    la, lo = np.meshgrid(np.radians(lats), np.radians(lons - p.longitude_of_projection_origin), indexing="ij")
    e2 = 1 - (b / a) ** 2
    pc = np.arctan((b / a) ** 2 * np.tan(la))
    rc = b / np.sqrt(1 - e2 * np.cos(pc) ** 2)
    sx = H - rc * np.cos(pc) * np.cos(lo); sy = -rc * np.cos(pc) * np.sin(lo); sz = rc * np.sin(pc)
    yy = np.arctan(sz / sx); xx = np.arcsin(-sy / np.sqrt(sx ** 2 + sy ** 2 + sz ** 2))
    y, x = np.asarray(ds["y"][:], float), np.asarray(ds["x"][:], float)
    i = np.clip(np.rint((yy - y[0]) / (y[1] - y[0])).astype(int), 0, len(y) - 1)
    j = np.clip(np.rint((xx - x[0]) / (x[1] - x[0])).astype(int), 0, len(x) - 1)
    return i, j


def sample(raw, var, ij=None):
    with netCDF4.Dataset("m", memory=raw) as ds:
        i, j = ij or pixels(ds)
        y0, x0 = i.min(), j.min()
        z = np.ma.filled(ds[var][y0:i.max() + 1, x0:j.max() + 1].astype(float), np.nan)
        return z[i - y0, j - x0], ds[var].shape


def build():
    """Devuelve el inicio de la imagen procesada, o None si aún no está completa."""
    mk = latest("ABI-L2-ACMF")
    if not mk:
        return None
    t = start_of(mk)
    ck = latest("ABI-L2-CODF", t)
    if not ck and dt.datetime.now(UTC) - t < dt.timedelta(minutes=17):
        return None                                  # el espesor llega un poco después que la máscara
    raw = download(mk)[1]
    if raw is None:
        return None
    mask, _ = sample(raw, "BCM")
    g = np.where(np.isnan(mask), 0, np.where(mask > 0.5, 3, 1)).astype(np.uint8)
    if ck and (c := download(ck)[1]) is not None:
        cod, _ = sample(c, "COD")
        thin = (g == 3) & (cod < THIN)               # sin espesor conocido queda como densa
        g[thin] = 4
        hk = latest("ABI-L2-ACHAF", t)
        if hk and (hr := download(hk)[1]) is not None:
            ht, _ = sample(hr, "HT")
            g[thin & (ht >= HIGH)] = 2
    head = {"gen": int(time.time()), "t": int(t.timestamp()) + 300, "lat0": LAT0, "lon0": LON0, "step": STEP, "rows": g.shape[0], "cols": g.shape[1]}
    with gzip.open(OUT, "wb", compresslevel=9) as f:
        f.write((json.dumps(head, separators=(",", ":")) + "\n").encode()); f.write(g.tobytes())
    n = g.size
    print(f"Nubes {t:%H:%M} UTC: despejado {100 * (g == 1).sum() // n} %, delgada {100 * (g == 2).sum() // n} %, densa {100 * (g == 3).sum() // n} %, baja delgada {100 * (g == 4).sum() // n} %, sin dato {100 * (g == 0).sum() // n} %", flush=True)
    return t


def loop(seconds):
    end, last = time.time() + seconds, None
    while time.time() < end:
        try:
            mk = latest("ABI-L2-ACMF")
            if mk and start_of(mk) != last:
                t = build()
                if t:
                    r = subprocess.run(["gh", "release", "upload", "live", OUT, "--clobber"], capture_output=True, text=True, timeout=120)
                    if r.returncode == 0:
                        last = t
                    else:
                        print("No se subió nubes:", r.stderr.strip(), flush=True)
        except Exception as e:
            print("error nubes", e, flush=True)
        time.sleep(75)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--loop":
        loop(float(sys.argv[2]))
    else:
        sys.exit(0 if build() else 1)
