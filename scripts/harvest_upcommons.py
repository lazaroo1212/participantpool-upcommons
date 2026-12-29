#!/usr/bin/env python3
"""
Cosecha de metadatos de UPCommons (OAI-PMH) y muestreo aleatorio de TFG/TFM con resumen.
Sirve para estimar que % de los trabajos finales recluta participantes humanos
(sustituye a la hipotesis del 5 % del documento de impacto de ParticipantPool).

Solo usa la libreria estandar de Python 3.8+. No guarda nombres de autores ni de tutores.

Pasos:
  1) Ver los "sets" (colecciones) que ofrece el repositorio (opcional):
       python3 harvest_upcommons.py sets
  2) Cosechar en trozos. OJO: --from/--until filtran por la fecha de MODIFICACION del registro en el
     repositorio, no por la fecha de la defensa; por eso el ultimo trozo no lleva --until y la
     seleccion por fecha de defensa se hace en el paso 3.
       python3 harvest_upcommons.py harvest --from 2022-09-01 --until 2023-08-31 --out cosecha.jsonl
       python3 harvest_upcommons.py harvest --from 2023-09-01 --until 2024-08-31 --out cosecha.jsonl
       python3 harvest_upcommons.py harvest --from 2024-09-01 --until 2025-08-31 --out cosecha.jsonl
       python3 harvest_upcommons.py harvest --from 2025-09-01 --out cosecha.jsonl
     Al final de cada trozo imprime los valores de dc:type que ha visto; si los TFG/TFM salen con
     otro nombre, relanza con --type-regex.
  3) Muestra aleatoria (reproducible con --seed) de los trabajos defendidos en el rango elegido:
       python3 harvest_upcommons.py sample --inp cosecha.jsonl --date-from 2022-09-01 --date-to 2025-09-30 \\
           --n 1000 --seed 42 --out muestra_1000.csv
"""
import argparse
import csv
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter

DEFAULT_BASE = "https://upcommons.upc.edu/server/oai/request"
OAI = "{http://www.openarchives.org/OAI/2.0/}"
DC = "{http://purl.org/dc/elements/1.1/}"
# Por defecto: cualquier tipo que contenga bachelor/master o su equivalente en catalan/castellano.
DEFAULT_TYPE_REGEX = r"(?i)bachelor|master|treball final|trabajo (final|fin)|projecte final|proyecto final"


def user_agent(contact):
    ua = "ParticipantPool-UPC-impact-estimate/1.0"
    return f"{ua} ({contact})" if contact else ua


def fetch(base, params, ua, retries=6):
    """GET con reintentos. Devuelve el XML parseado."""
    url = base + "?" + urllib.parse.urlencode(params)
    last = None
    for attempt in range(retries):
        wait = 5 * (attempt + 1)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=90) as r:
                return ET.fromstring(r.read())
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code in (429, 503):
                try:
                    wait = max(wait, int(e.headers.get("Retry-After", "0")))
                except ValueError:
                    pass
            elif e.code < 500:
                raise SystemExit(f"Error {last} en {url}")
        except (urllib.error.URLError, TimeoutError, ET.ParseError, ConnectionError) as e:
            last = repr(e)
        print(f"  reintento {attempt + 1}/{retries} en {wait}s ({last})", file=sys.stderr)
        time.sleep(wait)
    raise SystemExit(f"No se pudo leer {url}: {last}")


def oai_error(root):
    err = root.find(OAI + "error")
    return (err.get("code"), (err.text or "").strip()) if err is not None else (None, None)


def first_year(values):
    for v in values:
        m = re.search(r"(19|20)\d{2}", v)
        if m:
            return m.group(0)
    return ""


def parse_record(rec):
    """Devuelve dict con los campos utiles, o None si el registro esta borrado/sin metadatos."""
    header = rec.find(OAI + "header")
    if header is None or header.get("status") == "deleted":
        return None
    md = rec.find(OAI + "metadata")
    if md is None or len(md) == 0:
        return None
    dc = md[0]

    def vals(tag):
        out = []
        for e in dc.findall(DC + tag):
            t = " ".join((e.text or "").split())
            if t:
                out.append(t)
        return out

    descs = vals("description")
    ids = vals("identifier")
    # Fecha de la defensa/edicion: la mas antigua de las dc:date (las demas suelen ser fechas de deposito)
    dates = [d for d in vals("date") if re.match(r"(19|20)\d{2}", d)]
    issued = min(dates) if dates else ""
    return {
        "oai_id": header.findtext(OAI + "identifier") or "",
        "datestamp": header.findtext(OAI + "datestamp") or "",
        "title": (vals("title") or [""])[0],
        "types": vals("type"),
        "language": vals("language"),
        "subjects": vals("subject"),
        "abstract": max(descs, key=len) if descs else "",
        "url": next((i for i in ids if i.startswith("http")), ""),
        "date_issued": issued,
        "year": issued[:4],
    }


def cmd_sets(a):
    ua = user_agent(a.contact)
    params = {"verb": "ListSets"}
    while True:
        root = fetch(a.base, params, ua)
        code, msg = oai_error(root)
        if code:
            raise SystemExit(f"OAI error {code}: {msg}")
        for s in root.iter(OAI + "set"):
            print(f"{s.findtext(OAI + 'setSpec')}\t{s.findtext(OAI + 'setName')}")
        tok = root.find(f".//{OAI}resumptionToken")
        if tok is None or not (tok.text or "").strip():
            break
        params = {"verb": "ListSets", "resumptionToken": tok.text.strip()}
        time.sleep(a.delay)


def cmd_harvest(a):
    ua = user_agent(a.contact)
    type_re = re.compile(a.type_regex)
    sets = [x.strip() for x in a.set.split(",") if x.strip()] if a.set else [None]
    types_seen = Counter()
    tot = {"seen": 0, "kept": 0, "deleted": 0}

    with open(a.out, "a", encoding="utf-8") as out:
        for set_spec in sets:
            tag = set_spec or "all"
            state_path = f"{a.out}.{tag}.state.json"
            params = {"verb": "ListRecords", "metadataPrefix": "oai_dc"}
            if set_spec:
                params["set"] = set_spec
            if a.from_date:
                params["from"] = a.from_date
            if a.until:
                params["until"] = a.until
            pages = 0
            if a.resume and os.path.exists(state_path):
                st = json.load(open(state_path, encoding="utf-8"))
                if st.get("done"):
                    print(f"[{tag}] ya completado, se salta.")
                    tot["seen"] += st["n_seen"]; tot["kept"] += st["n_kept"]; tot["deleted"] += st.get("n_del", 0)
                    types_seen.update(st["types"])
                    continue
                if st.get("token"):
                    params = {"verb": "ListRecords", "resumptionToken": st["token"]}
                    pages = st["pages"]
                    print(f"[{tag}] reanudando en la pagina {pages}.")
                tot["seen"] += st["n_seen"]; tot["kept"] += st["n_kept"]; tot["deleted"] += st.get("n_del", 0)
                types_seen.update(st["types"])
            loc = {"n_seen": 0, "n_kept": 0, "n_del": 0, "types": Counter()}
            if a.resume and os.path.exists(state_path):
                loc = {"n_seen": st["n_seen"], "n_kept": st["n_kept"], "n_del": st.get("n_del", 0),
                       "types": Counter(st["types"])}
            print(f"[{tag}] empezando...", flush=True)
            while True:
                root = fetch(a.base, params, ua)
                code, msg = oai_error(root)
                if code == "noRecordsMatch":
                    print(f"[{tag}] sin registros.")
                    break
                if code:
                    raise SystemExit(f"OAI error {code}: {msg}")
                for rec in root.iter(OAI + "record"):
                    r = parse_record(rec)
                    if r is None:
                        loc["n_del"] += 1; tot["deleted"] += 1
                        continue
                    loc["n_seen"] += 1; tot["seen"] += 1
                    ts = r["types"] or ["(sin tipo)"]
                    loc["types"].update(ts); types_seen.update(ts)
                    if any(type_re.search(t) for t in r["types"]):
                        out.write(json.dumps(r, ensure_ascii=False) + "\n")
                        loc["n_kept"] += 1; tot["kept"] += 1
                pages += 1
                tok = root.find(f".//{OAI}resumptionToken")
                token = (tok.text or "").strip() if tok is not None else ""
                json.dump({"token": token, "done": not token, "n_seen": loc["n_seen"],
                           "n_kept": loc["n_kept"], "n_del": loc["n_del"], "pages": pages,
                           "types": loc["types"]}, open(state_path, "w", encoding="utf-8"))
                if pages % 10 == 0 or pages == 1:
                    print(f"  [{tag}] pagina {pages}: {loc['n_seen']} vistos, {loc['n_kept']} guardados, "
                          f"{loc['n_del']} borrados", flush=True)
                if not token:
                    break
                params = {"verb": "ListRecords", "resumptionToken": token}
                time.sleep(a.delay)
            print(f"[{tag}] terminado: {loc['n_seen']} vistos, {loc['n_kept']} guardados.", flush=True)

    print(f"\nHecho. Registros vistos: {tot['seen']} (ignorados por estar borrados: {tot['deleted']}). "
          f"Guardados (tipo coincide): {tot['kept']}. Fichero: {a.out}")
    print("Valores de dc:type vistos (los 25 mas frecuentes):")
    for t, c in types_seen.most_common(25):
        print(f"  {c:7d}  {t}")
    if tot["seen"] > 0 and tot["kept"] == 0:
        print("\nNo se ha guardado nada: revisa la lista de tipos y ajusta --type-regex.")
    if tot["seen"] == 0:
        print("\nAviso: 0 registros vivos. Si hay borrados, el filtro --from/--until no sirve en este repositorio "
              "(las fechas de modificacion no son fiables): usa --set sin fechas.")


def in_range(issued, lo, hi):
    """issued: '2024', '2024-06' o '2024-06-27...'; lo/hi: 'AAAA-MM-DD'.
    True/False, o None si es ambiguo (no hay fecha, o solo el ano y es un ano frontera)."""
    if not issued:
        return None
    parts = issued[:10].split("-")
    y = int(parts[0])
    if len(parts) == 1:
        if int(lo[:4]) < y < int(hi[:4]):
            return True
        if y < int(lo[:4]) or y > int(hi[:4]):
            return False
        return None
    full = issued[:10] + "-01" if len(parts) == 2 else issued[:10]
    return lo <= full <= hi


def cmd_sample(a):
    rows, seen = [], set()
    with open(a.inp, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["oai_id"] in seen:
                continue
            seen.add(r["oai_id"])
            rows.append(r)
    total = len(rows)
    out_range = ambiguous = 0
    if a.date_from or a.date_to:
        lo, hi = a.date_from or "0000-01-01", a.date_to or "9999-12-31"
        kept = []
        for r in rows:
            ok = in_range(r.get("date_issued", ""), lo, hi)
            if ok is True:
                kept.append(r)
            elif ok is False:
                out_range += 1
            else:
                ambiguous += 1
        rows = kept
    in_window = len(rows)
    rows = [r for r in rows if len(r["abstract"]) >= a.min_abstract]
    with_abs = len(rows)
    if with_abs < a.n:
        print(f"Aviso: solo hay {with_abs} trabajos con resumen de >= {a.min_abstract} caracteres; "
              f"se usan todos.", file=sys.stderr)
    random.Random(a.seed).shuffle(rows)
    sample = rows[: a.n]

    with open(a.out, "w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig: Excel lo abre bien
        w = csv.writer(f)
        w.writerow(["id", "year", "language", "type", "title", "subjects", "abstract", "url",
                    "categoria", "comentario"])
        for i, r in enumerate(sample, 1):
            w.writerow([i, r["year"], "|".join(r["language"]), "|".join(r["types"]), r["title"],
                        "|".join(r["subjects"]), r["abstract"], r["url"], "", ""])

    print(f"Trabajos unicos cosechados: {total}")
    if a.date_from or a.date_to:
        print(f"  fuera del rango de fechas: {out_range}; fecha ambigua (sin fecha, o solo el ano en un ano frontera): "
              f"{ambiguous}; dentro del rango: {in_window}")
    print(f"Con resumen >= {a.min_abstract} caracteres: {with_abs} "
          f"({100 * with_abs / max(in_window, 1):.1f} % de los que estan en el rango)")
    print(f"Muestra aleatoria (seed={a.seed}): {len(sample)} -> {a.out}")
    print("Por curso/ano:", dict(sorted(Counter(r["year"] for r in sample).items())))
    print("Por idioma:", dict(Counter((r["language"] or ["?"])[0] for r in sample).most_common(6)))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", default=DEFAULT_BASE, help="URL del endpoint OAI-PMH")
    p.add_argument("--delay", type=float, default=1.0, help="segundos entre peticiones (por cortesia)")
    p.add_argument("--contact", default="", help="correo de contacto que se anade al User-Agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sets", help="lista las colecciones (sets) del repositorio").set_defaults(fn=cmd_sets)

    h = sub.add_parser("harvest", help="cosecha metadatos de un rango de fechas")
    h.add_argument("--from", dest="from_date", help="AAAA-MM-DD")
    h.add_argument("--until", help="AAAA-MM-DD")
    h.add_argument("--set", help="setSpec(s) separados por comas (opcional)")
    h.add_argument("--type-regex", default=DEFAULT_TYPE_REGEX, help="regex sobre dc:type para quedarse con TFG/TFM")
    h.add_argument("--out", required=True)
    h.add_argument("--resume", action="store_true", help="continua desde el ultimo token guardado")
    h.set_defaults(fn=cmd_harvest)

    s = sub.add_parser("sample", help="muestra aleatoria reproducible en CSV")
    s.add_argument("--inp", required=True)
    s.add_argument("--n", type=int, default=1000)
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--min-abstract", type=int, default=200, help="longitud minima del resumen (caracteres)")
    s.add_argument("--date-from", help="solo trabajos con fecha de defensa >= AAAA-MM-DD")
    s.add_argument("--date-to", help="solo trabajos con fecha de defensa <= AAAA-MM-DD")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_sample)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
