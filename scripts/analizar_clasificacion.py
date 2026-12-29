#!/usr/bin/env python3
"""Calcula p (TFG/TFM compatibles con ParticipantPool) a partir de clasificacion.csv.

Uso:
  python3 analizar_clasificacion.py clasificacion.csv [--muestra muestra_1000.csv]
         [--col-clase clase] [--col-id id] [--col-anio anio] [--col-idioma idioma]
         [--salida resultados.md]

Clases: A1, A2 (compatibles), B (personas no compatibles), C (sin participantes), D (indecidible).
p      = (A1+A2)/N
p_min  = (A1+A2)/N        p_max = (A1+A2+D)/N
IC de Wilson al 95 % sobre p. Impacto con el modelo del documento:
  proyectos/año = TOTAL x p x ADOPCION ; participaciones/año = proyectos x PART
"""
import argparse
import math
import sys

import pandas as pd

TOTAL = 6627      # TFG/TFM al any (titulats, Fets i xifres UPC 2025-26)
ADOPCION = 0.40   # supuesto, NO validado con resúmenes
PART = 25         # participantes por proyecto, supuesto NO validado
Z = 1.96
CLASES = ["A1", "A2", "B", "C", "D"]


def wilson(k, n, z=Z):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    den = 1 + z**2 / n
    centro = (p + z**2 / (2 * n)) / den
    mitad = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / den
    return (centro - mitad, centro + mitad)


def impacto(p):
    proy = TOTAL * p * ADOPCION
    return proy, proy * PART


def fmt_pct(x):
    return f"{100 * x:.2f} %"


def fila_resumen(df, etiqueta):
    n = len(df)
    c = df["_clase"].value_counts()
    a = int(c.get("A1", 0)) + int(c.get("A2", 0))
    d = int(c.get("D", 0))
    lo, hi = wilson(a, n)
    p = a / n if n else float("nan")
    return {
        "grupo": etiqueta, "N": n,
        **{k: int(c.get(k, 0)) for k in CLASES},
        "p": fmt_pct(p), "IC95": f"[{fmt_pct(lo)}, {fmt_pct(hi)}]",
        "p_min": fmt_pct(p), "p_max": fmt_pct((a + d) / n if n else float('nan')),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clasificacion")
    ap.add_argument("--muestra")
    ap.add_argument("--col-clase", default=None)
    ap.add_argument("--col-id", default=None)
    ap.add_argument("--col-anio", default=None)
    ap.add_argument("--col-idioma", default=None)
    ap.add_argument("--salida", default="resultados.md")
    a = ap.parse_args()

    df = pd.read_csv(a.clasificacion)
    df.columns = [c.strip() for c in df.columns]

    def elegir(arg, candidatos, df_):
        if arg:
            return arg
        bajos = {c.lower(): c for c in df_.columns}
        for cand in candidatos:
            if cand in bajos:
                return bajos[cand]
        return None

    col_clase = elegir(a.col_clase, ["clase", "clasificacion", "categoria", "label", "class"], df)
    if col_clase is None:
        sys.exit(f"No encuentro la columna de clase. Columnas: {list(df.columns)}. Usa --col-clase.")
    df["_clase"] = df[col_clase].astype(str).str.strip().str.upper()

    invalidas = df[~df["_clase"].isin(CLASES)]
    if len(invalidas):
        print(f"AVISO: {len(invalidas)} filas con clase no válida o vacía (se excluyen del cálculo):")
        print(invalidas["_clase"].value_counts().to_string())
        df = df[df["_clase"].isin(CLASES)].copy()

    col_id = elegir(a.col_id, ["id", "identifier", "handle", "uri"], df)
    if col_id and df[col_id].duplicated().any():
        print(f"AVISO: {int(df[col_id].duplicated().sum())} ids duplicados en clasificacion.csv")

    if a.muestra:
        m = pd.read_csv(a.muestra)
        m.columns = [c.strip() for c in m.columns]
        col_id_m = elegir(a.col_id, ["id", "identifier", "handle", "uri"], m)
        if not (col_id and col_id_m):
            sys.exit("Para unir con la muestra necesito una columna id en ambos CSV (--col-id).")
        extra = [c for c in m.columns if c not in df.columns or c == col_id_m]
        df = df.merge(m[extra], left_on=col_id, right_on=col_id_m, how="left", suffixes=("", "_m"))

    col_anio = elegir(a.col_anio, ["anio", "año", "year", "fecha_defensa_anio"], df)
    col_idioma = elegir(a.col_idioma, ["idioma", "language", "lang", "dc_language"], df)

    out = []
    out.append("# Resultados de la clasificación\n")
    tot = fila_resumen(df, "TOTAL")
    out.append(f"N clasificados: {tot['N']}\n")
    tabla = [tot]

    if col_anio:
        for v, g in df.groupby(col_anio):
            tabla.append(fila_resumen(g, f"año {v}"))
    else:
        out.append("(Sin columna de año: no hay desglose por año.)\n")
    if col_idioma:
        for v, g in df.groupby(col_idioma):
            tabla.append(fila_resumen(g, f"idioma {v}"))
    else:
        out.append("(Sin columna de idioma: no hay desglose por idioma.)\n")

    out.append("## Recuentos y p (IC de Wilson 95 %)\n")
    out.append(pd.DataFrame(tabla).to_markdown(index=False))
    out.append("\n(Los grupos con N pequeño tienen IC muy anchos: léelos con cautela.)\n")

    n = tot["N"]
    k = tot["A1"] + tot["A2"]
    d = tot["D"]
    lo, hi = wilson(k, n)
    pts = {"p_min (sin D)": k / n, "p observado": k / n, "p_max (D como A)": (k + d) / n,
           "IC95 inferior": lo, "IC95 superior": hi}
    out.append("## Impacto recalculado (adopción 40 % y 25 part./proyecto: supuestos no validados)\n")
    filas = []
    for nombre, p in pts.items():
        proy, part = impacto(p)
        filas.append({"escenario": nombre, "p": fmt_pct(p),
                      "proyectos/año": round(proy), "participaciones/año": round(part)})
    out.append(pd.DataFrame(filas).to_markdown(index=False))
    out.append("\nReferencia del documento original: p=5 % -> 124 proyectos, ~3.110 participaciones.\n")
    out.append("Cada +1 punto de p = ~25 proyectos y ~620 participaciones al año.\n")

    texto = "\n".join(out)
    print(texto)
    with open(a.salida, "w", encoding="utf-8") as f:
        f.write(texto)
    print(f"\nGuardado en {a.salida}")


if __name__ == "__main__":
    main()
