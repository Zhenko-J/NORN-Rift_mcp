# Comparison with other Revit MCP servers

The [2026-10-16 benchmark](benchmark/2026-10-16-comparison.md) compared the three MCP servers for Revit installed on the maintainer's workstation, in one live Revit 2026.3 session, on a SANDBOX copy. It combined a measured scenario bench with static review. It follows the [2026-10-09 baseline](benchmark/2026-10-09-comparison.md), which scored RIFT on its design only. The scenarios are in [docs/benchmark/scenarios.md](benchmark/scenarios.md).

| | RIFT | rvt-mcp (BIMWright) 1.1.0 | pyRevit MCP extension 0.1.0 |
|---|---|---|---|
| Tools / prompts / resources (at the benchmark; RIFT has <!--count:tools-->345<!--/count--> tools, <!--count:prompts-->23<!--/count--> prompts and <!--count:resources-->1<!--/count--> resource at HEAD, M8's AutoCAD writes not played yet) | 61 / 3 / 1 | 233 / 6 / 1 | 20 / 0 / 0 |
| Transport | Named pipe with explicit ACL, HMAC per frame, lease | Named pipe, per-session token | HTTP on localhost, no authentication |
| Free code | IronPython 3.4, import guard, timeout | C# (Roslyn), on by default | IronPython 2.7, no timeout |
| Document policy in the server | Yes (SANDBOX / reference at the benchmark; working modes since ADR-037) | No | No |
| Scenario score (unweighted, 12 scenarios; rvt-mcp: 10 played) | 22 / 24 | 7 / 20 | 2 / 24 |
| Save during a run | refused inside Revit | saved (only a client-side hook asked) | saved (only a client-side hook asked) |
| Revit blocked by a modal dialog | `REVIT_BUSY` naming the dialog, job cancelled | client timeout, no reason | timeout; the request stays queued and runs later |

In short:

- **RIFT** was the only server whose guard rails held on every security scenario measured. Its read-only mode was weaker than it claimed; the fixes (ADR-036) were accepted in Revit on 2026-10-19 (see [known limitations](SAFETY.md#security-status-and-known-limitations)).
- **rvt-mcp** has by far the broadest and best-guided tool surface and a richer in-Revit interface. As configured for the test, nothing in the server stopped a write, so the benchmark recommends running it with its read-only or no-free-code options alongside RIFT.
- **The pyRevit MCP extension** executed unauthenticated code sent to its local HTTP port and failed every measured security scenario.

Since the benchmark, M7 gave each of rvt-mcp's 233 tools a counterpart in RIFT, a prompt or a written exclusion (checked by `test_coverage.py`), and M8 went past that list; the benchmark has not been played again on these versions.

Caveats: the results come from a single workstation and are not reproducible by a third party. Several cells are still pending a human at the keyboard. Each server was scored as configured. And a Revit process is only as safe as the weakest agent add-in it loads.
