# rift-tool: write
# Show rebar unobscured in a view (Rebar.SetUnobscuredInView) and choose how a rebar set is presented in it
# (SetPresentationMode: all bars, first and last, middle; M8). Revit 2026 has no "view as solid" API any more.
# inputs: rebar_ids, view, unobscured, presentation
from Autodesk.Revit.DB.Structure import Rebar, RebarPresentationMode

MODES = {"all": "All", "first_last": "FirstLast", "middle": "Middle"}


def safe(f, default=None):
    try:
        return f()
    except Exception:
        return default


v = require_document_view(arg("view"))
unobscured = arg("unobscured")
presentation = arg("presentation")
if unobscured is None and presentation is None:
    raise ValueError("pass unobscured or presentation")
if presentation is not None and presentation not in MODES:
    raise ValueError("presentation must be all, first_last or middle")
bars = []
for ref in arg("rebar_ids", required=True):
    r = element(ref, "rebar")
    if not isinstance(r, Rebar):
        raise ValueError("element %d (%s) is not a rebar" % (iid(r.Id), cat_name(r)))
    if all(iid(x.Id) != iid(r.Id) for x in bars):
        bars.append(r)
if len(bars) > 5000:
    raise ValueError("%d rebar: 5000 at most per call" % len(bars))
before = [{"id": iid(r.Id), "unobscured": safe(lambda: bool(r.IsUnobscuredInView(v)))} for r in bars[:200]]
with tx("set_rebar_visibility"):
    for r in bars:
        try:
            if unobscured is not None:
                r.SetUnobscuredInView(v, bool(unobscured))
            if presentation is not None and r.NumberOfBarPositions > 1:
                r.SetPresentationMode(v, getattr(RebarPresentationMode, MODES[presentation]))
        except Exception as e:
            raise ValueError("Revit refused the change on rebar %d in view '%s': %s" % (iid(r.Id), v.Name, getattr(e, "Message", e)))
    after = [{"id": iid(r.Id), "unobscured": safe(lambda: bool(r.IsUnobscuredInView(v)))} for r in bars[:200]]
result = {"view": {"id": iid(v.Id), "name": v.Name}, "changed": listed([iid(r.Id) for r in bars]),
          "presentation": presentation, "before": before, "after": after}
