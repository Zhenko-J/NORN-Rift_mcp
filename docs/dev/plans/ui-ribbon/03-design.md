# Design: UI workstream — ribbon, windows and activity card (M5)

Gate 3, written on 2026-10-13 on the basis of the approved gates 1 and 2 and of ADR-029. No method body here: files, signatures, call stack, tests and uncertainties. Visual values: gate 1 § Common visual language, completed by Z_D01 `design.md` where gate 1 is silent (display sizes 208/148/96/64/44 px, numeral ≥ 96 px on a window, dots 22/34/56 px, gutter 14 px, control radius 14 px, card padding 34 px or 20 px compact, click target ≥ 44 px, measure ≤ 720 px).

## Files

Convention: **N** = new, **M** = modified, **D** = moved. Everything under `Rift.Core` and `Rift.Ui` is tested without Revit.

**Proposed split (to approve, point 1 of the least certain decisions)**: a **`Rift.Ui`** project (`net8.0-windows`, `UseWPF`, references `Rift.Core`, **never the Revit API**) carries the theme, the kit, the icons, the card and the windows; `Rift.Revit` keeps only what touches the API (ribbon, glue in `Host`). Without this project, nothing of the interface can be tested in xUnit (`Rift.Tests` cannot reference `Rift.Revit`, which depends on the Revit API). It refines gate 2 (which said `Rift.Revit/Ui`) without changing any of its decisions; ADR-021 (solution layout) gets a line upon approval.

### `addin/src/Rift.Core` (without Revit, without WPF)

| File | Role |
|---|---|
| `Control/PauseGate.cs` N | state `Running`/`Paused`, `Pause(by)`/`Resume()`/`Toggle(by)`, lease revocation, cancellation of jobs not started, `Changed` event |
| `Activity/RequestRecord.cs` N | one activity line: key, time, label, status, code, message, duration, `run_id`, `ChangeSummary?` |
| `Activity/ChangeSummary.cs` N | M2 receipt reduced to what History shows: counts per category + reason; `From(JsonNode? result)` |
| `Activity/ActivityLog.cs` N | circular session buffer (500), update by key (a job `accepted` then finished = one line), counters, `Version` |
| `Activity/Outcome.cs` N | single status/code table → dot state + aside (`succeeded`, `still running`, `refused — …`) shared by the card and History |
| `Jobs/Job.cs` M | `Finished` event raised by `MarkDone` and by `TryCancelBeforeStart` |
| `Jobs/JobTable.cs` M | `CancelNotStarted(ErrorInfo)` → number of jobs cancelled |
| `Protocol/RequestRouter.cs` M | pause gate before the handler lookup and before the lease; `Completed` becomes `Action<RequestRecord>`; no event for `op: job`; an `accepted` job emits a second record at `Job.Finished` |
| `Config/RiftConfig.cs` M | `Developer` field (`developer`, default `false`); `WithActivityCard(bool)` |

### `addin/src/Rift.Ui` (new project, WPF in code, without Revit)

| File | Role |
|---|---|
| `Rift.Ui.csproj` N | `UseWPF`, `AllowUnsafeBlocks` (P/Invoke of the card), references `Rift.Core`; linked `EmbeddedResource`: `docs/pamphlet/tools.json` |
| `Theme.cs` N | the **only** file with colours, radii, sizes, font, shadow, durations; frozen brushes; `ReduceMotion` |
| `Kit/Tracked.cs` N | `FrameworkElement` that draws a text with letter spacing (`FormattedText` per glyph): WPF has no `letter-spacing` |
| `Kit/Z.cs` N | factory of primitives: `Card`, `Numeral`, `MicroLabel`, `Aside`, `Pastille`, `PastilleGrid`, `InsetTile`, `GhostButton`, `Switch`, `Rule` |
| `Kit/ZTable.cs` N | `ListView` + `GridView` built in code, virtualised, styled by `Theme` (History, Tools) |
| `Kit/ZAudit.cs` N | walks the visual tree: number of elements painted in accent, pure white outside text on accent, `Border` without radius; used by the tests and the `developer` mode |
| `Icons.cs` N | Lucide paths (ISC notice at the top) and `Render(name, px, scale)` → `BitmapSource` |
| `PastilleState.cs` N | `Done`, `Running`, `Failed`, `Paused` |
| `ActivityCard.cs` D+M | moved from `Rift.Revit/Ui`; ADR-023 mechanics unchanged; `CardContent` content; Z_D01 |
| `CardContent.cs` N | what the card displays (dot, label, aside, code, message); factories `From(RequestRecord)`, `Connected`, `Paused`, `Resumed` |
| `IUiHost.cs` N | what the windows ask of the host: snapshots, pause, card, log path |
| `Windows/RiftWindow.cs` N | base: Win32 owner, not topmost, `ShowOrActivate`, 1 s timer only when visible, title `Brand.Product · <name>` |
| `Windows/StatusWindow.cs` N | numeral `CALLS SERVED`, client / server / pipe / log tiles, `activity card`, `pause`, `copy log path` |
| `Windows/HistoryWindow.cs` N | numeral `THIS SESSION`, dot grid, table |
| `Windows/ToolsWindow.cs` N | numeral = tools, `implemented`/`designed` dots, filter by risk |
| `Windows/UiWindows.cs` N | one instance per window, opening/activation, closing on shutdown |
| `ViewModels/StatusSnapshot.cs` N | immutable record read by Status |
| `ViewModels/HistoryView.cs` N | rows and dots from an `ActivitySnapshot` |
| `ViewModels/ToolCatalog.cs` N | reading of `tools.json`, counters, filter |

### `addin/src/Rift.Revit`

| File | Role |
|---|---|
| `Rift.Revit.csproj` M | references `Rift.Ui`; `UseWPF`/`AllowUnsafeBlocks` removed if they only serve the moved card |
| `Ui/Ribbon.cs` N | `NORN` tab, `RIFT` panel, buttons, on/off swap, `developer` |
| `Ui/ActivityCard.cs` D | → `Rift.Ui` |
| `Ui/StatusReport.cs` D | → `Rift.Ui/ViewModels/StatusSnapshot.cs` (the text disappears) |
| `Host.cs` M | `Start(app, bootstrapPath)`, `Invoke(command, arg)`, implements `IUiHost`, creates `PauseGate`, `ActivityLog`, `Ribbon`, `UiWindows` |

### `addin/src/Rift.Addin` (bootstrap)

| File | Role |
|---|---|
| `App.cs` M | loads the context, `Start(app, path)`, a single `MethodInfo` (`Invoke`); `BuildRibbon` removed |
| `RelayCommand.cs` N | abstract `IExternalCommand` base: relays `Command` to `App.Invoke`, never throws towards Revit |
| `Commands.cs` N | `ServerToggleCommand`, `StatusCommand`, `HistoryCommand`, `CardCommand`, `ToolsCommand`, `ProbePythonCommand` (one line each); `InboxCommand` in M4 |
| `StatusCommand.cs`, `ProbePythonCommand.cs` D | absorbed by `Commands.cs` |

### Tests, server, documentation

| File | Role |
|---|---|
| `addin/tests/Rift.Tests/Rift.Tests.csproj` M | references `Rift.Ui`, `UseWPF` |
| `addin/tests/Rift.Tests/Sta.cs` N | runs a test on an STA thread with a `Dispatcher` (xUnit does not provide one) |
| `addin/tests/Rift.Tests/{PauseGateTests,ActivityLogTests,OutcomeTests,ChangeSummaryTests,ThemeTests,KitTests,IconsTests,WindowsTests,ActivityCardTests,ToolCatalogTests}.cs` N | see test plan |
| `addin/tests/Rift.Tests/{RequestRouterTests,JobTableTests,ArchitectureTests,PolicyAndJournalTests}.cs` M | pause, `Completed`, `CancelNotStarted`, source rules, `developer` |
| `addin/tests/Rift.PipeHost/Program.cs` M | variable `RIFT_PIPEHOST_PAUSED=1`: starts paused |
| `server/src/rift_mcp/client.py` M | `PAUSED`: forgets the lease, no retry |
| `server/tests/unit/test_client.py`, `server/tests/integration/test_pipehost.py` M | see test plan |
| `docs/PROTOCOL.md` M | semantics of `PAUSED` (before the lease, `result.paused_since_utc`, no handler) |
| `docs/DECISIONS.md` M | ADR-021: `Rift.Ui` line (if point 1 is approved) |
| `THIRD_PARTY.md` M | Lucide, ISC, list of copied icons |
| `SECURITY.md`, `README.md`, `CHANGELOG.md` M | pause on the add-in side; captures; entry |

## Types and signatures (without bodies)

### Core

```csharp
namespace Rift.Core.Control;

public enum ServerState { Running, Paused }

public sealed record PauseInfo(ServerState State, DateTimeOffset? SinceUtc, string? By);

/// Thread-safe. Pause() is synchronous: once it returns, every request reaching the router is refused.
public sealed class PauseGate
{
    public PauseGate(LeaseManager lease, JobTable jobs, Func<DateTimeOffset>? clock = null);
    public PauseInfo State { get; }
    public bool IsPaused { get; }
    /// Raised on the caller's thread after the state changed; never under the lock.
    public event Action<PauseInfo>? Changed;
    /// Revokes the lease, cancels queued jobs with PAUSED; returns the number of jobs cancelled. Idempotent.
    public int Pause(string by);
    public void Resume();
    /// Returns the new state.
    public PauseInfo Toggle(string by);
}
```

```csharp
namespace Rift.Core.Activity;

public sealed record CategoryChange(string Category, int Added, int Modified, int Deleted);

public sealed record ChangeSummary(IReadOnlyList<CategoryChange> Categories, string? Reason)
{
    /// Reads result.changes (format fixed by M2); null when absent or malformed. Category names go through the sanitiser (ADR-020), at most 50 categories.
    public static ChangeSummary? From(JsonNode? result);
    public int Total { get; }
}

/// Key = job id when the request became a job, otherwise a per-log sequence number.
public sealed record RequestRecord(string Key, DateTimeOffset Utc, string Label, string Status, string? Code, string? Message,
    long ElapsedMs, string? RunId, ChangeSummary? Changes);

public sealed record ActivitySnapshot(IReadOnlyList<RequestRecord> Records, long Total, int Succeeded, int Failed, int Running, long Version);

public sealed class ActivityLog
{
    public const int DefaultCapacity = 500;
    public ActivityLog(int capacity = DefaultCapacity);
    /// Inserts, or replaces the record with the same key in place (accepted → finished). Total counts distinct keys since start.
    public void Upsert(RequestRecord record);
    public string NextKey();
    public long Version { get; }
    public ActivitySnapshot Snapshot();
}

public enum OutcomeKind { Done, Running, Failed, Paused }

public static class Outcome
{
    /// ok → Done "succeeded"; accepted|running → Running "still running"; refused PAUSED → Paused "paused by you";
    /// refused|error → Failed "refused — <message>" / "failed — <message>". Single table used by card and History.
    public static (OutcomeKind Kind, string Aside) Of(string label, string status, string? code, string? message);
}
```

```csharp
namespace Rift.Core.Jobs;
public sealed class Job      { /* existing */ public event Action<Job>? Finished; }
public sealed class JobTable { /* existing */ public int CancelNotStarted(ErrorInfo error); }

namespace Rift.Core.Protocol;
public sealed class RequestRouter
{
    public RequestRouter(IEnumerable<IOperationHandler> handlers, JobTable jobs, IJobRunner apiThread, Func<TargetInfo> target, FileLog log,
        TimeSpan? startTimeout = null, TimeSpan? defaultTimeout = null, LeaseManager? lease = null,
        PauseGate? pause = null, ActivityLog? activity = null);
    /// Raised once per request (none for op "job"), and once more when an accepted job finishes (same Key).
    public event Action<RequestRecord>? Completed;
}

namespace Rift.Core.Config;
public sealed record RiftConfig(bool ActivityCard, IReadOnlyList<string> SandboxMarkers, IReadOnlyList<string> ReferenceNames,
    IReadOnlyList<string> AgentPatterns, int StartTimeoutS, bool Developer)
{
    public RiftConfig WithActivityCard(bool on);
}
```

### Ui

```csharp
namespace Rift.Ui;

public static class Theme
{
    public static class Palette   // gate 1 values, verbatim
    {
        public static readonly Color Ground, Card, Inset, Ink, SubInk, Quiet, Hairline, Stroke, Accent, OnAccent, Success, Warning, Failure;
    }
    public static Brush Brush(Color c);                 // cached, frozen
    public static readonly FontFamily Mono;             // "Consolas, Courier New"
    public static class Size  { public const double Numeral = 96, NumeralCompact = 64, Body = 15, BodySmall = 13, Label = 11, Pastille = 22, PastilleGrid = 34, Gutter = 14, HitMin = 44, Measure = 720; }
    public static class Radius { public const double Window = 28, Panel = 20, Control = 14; }
    public static class Pad    { public const double Card = 34, Compact = 20; }
    public const double LabelTrackingEm = 0.2, NumeralTrackingEm = -0.05;
    public static Effect Shadow();                      // one warm shadow: rgba(25,25,24,.16), blur 34, offset 14
    public static readonly TimeSpan Appear;             // 220 ms, 4 px rise
    public static bool ReduceMotion { get; }            // !SystemParameters.ClientAreaAnimation
}

public enum PastilleState { Done, Running, Failed, Paused }

public static class Z
{
    public static Border Card(UIElement child, double radius = Theme.Radius.Panel, bool compact = false);
    public static FrameworkElement Numeral(string digits, double size = Theme.Size.Numeral);
    public static FrameworkElement MicroLabel(string text);          // upper-cased here, tracked 0.2 em, Quiet ink
    public static TextBlock Aside(string text);                       // lower case enforced by the caller; no trailing period (asserted in tests)
    public static Shape Pastille(PastilleState state, double size = Theme.Size.Pastille);
    public static Panel PastilleGrid(IReadOnlyList<PastilleState> states, int perRow = 7);
    public static Border InsetTile(string label, string value, string? aside = null);
    public static Button GhostButton(string verb, Action onClick);   // 2 px stroke, round, ≥ 44 px high
    public static ToggleButton Switch(bool on, Action<bool> changed);
    public static Rectangle Rule();
}

public sealed class Tracked : FrameworkElement
{
    public Tracked(string text, double size, double trackingEm, FontWeight weight, Brush ink);
}

public static class ZAudit
{
    public static int CountAccent(DependencyObject root);
    public static IReadOnlyList<string> Violations(DependencyObject root);   // pure white outside OnAccent text, Border without radius, non-Mono font
}

public static class Icons
{
    public const string Power = "power", Pause = "pause", Gauge = "gauge", History = "history", Card = "panel-bottom", Book = "book-open", Inbox = "inbox", Flask = "flask-conical";
    public static BitmapSource Render(string name, int px, double scale);   // stroke 1.75 on a 24 box, round caps/joins, Ink, never filled
}

public sealed record CardContent(PastilleState State, string Label, string Aside, string? Code, string? Message)
{
    public static CardContent From(RequestRecord r);
    public static CardContent Connected(string client);
    public static CardContent Paused(PauseInfo p);
    public static CardContent Resumed();
}

internal sealed partial class ActivityCard : IDisposable
{
    public ActivityCard(IntPtr revitMainWindow, FileLog log);
    public bool Enabled { get; set; }
    public void Show(CardContent content);
    public void Hide();
}

public interface IUiHost
{
    StatusSnapshot Status();
    ActivitySnapshot Activity();
    PauseInfo TogglePause(string by);
    void SetActivityCard(bool on);       // persists config.json, hides the card when off
    string LogFolder { get; }
}

public abstract class RiftWindow : Window
{
    protected RiftWindow(IntPtr owner, string name, IUiHost host);
    protected IUiHost Host { get; }
    protected abstract UIElement Build();
    protected abstract void Refresh();   // timer tick while visible; skipped when the snapshot version did not change
    public void ShowOrActivate();
}
public sealed class StatusWindow  : RiftWindow { public StatusWindow(IntPtr owner, IUiHost host); }
public sealed class HistoryWindow : RiftWindow { public HistoryWindow(IntPtr owner, IUiHost host); }
public sealed class ToolsWindow   : RiftWindow { public ToolsWindow(IntPtr owner, IUiHost host, ToolCatalog catalog); }

public sealed class UiWindows : IDisposable
{
    public UiWindows(IntPtr owner, IUiHost host, Func<ToolCatalog> catalog);
    public void Open(string name);       // "status" | "history" | "tools"
}

public sealed record StatusSnapshot(string Version, string? PipeName, int Served, LeaseHolder? Holder, DateTimeOffset? LeaseUntil,
    int Generation, string? LastRefusal, PauseInfo Pause, bool CardAvailable, bool CardEnabled, string LogFolder, string Engine);

public sealed record HistoryRow(string Time, string Tool, string Outcome, string? Code, string Duration, PastilleState State, string? Changes);
public static class HistoryView
{
    public static IReadOnlyList<HistoryRow> Rows(ActivitySnapshot s, TimeZoneInfo zone);   // newest first
    public static IReadOnlyList<PastilleState> Pastilles(ActivitySnapshot s);              // oldest first, last row ragged
}

public sealed record ToolEntry(string Name, string Wave, string Toolset, string Risk, string Status, string Description, IReadOnlyList<string> Origin);
public sealed class ToolCatalog
{
    public static ToolCatalog LoadEmbedded();
    public static ToolCatalog Load(Stream json);
    public string Version { get; }
    public string CurrentWave { get; }
    public IReadOnlyList<ToolEntry> Tools { get; }
    public int Implemented { get; }
    public IEnumerable<ToolEntry> Filter(string? risk);
}
```

### Revit and bootstrap

```csharp
namespace Rift.Revit.Ui;
internal sealed class Ribbon
{
    /// Creates or reuses NORN (ArgumentException = already there), adds the RIFT panel:
    /// [on/off large] | [status, history, card stacked] | [tools large] | [probe python small, developer only].
    public static Ribbon Build(UIControlledApplication app, string bootstrapPath, bool developer, double scale, FileLog log);
    public void SetPaused(bool paused);        // API/UI thread: ItemText, LargeImage, Image, ToolTip
    public void SetCard(bool on);              // ItemText "card on" / "card off"
}

namespace Rift.Revit;
public sealed class Host : IDisposable, IUiHost
{
    public void Start(UIControlledApplication app, string bootstrapPath);
    public void Stop();
    /// "server.toggle" | "status" | "history" | "card.toggle" | "tools" | "probe.python"; arg = UIApplication. Never throws; returns an error text or null.
    public string? Invoke(string command, object? arg);
}

namespace Rift.Addin;
public sealed class App : IExternalApplication { internal static string? Invoke(string command, object? arg); }
public abstract class RelayCommand : IExternalCommand
{
    protected abstract string Command { get; }
    public Result Execute(ExternalCommandData commandData, ref string message, ElementSet elements);   // TaskDialog only if Invoke returned an error text
}
public sealed class ServerToggleCommand : RelayCommand { protected override string Command => "server.toggle"; }
// StatusCommand, HistoryCommand, CardCommand, ToolsCommand, ProbePythonCommand: same shape
```

### Server

```python
# client.py — _check(): code == "PAUSED" → self._lease_until = None; raise RiftError("PAUSED", message, details)
#   (no retry, no automatic re-lease: the next tool call leases again and gets PAUSED again while paused)
```

## Call stack

**Start-up**: `App.OnStartup` → `Host.Start(app, bootstrapPath)` → (unchanged up to the router) → `PauseGate(lease, jobs)` → `ActivityLog` → `RequestRouter(…, pause, activity)` → `router.Completed += OnCompleted` → `PipeListener.Start` → `Ribbon.Build(app, path, config.Developer, scale)` → `Icons.Render` × 2 sizes → `ActivityCard` (Rift.Ui) → `UiWindows`. `pause.Changed += p => EnqueueUi(_ => { ribbon.SetPaused(p.State == Paused); card.Show(CardContent.Paused(p) | Resumed()); })`.

**On/off click**: Revit → `ServerToggleCommand.Execute` → `App.Invoke("server.toggle", uiapp)` → `Host.Invoke` → `PauseGate.Toggle("you")` → `LeaseManager.Revoke` + `JobTable.CancelNotStarted(PAUSED)` (each cancelled job raises `Finished` → `Completed` → History) → `Changed` → `EnqueueUi(ribbon.SetPaused, card.Show)` (executed as soon as Revit hands back control, just after the command).

**Request while paused**: `PipeListener` (auth OK) → `RequestRouter.Handle` → `pause.IsPaused` → `Refuse(PAUSED, "paused by the user in Revit", {paused_since_utc})` → `Completed(record)` → `ActivityLog.Upsert` + `EnqueueUi(card.Show)`. No handler, no lease, no job.

**Normal request**: … → handler or job → response; `ok|error|refused` → `Completed(record{Key = NextKey()})`; `accepted` → `Completed(record{Key = job.Id, Status = accepted})` and `job.Finished += j => Completed(record{Key = j.Id, final})`. `op: job` → response to the client, no `Completed`. `OnCompleted`: `ActivityLog.Upsert(r)`; `EnqueueUi(card.Show(CardContent.From(r)))`; `LEASE_HELD` → `_lastRefusal`.

**Authentication refusal**: `PipeListener.Unauthorized` → `Host.OnUnauthorized` → `ActivityLog.Upsert(record{Label = "request", refused, UNAUTHORIZED})` + card (limited to one every 2 s, unchanged).

**Windows**: `StatusCommand` → `Host.Invoke("status")` → `UiWindows.Open("status")` → `StatusWindow.ShowOrActivate` → timer → `IUiHost.Status()` → redraw if changed. `pause` button → `IUiHost.TogglePause("you")` (same path as the ribbon). Switch → `IUiHost.SetActivityCard(on)` → `RiftConfig.WithActivityCard(on).Save` + `card.Enabled` + `EnqueueUi(ribbon.SetCard)`. `copy log path` → `Clipboard.SetText(LogFolder)` (one retry after 100 ms if the clipboard is busy, otherwise aside `clipboard busy — path shown above`).

**Shutdown**: `Host.Stop` → `UiWindows.Dispose` (closes the windows) → existing.

## Test plan

Each line: **assertion** — test — why it fails on the current code. WPF tests run on an STA thread (`Sta.Run`).

### xUnit — Core

1. **`Pause()`: `IsPaused`, the lease holder becomes `null`, a queued job not started ends `PAUSED` (refused) and is never executed, a started job is not touched; `Resume()` returns `Running`; two `Pause()` = a single `Changed`** — `PauseGateTests` — `PauseGate` does not exist.
2. **While paused, every authenticated request (`lease`, `context`, `run`, unknown op) receives `refused/PAUSED` with `paused_since_utc`, no handler is called (counter 0), no job created, the lease stays empty** — `RequestRouterTests.Paused_refuses_everything_before_lease` — the router has no pause gate.
3. **After `Resume()`, a client's first request takes the lease back and executes** — `RequestRouterTests.Resume_admits_again` — same.
4. **`CancelNotStarted` cancels `queued` jobs only and raises `Finished` for each** — `JobTableTests` — method and event missing.
5. **`Completed`: a simple request → one record; an `accepted` job → two records with the same `Key` (accepted then final) even without `op: job` from the client; `op: job` → none** — `RequestRouterTests.Completed_records` — `Completed` carries four strings and also fires for `job`.
6. **`ActivityLog`: 501 insertions → 500 rows, `Total` = 501, the oldest is out; `Upsert` of an existing key replaces in place without changing `Total`; `Version` grows at each write; a snapshot does not move after a later write; 8 threads × 1,000 insertions without exception** — `ActivityLogTests` — does not exist.
7. **`Outcome.Of` covers the table: ok, accepted, running, refused `PAUSED` → `Paused`, refused `LEASE_HELD` → `Failed` + `refused — held by …`, error `SCRIPT_ERROR` → `Failed`; no aside ends with a full stop or contains a capital letter outside codes** — `OutcomeTests` — does not exist (the card has its own `switch`).
8. **`ChangeSummary.From`: `changes` absent → `null`; expected format → counts and reason; control characters removed (ADR-020); more than 50 categories → 50** — `ChangeSummaryTests` — does not exist.
9. **`config.json`: `developer` absent → `false`, `true` read; `WithActivityCard(false).Save` then `Load` → `false`, other fields unchanged** — `PolicyAndJournalTests` (config) — field missing.

### xUnit — Ui (STA)

10. **Each colour of `Theme.Palette` equals the gate 1 value** (13-row table) — `ThemeTests` — `Theme` does not exist.
11. **`Tracked`: the measured width of `CALLS SERVED` at 0.2 em exceeds the one at 0 em by `11 × 0.2 × (n − 1)` px within ±1 px; at −0.05 em it is shorter** — `KitTests.Tracking` — WPF has no letter spacing.
12. **`PastilleGrid` of 15 states → rows of 7, 7, 1; `Pastille(Paused)` without fill, 2 px outline; `Pastille(Running)` painted in accent; `GhostButton` ≥ 44 px high** — `KitTests` — does not exist.
13. **Each window (Status, History, Tools), built with a fake `IUiHost` in each of its states (empty, paused, client connected, job running, failures), has `ZAudit.CountAccent ≤ 1`, no `ZAudit.Violations`, a numeral ≥ 96 px, `Topmost == false`, an owner** — `WindowsTests` — no window exists.
14. **History: 3 successes, 1 `LEASE_HELD`, 1 running job → numeral `5`, dots solid ×3, red ×1, orange ×1, `LEASE_HELD` row with the same code and message as the response** (criterion 2) — `WindowsTests.History_matches_records` — same.
15. **Card: after `EnsureHandle`, the extended style contains `WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`; `ShowActivated == false`, `Focusable == false`, `Topmost == false`; `Show(CardContent.From(running))` → a single accent dot; `Enabled = false` → `Show` does not make the window visible; no numeral** — `ActivityCardTests` — the current card does not expose `CardContent` and paints a green/red border strip.
16. **`Icons.Render`: for each icon, 16 and 32 px at scale 1 → bitmaps 16×16 and 32×32; at scale 1.5 → 24×24 and 48×48; at least one ink pixel, no orange pixel** — `IconsTests` — does not exist.
17. **`ToolCatalog.LoadEmbedded`: same number of tools and same `current_wave` as `docs/pamphlet/tools.json` read from disk; `Filter("auto")` returns only `auto`** — `ToolCatalogTests` — does not exist.

### xUnit — architecture (reading of sources and references)

18. **No `Color.FromRgb`, `Color.FromArgb`, `Colors.`, `#RRGGBB` literal, `new FontFamily`, numeric `CornerRadius(` outside `Theme.cs` in `Rift.Ui` and `Rift.Revit`** — `ArchitectureTests.Visual_literals_live_in_theme` — `ActivityCard.cs` contains some today.
19. **No `"RIFT"` nor `"NORN"` literal outside `Brand.cs` in `addin/src`** (criterion 5) — `ArchitectureTests.Product_name_has_one_source` — to check; fails if an interface string slips in.
20. **No `Topmost = true` in `addin/src`; `Rift.Ui` does not reference the Revit API; `Rift.Addin` references only `RevitAPI*` and the framework** — `ArchitectureTests` — `Rift.Ui` does not exist.

### pytest

21. **`refused/PAUSED` response → `RiftError("PAUSED")`, `client.leased` becomes false, no second send** — `test_client.py::test_paused_forgets_lease_and_does_not_retry` — `_check` does not handle `PAUSED`.
22. **Against PipeHost started with `RIFT_PIPEHOST_PAUSED=1`: `get_context` → `PAUSED`, the fake handler executed nothing** — `test_pipehost.py::test_paused_host_refuses` — PipeHost does not know the variable.

### Acceptance in Revit (manual, recorded in `00-status.md`, `SANDBOX` copy)

23. **Criterion 1**: click `server on` → `paused`; 10 `get_context` calls launched within the following second → 10 `PAUSED`; no `execute op=` line in the add-in log during the pause; second click → the next call goes through.
24. **Criterion 2**: scenarios 3, 8, 9, 10, 11, 12 of the benchmark replayed; each call appears in History with the code received by the assistant.
25. **Criterion 3**: Z_D01 five-point grid filled in for the card (4 states), Status, History, Tools, with captures; icons sharp at 100 % and 150 % display scaling.
26. **Criterion 4**: continuous typing in a Revit text field during a burst of 20 `get_context` → no character lost; a modal box open → the card only appears when it closes.
27. **Criterion 5**: `Brand.Product` changed to `RIFTX` in a local build → tab, panel, titles and card display `RIFTX`, test 19 green; build discarded.
28. **Shared tab**: a second plugin of the NORN suite (or, failing that, a test add-in that creates `NORN` before RIFT) → a single tab, two panels.

## Least certain decisions

1. **New `Rift.Ui` project.** Uncertainty: one more assembly in the isolated context and in `deps.json`; WPF from a second assembly of the `rift` context has never been loaded in Revit. Benefit: the whole display is tested without Revit. Check: slice 1 (tracer bullet) displays the card from `Rift.Ui`. Fallback: merge into `Rift.Revit` and interface tests limited to the view models placed in `Rift.Core`.
2. **Letter spacing drawn by hand (`Tracked`).** WPF has no `letter-spacing`; glyph-by-glyph `FormattedText` loses kerning (no effect in Consolas, a monospaced font) and text accessibility (expose `AutomationProperties.Name`). Check: test 11 and capture; fallback: thin spaces inserted (fixed approximation).
3. **Icons rendered by `RenderTargetBitmap` in the ribbon.** Revit's ribbon (AdWindows) may resize an image whose DPI is not 96 and render it blurry. Check: acceptance 25 at 100 % and 150 %; fallback (ADR-029 §4): PNGs at build time, DPI 96, one size per scale.
4. **Ribbon update through `EnqueueUi` rather than directly in the command.** Uniform (ribbon and Status window go through the same path), but the button changes its look one loop turn after the click; if Revit goes straight into a modal box, the label waits. Criterion 1 does not depend on it (the gate switches synchronously). Check: acceptance 23; fallback: direct call when `Invoke` comes from a command (valid API context).
5. **`PAUSED` as an empty dot, not red.** Gate 1 says "red = failed or refused" and "empty = paused"; a request refused **because** the user paused falls under both. Choice: empty, because it is the state the user wanted, not a breakdown. To confirm at this gate.
6. **`Job.Finished` raised on the API thread** from `MarkDone`: the subscriber does an `Upsert` (short lock) and an `EnqueueUi` from inside `Execute` (new `Raise` while the handler is running). Revit accepts it according to the documentation, never exercised here. Check: test 5 on the fake dispatcher, then acceptance 24 with a long `run_query`.
7. **Shadow on an `AllowsTransparency` window**: software rendering, the window must grow by the shadow margin (34 + 14 px) and the card placement must subtract it. Check: capture of acceptance 25 and no stutter in a burst (acceptance 26); fallback: shadow reduced to 12 px on the card only.
8. **Room in the shared tab**: one large button, a stack of three, one large button, plus "Probe Python" in `developer` mode. If other NORN plugins fill the tab, Revit collapses the panel. Check: acceptance 28; fallback: `PulldownButton` for Activity.
9. **`RiftConfig.Save` rewrites the whole file** and loses unknown or hand-added keys (nothing depends on them today). Check: test 9; fallback: `JsonObject` merge, read then rewritten.
