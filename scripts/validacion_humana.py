#!/usr/bin/env python3
"""Validación humana a ciegas: preparar hojas para 2 evaluadores y calcular kappa.

1) Preparar (elige 100 filas al azar con seed y genera una hoja en blanco por evaluador):
   python3 validacion_humana.py preparar muestra_1000.csv clasificacion.csv \
       --col-id id --col-resumen resumen --n 100 --seed 7
   -> validacion_evaluador1.csv, validacion_evaluador2.csv (sin la clase del modelo, orden distinto)
      validacion_clave_modelo.csv (id + clase del modelo; NO se la des a los evaluadores)

2) Calcular acuerdo (cuando ambos hayan rellenado la columna 'clase'):
   python3 validacion_humana.py kappa validacion_evaluador1.csv validacion_evaluador2.csv \
       [--clave validacion_clave_modelo.csv]
   -> kappa de Cohen entre evaluadores (objetivo >= 0,6), y vs modelo si das la clave.
"""
import argparse
import sys
from collections import Counter

import pandas as pd

CLASES = ["A1", "A2", "B", "C", "D"]


def kappa(x, y):
    n = len(x)
    if n == 0:
        return float("nan")
    po = sum(a == b for a, b in zip(x, y)) / n
    cx, cy = Counter(x), Counter(y)
    pe = sum((cx[c] / n) * (cy[c] / n) for c in set(cx) | set(cy))
    return float("nan") if pe == 1 else (po - pe) / (1 - pe)


def preparar(a):
    m = pd.read_csv(a.muestra)
    c = pd.read_csv(a.clasificacion)
    for df_, nom in ((m, "muestra"), (c, "clasificacion")):
        if a.col_id not in df_.columns:
            sys.exit(f"Falta la columna {a.col_id} en {nom}. Columnas: {list(df_.columns)}")
    if a.col_resumen not in m.columns:
        sys.exit(f"Falta la columna {a.col_resumen} en la muestra. Columnas: {list(m.columns)}")
    col_clase = a.col_clase
    if col_clase not in c.columns:
        sys.exit(f"Falta la columna {col_clase} en clasificacion. Columnas: {list(c.columns)}")

    base = m[[a.col_id, a.col_resumen]].merge(c[[a.col_id, col_clase]], on=a.col_id, how="inner")
    if len(base) < a.n:
        sys.exit(f"Solo hay {len(base)} filas clasificadas; no se pueden sacar {a.n}.")
    sel = base.sample(n=a.n, random_state=a.seed)
    sel[[a.col_id, col_clase]].rename(columns={col_clase: "clase_modelo"}) \
        .to_csv("validacion_clave_modelo.csv", index=False)

    for i, seed in ((1, a.seed + 1), (2, a.seed + 2)):
        hoja = sel[[a.col_id, a.col_resumen]].sample(frac=1, random_state=seed).copy()
        hoja["clase"] = ""
        hoja["duda_comentario"] = ""
        hoja.to_csv(f"validacion_evaluador{i}.csv", index=False)
    print(f"Generadas {a.n} filas: validacion_evaluador1.csv, validacion_evaluador2.csv, "
          f"validacion_clave_modelo.csv (reservada). Cada evaluador, orden distinto y a ciegas.")


def calcular(a):
    e1 = pd.read_csv(a.eval1)
    e2 = pd.read_csv(a.eval2)
    idc = e1.columns[0]
    j = e1[[idc, "clase"]].merge(e2[[idc, "clase"]], on=idc, suffixes=("_1", "_2"))
    for k in ("clase_1", "clase_2"):
        j[k] = j[k].astype(str).str.strip().str.upper()
    ok = j[j["clase_1"].isin(CLASES) & j["clase_2"].isin(CLASES)]
    if len(ok) < len(j):
        print(f"AVISO: {len(j) - len(ok)} filas sin clase válida en alguno de los evaluadores (excluidas).")
    print(f"Filas comparadas: {len(ok)}")
    print(f"Acuerdo observado: {(ok['clase_1'] == ok['clase_2']).mean():.3f}")
    print(f"Kappa de Cohen (5 clases): {kappa(list(ok['clase_1']), list(ok['clase_2'])):.3f}")

    # Kappa binario: compatible (A1/A2) vs no, que es lo que alimenta p
    b1 = ok["clase_1"].isin(["A1", "A2"]).map({True: "SI", False: "NO"})
    b2 = ok["clase_2"].isin(["A1", "A2"]).map({True: "SI", False: "NO"})
    print(f"Kappa binario (A1/A2 vs resto): {kappa(list(b1), list(b2)):.3f}")
    print("\nMatriz de confusión evaluador1 (filas) vs evaluador2 (columnas):")
    print(pd.crosstab(ok["clase_1"], ok["clase_2"]).to_string())

    if a.clave:
        k = pd.read_csv(a.clave)
        for n_, e in (("evaluador1", e1), ("evaluador2", e2)):
            jj = e[[idc, "clase"]].merge(k, left_on=idc, right_on=k.columns[0])
            jj["clase"] = jj["clase"].astype(str).str.strip().str.upper()
            jj = jj[jj["clase"].isin(CLASES)]
            print(f"\nKappa {n_} vs modelo: "
                  f"{kappa(list(jj['clase']), list(jj['clase_modelo'].str.upper())):.3f} (n={len(jj)})")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preparar")
    p.add_argument("muestra")
    p.add_argument("clasificacion")
    p.add_argument("--col-id", default="id")
    p.add_argument("--col-resumen", default="resumen")
    p.add_argument("--col-clase", default="clase")
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--seed", type=int, default=7)
    k = sub.add_parser("kappa")
    k.add_argument("eval1")
    k.add_argument("eval2")
    k.add_argument("--clave")
    a = ap.parse_args()
    preparar(a) if a.cmd == "preparar" else calcular(a)


if __name__ == "__main__":
    main()
