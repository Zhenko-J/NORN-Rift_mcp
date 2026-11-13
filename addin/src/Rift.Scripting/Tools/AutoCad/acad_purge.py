# rift-tool: write deletes
# Removes unused named objects that AutoCAD itself says can be purged (Database.Purge): layers, block definitions,
# linetypes, text styles, dimension styles; all of the kinds given, or only those whose name matches. A dry run lists
# what would go. One pass: a block that only an unused block uses goes on the next call. Heimdall asks before keeping.
# inputs: kinds, names
from Autodesk.AutoCAD.DatabaseServices import ObjectIdCollection
TABLES = {
    "layers": db.LayerTableId,
    "blocks": db.BlockTableId,
    "linetypes": db.LinetypeTableId,
    "text_styles": db.TextStyleTableId,
    "dim_styles": db.DimStyleTableId,
}
kinds = arg("kinds") or list(TABLES)
if isinstance(kinds, str):
    kinds = [kinds]
kinds = list(kinds)
for k in kinds:
    if k not in TABLES:
        raise ValueError("kinds are among %s" % ", ".join(sorted(TABLES)))
patterns = arg("names") or []
if isinstance(patterns, str):
    patterns = [patterns]
patterns = list(patterns)
KEEP = ("0", "DEFPOINTS", "CONTINUOUS", "BYLAYER", "BYBLOCK", "STANDARD")
candidates = ObjectIdCollection()
kind_of = {}
for k in kinds:
    for oid in get(TABLES[k]):
        rec = get(oid)
        name = rec.Name
        if name.upper() in KEEP or rec.IsDependent:
            continue
        if k == "blocks" and (rec.IsLayout or rec.IsFromExternalReference or name.startswith("*")):
            continue
        if patterns and not any(like(name, p) for p in patterns):
            continue
        candidates.Add(oid)
        kind_of[hexh(rec)] = (k, name)
db.Purge(candidates)
current = db.Clayer
gone = []
for oid in candidates:
    if oid == current:
        continue
    rec = get(oid, WRITE)
    k, name = kind_of[hexh(rec)]
    rec.Erase()
    gone.append({"kind": k, "name": name, "handle": hexh(rec)})
by_kind = {}
for g in gone:
    by_kind[g["kind"]] = by_kind.get(g["kind"], 0) + 1
result = {"purged": gone[:1000], "count": len(gone), "by_kind": by_kind, "truncated": len(gone) > 1000,
          "dry_run": bool(rift_dry_run)}
