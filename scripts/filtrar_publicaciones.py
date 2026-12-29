# Filtra la cosecha completa de UPCommons (cosecha_pdi.jsonl) i es queda amb articles i ponències.
import json, collections
keep = {"Article", "Conference report", "Conference lecture"}
n = collections.Counter()
with open("cosecha_pdi.jsonl", encoding="utf-8") as f, open("pdi_publicaciones.jsonl", "w", encoding="utf-8") as out:
    for l in f:
        r = json.loads(l)
        t = set(r["types"])
        if t & keep and not any("thesis" in x.lower() for x in t):
            out.write(l); n[sorted(t & keep)[0]] += 1
print(n, sum(n.values()))
