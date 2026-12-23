"""
Historial de rayos (7 días) para el mapa de Cielo.
Un archivo por día UTC (rayos-AAAA-MM-DD.json.gz) en el release "historial":
  {"day": "2026-12-23", "cell": 0.04, "gen": epoch, "done": [tramos con datos], "none": [tramos sin datos del satélite],
   "b": {"57": [[ilat, ilon, cantidad], ...]}}
Tramo = 10 minutos (0..143). lat = ilat * cell, lon = ilon * cell.
Rellena solo lo que falta, de lo más nuevo a lo más viejo, y se detiene al agotar su tiempo:
nunca frena los rayos en vivo, y si el servicio se corta un rato el hueco se completa después.
Uso: python history.py <segundos> [--no-upload]
"""
import concurrent.futures as cf
import datetime as dt
import gzip
import json
import os
import subprocess
import sys
import time

from fetch_glm import CELL, download, flashes, list_keys, start_of

DAYS = 9            # 7 días locales completos + bordes por la zona horaria
DIR = "hist"
UTC = dt.timezone.utc


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True)


def path(day):
    return f"{DIR}/rayos-{day}.json.gz"


def load(day):
    try:
        with gzip.open(path(day), "rt") as f:
            return json.load(f)
    except Exception:
        return {"day": str(day), "cell": CELL, "gen": 0, "done": [], "none": [], "b": {}}


def save(d):
    d["done"].sort(); d["none"].sort(); d["gen"] = int(time.time())
    with gzip.open(path(d["day"]), "wt", compresslevel=9) as f:
        json.dump(d, f, separators=(",", ":"))


def fill_hour(day, hour, d, now):
    """Completa los tramos que faltan de una hora. Devuelve True si cambió algo."""
    base = dt.datetime(day.year, day.month, day.day, hour, tzinfo=UTC)
    known = set(d["done"]) | set(d["none"])
    todo = [i for i in range(6) if hour * 6 + i not in known and now >= base + dt.timedelta(minutes=10 * i + 16)]
    if not todo:
        return False
    keys = {i: [] for i in todo}
    for k in list_keys(f"GLM-L2-LCFA/{base:%Y}/{base.timetuple().tm_yday:03d}/{base:%H}/"):
        i = start_of(k).minute // 10
        if i in keys:
            keys[i].append(k)
    changed = False
    with cf.ThreadPoolExecutor(16) as ex:
        for i in todo:
            old = now - base > dt.timedelta(hours=3)
            if len(keys[i]) < 27 and not old:      # aún están llegando archivos (30 por tramo)
                continue
            n = hour * 6 + i
            if not keys[i]:
                d["none"].append(n); changed = True
                continue
            cells, bad = {}, 0
            for key, raw in ex.map(download, keys[i]):
                try:
                    if raw is None:
                        raise ValueError("sin datos")
                    for la, lo, _ in flashes(key, raw):
                        c = (round(la / CELL), round(lo / CELL))
                        cells[c] = cells.get(c, 0) + 1
                except Exception as e:
                    bad += 1
                    print("error", key, e, file=sys.stderr)
            if bad > 3:                             # demasiados fallos: se reintenta en la próxima vuelta
                continue
            if cells:
                d["b"][str(n)] = [[a, b, c] for (a, b), c in cells.items()]
            d["done"].append(n); changed = True
    return changed


def main(budget, upload):
    t0 = time.time()
    now = dt.datetime.now(UTC)
    days = [(now - dt.timedelta(days=i)).date() for i in range(DAYS)]
    if not os.path.isdir(DIR):
        os.makedirs(DIR)
        if upload:
            r = sh("gh", "release", "view", "historial", "--json", "assets")
            if r.returncode == 0:
                names = [a["name"] for a in json.loads(r.stdout)["assets"]]
                if names and sh("gh", "release", "download", "historial", "-D", DIR, "--clobber", "-p", "rayos-*").returncode != 0:
                    os.rmdir(DIR) if not os.listdir(DIR) else None
                    sys.exit("No se pudo bajar el historial: se reintenta en la próxima vuelta (no se pisa lo publicado)")
            elif "not found" in r.stderr.lower():
                sh("gh", "release", "create", "historial", "--title", "Historial de rayos",
                   "--notes", "Rayos de los últimos 7 días sobre Chile, por tramos de 10 minutos. Datos: NOAA GOES-19 GLM (dominio público).", "--latest=false")
            else:
                os.rmdir(DIR)
                sys.exit("GitHub no responde")

    def publish(day):
        if upload:
            r = sh("gh", "release", "upload", "historial", path(day), "--clobber")
            if r.returncode:
                print("No se subió", day, r.stderr.strip(), file=sys.stderr)

    out_of_time = False
    for day in days:
        d, dirty, last = load(day), False, time.time()
        for hour in reversed(range(24)):
            if time.time() - t0 > budget:
                out_of_time = True
                break
            try:
                dirty |= fill_hour(day, hour, d, now)
            except Exception as e:
                print("error", day, hour, e, file=sys.stderr)
        if dirty:
            save(d); publish(day)
            print(f"{day}: {len(d['done'])} tramos, {sum(c[2] for v in d['b'].values() for c in v)} rayos, {os.path.getsize(path(day)) // 1024} KB")
        if out_of_time:
            break
    keep = {f"rayos-{x}.json.gz" for x in days}
    for f in os.listdir(DIR):
        if f not in keep:
            os.remove(f"{DIR}/{f}")
            if upload:
                sh("gh", "release", "delete-asset", "historial", f, "-y")
    print(f"Historial: {time.time() - t0:.0f} s" + (" (queda por completar)" if out_of_time else " (completo)"))


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 60, "--no-upload" not in sys.argv)
