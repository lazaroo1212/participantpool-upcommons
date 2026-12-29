#!/usr/bin/env python3
"""Acuerdo entre una persona y el modelo en la hoja ciega.
Uso: python3 kappa_vs_modelo.py validacion_100_ciega.csv validacion_clave_modelo.csv
Calcula: acuerdo, kappa de Cohen (A1/A2/B/C), kappa binario (A1+A2 frente al resto),
matriz de confusion y, para 'compatible', precision y sensibilidad del modelo frente a la persona."""
import sys
from collections import Counter
import pandas as pd
CL=["A1","A2","B","C","D"]
def kappa(x,y):
    n=len(x); po=sum(a==b for a,b in zip(x,y))/n
    cx,cy=Counter(x),Counter(y); pe=sum(cx[k]/n*cy[k]/n for k in set(cx)|set(cy))
    return float('nan') if pe==1 else (po-pe)/(1-pe)
h=pd.read_csv(sys.argv[1]);k=pd.read_csv(sys.argv[2])
d=h[['id','categoria']].merge(k,on='id')
d['categoria']=d['categoria'].astype(str).str.strip().str.upper()
ok=d[d.categoria.isin(CL)]
if len(ok)<len(d): print(f"AVISO: {len(d)-len(ok)} filas sin categoria valida (excluidas)")
p=list(ok.categoria);m=list(ok.categoria_modelo)
print(f"Filas: {len(ok)}  Acuerdo: {sum(a==b for a,b in zip(p,m))/len(ok):.3f}  Kappa 5 clases: {kappa(p,m):.3f}")
bp=[x in('A1','A2') for x in p];bm=[x in('A1','A2') for x in m]
print(f"Kappa binario (compatible si/no): {kappa(bp,bm):.3f}")
tp=sum(a and b for a,b in zip(bp,bm));fp=sum((not a) and b for a,b in zip(bp,bm));fn=sum(a and not b for a,b in zip(bp,bm))
print(f"Modelo dice compatible: {tp+fp}; persona: {tp+fn}; coinciden: {tp}  (precision {tp/max(tp+fp,1):.2f}, sensibilidad {tp/max(tp+fn,1):.2f})")
print("\nFilas = persona, columnas = modelo");print(pd.crosstab(ok.categoria,ok.categoria_modelo).to_string())
