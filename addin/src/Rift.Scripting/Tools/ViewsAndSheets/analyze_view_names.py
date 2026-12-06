# rift-tool: read
# Naming patterns of views, sheets, levels and grids: the dominant pattern per family (tokens split on spaces, dashes and
# underscores; case; prefix), the outliers, and with suggest a proposed name per outlier. Renames nothing: corrections go
# through set_element_parameters / renumber_sheets (rvt-mcp's analyze_view_naming_patterns + suggest_view_name_corrections).
# inputs: scope=[views, sheets], pattern (regular expression given by the user, takes precedence), suggest=false, limit, offset
SCOPES = ("views", "sheets", "levels", "grids")
scope = arg("scope", ["views", "sheets"]) or ["views", "sheets"]
if isinstance(scope, str):
    scope = [scope]
for s in scope:
    if s not in SCOPES:
        raise ValueError("scope '%s' unknown (%s)" % (s, ", ".join(SCOPES)))
user_pattern = arg("pattern")
rx = None
if user_pattern:
    try:
        rx = re.compile(str(user_pattern))
    except Exception as e:
        raise ValueError("pattern is not a valid regular expression: %s" % e)
suggest = bool(arg("suggest", False))

SKIP_TYPES = ("ProjectBrowser", "SystemBrowser", "Internal", "Undefined", "DrawingSheet")
SPLIT = re.compile(r"([ _\-]+)")


def entries():
    """(group, scope, id, name) for every name analysed."""
    out = []
    if "views" in scope:
        for v in views(False):
            vt = str(v.ViewType)
            if vt in SKIP_TYPES or isinstance(v, ViewSheet):
                continue
            if isinstance(v, ViewSchedule):
                try:
                    if v.IsTitleblockRevisionSchedule or v.IsInternalKeynoteSchedule:
                        continue
                except Exception:
                    pass
            out.append(("view:" + vt, "views", iid(v.Id), v.Name))
    if "sheets" in scope:
        for s in collect(ViewSheet):
            if s.IsTemplate:
                continue
            out.append(("sheet_number", "sheets", iid(s.Id), s.SheetNumber))
            out.append(("sheet_name", "sheets", iid(s.Id), s.Name))
    if "levels" in scope:
        for l in collect(Level):
            out.append(("level", "levels", iid(l.Id), l.Name))
    if "grids" in scope:
        for g in collect(Grid):
            out.append(("grid", "grids", iid(g.Id), g.Name))
    return out


def case_of(tok):
    if tok.isdigit():
        return "N"
    letters = [c for c in tok if c.isalpha()]
    if not letters:
        return "S"
    if all(c.isupper() for c in letters):
        return "A"
    if all(c.islower() for c in letters):
        return "a"
    if letters[0].isupper() and all(c.islower() for c in letters[1:]):
        return "Aa"
    return "x"


def shape(tok):
    """Token shape: case class, with digits written 9 inside alphanumeric tokens (A9 for 'B2')."""
    c = case_of(tok)
    if c in ("N", "S"):
        return c
    if any(ch.isdigit() for ch in tok):
        return c + "9"
    return c


def analyse(name):
    parts = SPLIT.split(name or "")
    tokens = [p for i, p in enumerate(parts) if i % 2 == 0 and p != ""]
    seps = [p for i, p in enumerate(parts) if i % 2 == 1]
    sig = ""
    for i, p in enumerate(parts):
        if p == "":
            continue
        sig += shape(p) if i % 2 == 0 else norm_sep(p)
    return {"tokens": tokens, "seps": seps, "signature": sig, "prefix": tokens[0] if tokens else ""}


def norm_sep(s):
    s = s.strip(" ") if s.strip(" ") else " "
    return {" ": " ", "-": "-", "_": "_"}.get(s, s) if len(s) == 1 else s


def most(values):
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    if not counts:
        return None, 0
    best = sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))[0]
    return best[0], best[1]


def recase(tok, style):
    if tok.isdigit() or style is None:
        return tok
    if style == "A":
        return tok.upper()
    if style == "a":
        return tok.lower()
    if style == "Aa":
        return tok[:1].upper() + tok[1:].lower()
    return tok


rows_all = entries()
groups = {}
for g, sc, i, n in rows_all:
    groups.setdefault(g, []).append((sc, i, n, analyse(n)))

outliers = []
summary_rows = []
done = 0
for g in sorted(groups):
    items = groups[g]
    done += 1
    report_progress(int(100 * done / max(1, len(groups))), "analysing %s" % g)
    sig, sig_n = most([a["signature"] for _, _, _, a in items])
    sep, _ = most([norm_sep(s) for _, _, _, a in items for s in a["seps"]])
    style, _ = most([case_of(t) for _, _, _, a in items for t in a["tokens"] if case_of(t) in ("A", "a", "Aa")])
    prefix, prefix_n = most([a["prefix"] for _, _, _, a in items])
    common_prefix = prefix if prefix and prefix_n >= max(3, int(0.6 * len(items))) else None
    names = set(n for _, _, n, _ in items)
    count_out = 0
    for sc, i, n, a in items:
        if rx is not None:
            ok = rx.fullmatch(n or "") is not None
            reason = None if ok else "does not match the pattern given"
        else:
            ok = a["signature"] == sig or len(items) < 3
            reason = None if ok else "pattern %s, dominant %s" % (a["signature"], sig)
        dup = sum(1 for _, _, m, _ in items if m == n) > 1
        if dup and g in ("sheet_number", "level", "grid"):
            ok, reason = False, "duplicate name"
        if ok:
            continue
        count_out += 1
        row = {"id": i, "scope": sc, "group": g, "name": n, "signature": a["signature"], "reason": reason}
        if suggest:
            toks = [recase(t, style) for t in a["tokens"]]
            if common_prefix and toks and toks[0] != common_prefix and not any(t == common_prefix for t in toks):
                toks = [common_prefix] + toks
            joiner = sep if sep else " "
            proposal = joiner.join(toks)
            if proposal == n or proposal == "":
                row["suggestion"] = None
                row["suggestion_note"] = "no automatic correction: rename by hand"
            else:
                row["suggestion"] = proposal
                row["conflict"] = proposal in names
                if rx is not None:
                    row["suggestion_matches_pattern"] = rx.fullmatch(proposal) is not None
        outliers.append(row)
    summary_rows.append({"group": g, "count": len(items), "dominant_signature": sig,
                         "share": round(float(sig_n) / len(items), 3) if items else 0.0,
                         "separator": sep, "case": style, "prefix": common_prefix, "outliers": count_out})

result = page(outliers, key=lambda d: (d["group"], str(d["name"]).lower(), d["id"]), order="group,name", name="outliers")
result.update({"groups": summary_rows, "pattern": str(user_pattern) if user_pattern else None,
               "signature_legend": {"N": "digits", "A": "UPPER", "a": "lower", "Aa": "Capitalised", "x": "mixed case",
                                    "9": "contains digits", "S": "symbols"},
               "renamed": 0, "note": "nothing renamed: apply with set_element_parameters (Name) or renumber_sheets"})
