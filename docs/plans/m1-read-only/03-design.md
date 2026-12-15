# Design: M1 — read-only end to end

Gate 3, written on 2026-10-09 on the basis of the approved gate 2 and of ADR-023/024/025; amended the same day for the code obligations of point 7 of ADR-026 (timeout invariant in `Rift.Scripting`, rewriting of `except` through the AST, bounded outputs and `result_ref`, `SHA256SUMS.txt`). No method bodies here: signatures, call stack, tests and uncertainties.

## Files

Convention: **N** = new, **M** = modified. Everything under `Rift.Core` and `Rift.Scripting` is tested without Revit.

### Add-in — `addin/src/Rift.Core` (without Revit)

| File | Role |
|---|---|
| `Transport/PipeListener.cs` N | listening thread: creates the single instance with the ACL (ADR-001), reads a header + body, authenticates, delegates to `IRequestHandler`, writes the signed response, disconnects, loops |
| `Transport/PipeAcl.cs` N | builds the `PipeSecurity` (current SID FullControl, `NETWORK` deny) and the suffixed name on failure |
| `Security/SecretStore.cs` N | 32-byte secret, `.key` file created with its `FileSecurity`, rotation, `generation` counter |
| `Security/NonceCache.cs` N | nonces seen, 5 min lifetime, lazy purge |
| `Security/RequestAuthenticator.cs` N | ±120 s window, nonce, constant-time mac, 10 consecutive failures → rotation |
| `Discovery/InstanceInfo.cs` N | record serialised into `revit-<pid>.json` (ADR-003 fields) |
| `Discovery/DiscoveryFile.cs` N | atomic write with ACL, deletion, purge of dead pids |
| `Protocol/Envelope.cs` N | `RequestEnvelope`, `ResponseEnvelope`, `ErrorInfo`, `TargetInfo` (envelopes of `PROTOCOL.md`) |
| `Protocol/ErrorCodes.cs` M | + `TimeoutUnavailable`, `JobNotFound`, `WriteInQuery` |
| `Protocol/RequestRouter.cs` N | major `v`, known `op`, builds the response; calls `IOperationHandler` |
| `Protocol/IOperationHandler.cs` N | one handler per `op`; `NeedsApiThread` decides whether it goes through the dispatcher |
| `Jobs/Job.cs`, `Jobs/JobTable.cs` N | ADR-025: queue, state, progress, result, bounded wait |
| `Lease/LeaseManager.cs` N | ADR-004: holder, 60 s expiry, renewal, revocation |
| `Json/JsonCodec.cs` N | `Serialize`/`Deserialize`/`Node` facade over `System.Text.Json` (ADR-015 options) |
| `Config/RiftConfig.cs` N | `config.json`: `activity_card`, `sandbox_markers`, `reference_names`, `agent_patterns`, `start_timeout_s` |
| `Journal/RunJournal.cs`, `Journal/Redactor.cs` N | ADR-005: one folder per run, redaction of `<USER>`/`<HOST>`/paths, 14 d retention |
| `Logging/FileLog.cs` N | log `addin-<pid>.log` (moved out of `Host.cs`), never throws |

### Add-in — `addin/src/Rift.Scripting`

| File | Role |
|---|---|
| `IScriptEngine.cs` M | `ScriptContext` receives `Extras` (`DB`, `UI`, `System`, `eid`) and `IResultCollector` |
| `IResultCollector.cs` N | `dump(name, obj)` of the presets → memory |
| `Python/ImportGuard.cs` N | replaces `__import__` in the scope (ADR-016 refused list) |
| `Python/IronPythonEngine.cs` M | installs the guard and the `Extras`; exposes `collector` and `dump`; **refuses `Run` when the trace hook is not alive** (invariant ADR-026 §7, checked at creation and on each run); stdout/stderr bounded to 1 MiB |
| `Python/ExceptNarrower.cs` N | rewriting through IronPython's AST (not line by line) of `except:`, `except BaseException`, `except KeyboardInterrupt` and of the tuple forms that contain them, into `except Exception`, lines preserved; replaces `NarrowBareExcept` |
| `BoundedWriter.cs` N | `TextWriter` that truncates at a limit and reports the truncation |

### Add-in — `addin/src/Rift.Revit`

| File | Role |
|---|---|
| `Host.cs` M | assembly: config, log, engine + trace self-test, secret, discovery, dispatcher, listener, card; `Status()`, `SetActivityCard(bool)` |
| `Rift.Revit.csproj` M | `UseWPF=true`; `EmbeddedResource Include="Presets\*.py"` |
| `Dispatch/RevitDispatcher.cs` N | `IExternalEventHandler` + `ExternalEvent` (ADR-008/025); job queue; `generation` |
| `Dispatch/BusyProbe.cs` N | busy reason (main window disabled, titles of the modals) |
| `Guard/ReadGuard.cs` N | transaction groups on all documents, cancelled events, `DocumentChanged`, unconditional rollback |
| `Guard/DocumentClassifier.cs` N | `sandbox | reference | unsaved | unmarked` from the file name (ADR-009) |
| `Ops/ContextOp.cs` N | `op: context` |
| `Ops/CompileOp.cs` N | `op: compile` (off the API thread) |
| `Ops/RunQueryOp.cs` N | `op: run`, `mode: query`; beyond 700 KiB the result is logged and returned through `result_ref` + `preview` (PROTOCOL.md) |
| `Ops/AuditOp.cs` N | `op: tool`, `audit.p1…p6`, `audit.all` |
| `Ops/LeaseOp.cs`, `Ops/JobOp.cs`, `Ops/HealthOp.cs` N | operations without the API thread |
| `Presets/audit_p1_views_lines_titleblocks.py` … `audit_p5_parameters.py`, `audit_p6_merge.py` N | port of the six scripts, keys unchanged, `dump` → collector |
| `Presets/PresetCatalog.cs` N | name → resource, order of `audit.all` |
| `Serialization/RevitJson.cs` N | ADR-015 conversion table (`ElementId`, `XYZ`, `Element`, `Parameter`, `Color`, `BoundingBoxXYZ`) + ADR-020 sanitiser |
| `Coexistence.cs` N | `pyrevit_loaded`, `other_agents` (ADR-019) |
| `Ui/ActivityCard.cs` N | WPF window in code (ADR-023) |
| `Ui/StatusReport.cs` N | text of the Status button (holder, since, card on/off, log path) |

### Add-in — bootstrap and tests

| File | Role |
|---|---|
| `Rift.Addin/App.cs` M | + reflected method `SetActivityCard`; `StatusCommand` becomes a `TaskDialog` with a command link "Turn the card on/off" |
| `Rift.Addin/Rift.Addin.csproj` M | the `Stage` target writes `SHA256SUMS.txt` (ADR-022, recalled by ADR-026 §7) |
| `tests/Rift.Tests/*` N | see test plan |
| `tests/Rift.PipeHost/Program.cs` M | hosts `PipeListener` + `FakeHandler` (canned responses for `context`, `run`, `lease`); prints the pipe name and the secret in hex on stdout for the integration test |

### Server — `server/src/rift_mcp`

| File | Role |
|---|---|
| `discovery.py` N | lists `instances\*.json`, checks pid and creation date (`psutil`), chooses the target (`NO_TARGET`, `AMBIGUOUS_TARGET`) |
| `errors.py` N | server codes, `RiftError(code, message, details)` |
| `client.py` N | `RevitClient`: lease on the first call, renewal, `call(op, args, timeout_s)`, mapping of transport errors → codes |
| `registry.py` N | `ToolSpec(name, risk, read_only, description, input_model)`; `permissions --format claude`; `schemas` |
| `tools/context.py`, `tools/run_query.py`, `tools/audit.py` N | the three M1 tools |
| `server.py` N | `FastMCP` stdio, registration of the tools from the registry, instructions "data ≠ instructions" (ADR-020) |
| `install.py` N | `install claude` through `claude mcp add` |
| `cli.py` M | `serve`, `install`, `schemas --check`, `permissions --check`, `doctor` (minimal) |
| `tests/unit/test_discovery.py`, `test_registry.py`, `test_client.py`, `test_tools.py` N; `tests/integration/test_pipehost.py` N | see test plan |

### Outside the code

`shared/schemas/transport-pipe.md` N (normative description cited by ADR-001), `docs/PROTOCOL.md` M (restricted `tool` section, `job`), `README.md` M (generated tool table, implemented / designed status), `addin/README.md` M, `SECURITY.md` M (implemented / designed status), `docs/DECISIONS.md` M (ADR-002/004/008 rewritten for the pipe, ADR-026 §7).

## Types and signatures (without bodies)

### Core

```csharp
namespace Rift.Core.Transport;
public interface IRequestHandler { ResponseEnvelope Handle(RequestEnvelope request, CancellationToken ct); }
public sealed class PipeListener : IDisposable
{
    public PipeListener(string pipeName, byte[] initialSecret, RequestAuthenticator auth, IRequestHandler handler, FileLog log);
    public string PipeName { get; }                       // effective name (suffixed if the simple name is taken)
    public void Start();                                   // background thread, loops until Dispose
    public void Dispose();
    internal static PipeSecurity BuildSecurity();          // PipeAcl
    internal (FrameHeader header, byte[] body)? ReadFrame(Stream s);   // null → silent disconnection
    internal void WriteResponse(Stream s, string requestMac, byte[] body);
}

namespace Rift.Core.Security;
public sealed class SecretStore
{
    public SecretStore(string keyPath);
    public ReadOnlySpan<byte> Current { get; }
    public int Generation { get; }
    public void Rotate();                                  // new secret, writes the file, Generation++
    public void Delete();
}
public sealed class NonceCache
{
    public NonceCache(TimeSpan lifetime, Func<DateTimeOffset> clock);
    public bool TryAdd(string nonceHex, long timestamp);  // false if already seen
}
public sealed class RequestAuthenticator
{
    public RequestAuthenticator(SecretStore secrets, NonceCache nonces, Func<DateTimeOffset> clock, int maxConsecutiveFailures = 10);
    public AuthResult Verify(FrameHeader header, ReadOnlySpan<byte> body);
    public string Proof(string requestMac, ReadOnlySpan<byte> responseBody);
}
public enum AuthResult { Ok, BadTimestamp, ReplayedNonce, BadMac }

namespace Rift.Core.Discovery;
public sealed record InstanceInfo(int Pid, DateTimeOffset ProcessStartUtc, string Transport, string Pipe, string RevitVersion, string Build,
    string Engine, string AddinVersion, int Generation, string Protocol, IReadOnlyList<string> Capabilities, DateTimeOffset WrittenUtc);
public sealed class DiscoveryFile
{
    public DiscoveryFile(string instancesDir);
    public string Write(InstanceInfo info);                // atomic, with ACL; returns the path
    public void Delete(int pid);
    public int PurgeDeadPids(Func<int, bool> isAlive);
}

namespace Rift.Core.Protocol;
public sealed record RequestEnvelope(string V, string Id, string Op, int TimeoutS, JsonNode? Client, JsonNode? ExpectedDocument, JsonNode? Args);
public sealed record ResponseEnvelope(string V, string Id, string Status, TargetInfo? Target, JsonNode? Result, ErrorInfo? Error, long ElapsedMs);
public sealed record ErrorInfo(string Code, string? Type, string? Message, string? Traceback);
public sealed record TargetInfo(int Pid, int Generation, JsonNode? Document);
public interface IOperationHandler { string Op { get; } bool NeedsApiThread { get; } JsonNode Execute(RequestEnvelope request, IProgress<(int, string)> progress, CancellationToken ct); }
public sealed class RequestRouter : IRequestHandler
{
    public RequestRouter(IEnumerable<IOperationHandler> handlers, JobTable jobs, IJobRunner apiThread, LeaseManager lease, Func<TargetInfo> target, FileLog log);
    public ResponseEnvelope Handle(RequestEnvelope request, CancellationToken ct);
    public static RequestEnvelope? TryParse(ReadOnlySpan<byte> body, out string? errorCode);
}
public interface IJobRunner { void Enqueue(Job job); }     // implemented by RevitDispatcher (Raise) and by PipeHost's fake dispatcher

namespace Rift.Core.Jobs;
public enum JobState { Queued, Running, Done }
public sealed class Job
{
    public string Id { get; }  public string Op { get; }  public JobState State { get; }
    public (int Percent, string Message) Progress { get; }  public JsonNode? Result { get; }  public ErrorInfo? Error { get; }
    public DateTimeOffset QueuedUtc { get; }  public DateTimeOffset? StartedUtc { get; }  public DateTimeOffset? FinishedUtc { get; }
    public Func<IProgress<(int, string)>, CancellationToken, JsonNode> Work { get; }
    public bool WaitStarted(TimeSpan timeout);  public bool WaitFinished(TimeSpan timeout);
}
public sealed class JobTable
{
    public JobTable(TimeSpan retention);
    public Job Create(string op, Func<IProgress<(int, string)>, CancellationToken, JsonNode> work);
    public Job? Find(string id);
    public void MarkStarted(Job job);  public void MarkDone(Job job, JsonNode? result, ErrorInfo? error);
}

namespace Rift.Core.Lease;
public sealed record LeaseHolder(string ClientId, string Name, string Version, DateTimeOffset Since);
public sealed class LeaseManager
{
    public LeaseManager(TimeSpan duration, Func<DateTimeOffset> clock);
    public LeaseHolder? Holder { get; }
    public LeaseResult Acquire(LeaseHolder candidate);     // Granted(until) | Held(holder)
    public bool Renew(string clientId);
    public void Revoke();
    public event Action<LeaseHolder>? Granted;             // → card "Assistant connected"
}

namespace Rift.Core.Config;
public sealed record RiftConfig(bool ActivityCard, IReadOnlyList<string> SandboxMarkers, IReadOnlyList<string> ReferenceNames,
    IReadOnlyList<string> AgentPatterns, int StartTimeoutS)
{
    public static RiftConfig Default { get; }
    public static RiftConfig Load(string path);          // default values if absent or invalid, logged
    public void Save(string path);
}

namespace Rift.Core.Journal;
public static class Redactor { public static string Redact(string text, string userName, string machineName, string? documentFolder); }
public sealed class RunJournal
{
    public RunJournal(string runsDir, Redactor-like context, TimeSpan retention);
    public string Begin(string runId, string op, string? script, JsonNode request);
    public void End(string runId, JsonNode response);
    public int Purge();
}
```

### Scripting

```csharp
namespace Rift.Scripting;
public interface IResultCollector { void Dump(string name, object value); IReadOnlyDictionary<string, JsonNode?> Documents { get; } }
public sealed class MemoryResultCollector : IResultCollector { }
public sealed record ScriptContext(object UiApp, object App, object? UiDoc, object? Doc, JsonNode Inputs,
    Action<int, string> ReportProgress, TextWriter Stdout, TextWriter Stderr,
    IReadOnlyDictionary<string, object> Extras, IResultCollector? Collector);     // M: + Extras, + Collector

namespace Rift.Scripting.Python;
public static class ExceptNarrower { public static string Narrow(string source); }   // AST; replaces IronPythonEngine.NarrowBareExcept
public sealed class BoundedWriter : TextWriter { public BoundedWriter(int maxBytes); public bool Truncated { get; } }
public sealed class TimeoutUnavailableException : InvalidOperationException { }   // thrown by IronPythonEngine.Run if the trace hook is dead; RunQueryOp translates it into TIMEOUT_UNAVAILABLE
public static class ImportGuard
{
    public static IReadOnlyCollection<string> RefusedModules { get; }   // clr, ctypes, _ctypes, subprocess, socket, _socket, multiprocessing, shutil, winreg, msvcrt, urllib, http, ftplib, smtplib
    public static void Install(ScriptScope scope, ScriptEngine engine, Action<string> onRefused);
}
```

### Revit

```csharp
namespace Rift.Revit;
public sealed class Host
{
    public void Start(UIControlledApplication app);  public void Stop();
    public string Status();  public void SetActivityCard(bool enabled);  public string ProbePython(object uiapp);
}

namespace Rift.Revit.Dispatch;
internal sealed class RevitDispatcher : IExternalEventHandler, IJobRunner
{
    public RevitDispatcher(JobTable jobs, int generation, BusyProbe busy, ActivityCard? card, FileLog log);
    public void Create();                                  // ExternalEvent.Create — API context (Host.Start)
    public void Enqueue(Job job);                          // Raise; Denied → LISTENER_DEAD
    public void EnqueueUi(Action uiAction);                // "connected" card from the pipe thread
    public void Execute(UIApplication app);                // never lets an exception out
    public string GetName();
}
internal sealed class BusyProbe { public string? Reason(IntPtr revitMainWindow); }

namespace Rift.Revit.Guard;
internal enum DocumentClass { Sandbox, Reference, Unsaved, Unmarked }
internal static class DocumentClassifier { public static DocumentClass Classify(Document doc, RiftConfig cfg); }
internal sealed class ReadGuard : IDisposable
{
    public ReadGuard(UIApplication app, FileLog log);
    public void Arm();                                     // groups + subscriptions (in Execute)
    public GuardReport Disarm();                           // unsubscribes, THEN RollBack of all groups
    public bool WriteDetected { get; }
    public IReadOnlyList<string> Blocked { get; }          // save/export/close cancelled, named
}
internal sealed record GuardReport(bool WriteDetected, int Transactions, IReadOnlyList<string> Blocked, IReadOnlyList<string> GroupsRolledBack);

namespace Rift.Revit.Ops;
internal sealed class ContextOp : IOperationHandler { }    // Op = "context", NeedsApiThread = true
internal sealed class CompileOp : IOperationHandler { }    // "compile", false
internal sealed class RunQueryOp : IOperationHandler        // "run", true; refuses mode != query
{
    public RunQueryOp(IScriptEngine engine, bool timeoutAvailable, ReadGuardFactory guards, RunJournal journal, RiftConfig cfg, FileLog log);
}
internal sealed class AuditOp : IOperationHandler { public AuditOp(PresetCatalog presets, RunQueryOp runner); }  // "tool", true
internal sealed class LeaseOp : IOperationHandler { }      // "lease", false
internal sealed class JobOp : IOperationHandler { }        // "job", false
internal sealed class HealthOp : IOperationHandler { }     // "health", false (unsigned: short-circuit in PipeListener)

namespace Rift.Revit.Presets;
internal sealed record Preset(string Name, string ResourceName, string OutputDocument);
internal sealed class PresetCatalog
{
    public IReadOnlyList<Preset> All { get; }               // p1..p5 then merge
    public Preset? Find(string name);
    public string Source(Preset preset);
}

namespace Rift.Revit.Serialization;
internal static class RevitJson { public static JsonNode? ToJson(object? value, int depth = 0); public static string Sanitize(string s); }

namespace Rift.Revit.Ui;
internal sealed class ActivityCard : IDisposable
{
    public ActivityCard(IntPtr revitMainWindow, FileLog log);   // UI thread
    public bool Enabled { get; set; }
    public void ShowConnected(string clientName);
    public void ShowResult(string toolName, string outcome, string? errorCode, string? message);
    public void Hide();
}
```

### Server (Python)

```python
# discovery.py
@dataclass(frozen=True) class Instance: pid: int; process_start_utc: datetime; pipe: str; revit_version: str; build: str; engine: str; addin_version: str; generation: int; protocol: str; capabilities: tuple[str, ...]; key_path: Path
def list_instances(root: Path | None = None) -> list[Instance]: ...
def verify_alive(inst: Instance) -> bool: ...            # psutil: pid + create_time ±2 s
def choose_target(instances: list[Instance], pid: int | None) -> Instance: ...   # NO_TARGET / AMBIGUOUS_TARGET
def read_secret(inst: Instance) -> bytes: ...

# errors.py
class RiftError(Exception): code: str; message: str; details: dict | None
SERVER_CODES = ("NO_TARGET", "AMBIGUOUS_TARGET", "TARGET_CHANGED", "TARGET_LOST", "TARGET_BUSY", "TARGET_INTERRUPTED", "READ_ONLY_MODE", "LINT_ERROR")

# client.py
class RevitClient:
    def __init__(self, instance: Instance, secret: bytes, client_name: str, client_version: str, *, call_fn=pipe.call) -> None: ...
    async def ensure_lease(self) -> dict: ...
    async def call(self, op: str, args: dict | None = None, *, timeout_s: int = 60, expected_document: dict | None = None) -> dict: ...
    async def wait_job(self, job_id: str, timeout_s: int) -> dict: ...
    @property def holder(self) -> dict | None: ...

# registry.py
Risk = Literal["auto", "ask", "never_auto"]
@dataclass(frozen=True) class ToolSpec: name: str; risk: Risk; read_only: bool; description: str; input_model: type[BaseModel]; remote_op: str
TOOLS: tuple[ToolSpec, ...]
def permissions(fmt: Literal["claude"]) -> str: ...
def schemas() -> dict: ...
FIXED_READ_OPS = frozenset({"context", "tool:audit.p1", ..., "tool:audit.all"})   # ADR-012: only scope allowed for risk="auto"

# tools/context.py
class GetContextInput(BaseModel): pid: int | None = None
async def get_context(client: RevitClient, args: GetContextInput) -> dict: ...
# tools/run_query.py
class RunQueryInput(BaseModel): script: str; title: str = "query"; inputs: dict = {}; timeout_s: int = 60; expected_document: str | None = None
async def run_query(client: RevitClient, args: RunQueryInput) -> dict: ...     # compile then run
# tools/audit.py
class AuditTemplateInput(BaseModel): preset: Literal["all", "p1", "p2", "p3", "p4", "p5", "p6"] = "all"; write_to: str | None = None; timeout_s: int = 300
async def audit_template(client: RevitClient, args: AuditTemplateInput) -> dict: ...

# server.py
def build_server(client_factory: Callable[[], RevitClient]) -> FastMCP: ...
def main_serve() -> int: ...
# install.py
def install_claude(scope: str = "user", *, run=subprocess.run) -> InstallReport: ...   # InstallReport(command, ok, stdout, hint)
```

## Call stack

**Startup**: `App.OnStartup` → `Host.Start` → `RiftConfig.Load` → `FileLog` → `IronPythonEngine` + `CountTraceEvents` (0 → `timeoutAvailable=false`) → `SecretStore` → `DiscoveryFile.PurgeDeadPids`/`Write` → `ActivityCard` (UI thread, hidden) → `RevitDispatcher.Create` → `RequestRouter(handlers…)` → `PipeListener.Start`.

**`get_context`**: `server.get_context` → `RevitClient.ensure_lease` → `pipe.call(lease)` → `PipeListener` (auth) → `RequestRouter.Handle` → `LeaseOp` → `LeaseManager.Acquire` → `Granted` → `RevitDispatcher.EnqueueUi(card.ShowConnected)`; then `pipe.call(context)` → `RequestRouter.Handle` → `JobTable.Create` → `RevitDispatcher.Enqueue` (`Raise`) → `Job.WaitStarted(30 s)` (failure → `BusyProbe.Reason` → `REVIT_BUSY`) → `Execute` → `ContextOp.Execute` → `DocumentClassifier`, `Coexistence`, `RevitJson` → `JobTable.MarkDone` → `card.ShowResult` → `Job.WaitFinished(timeout_s)` → `ResponseEnvelope` → `pipe` (proof) → `RevitClient` (checks the proof, renews the lease) → typed result.

**`run_query`**: `server.run_query` → `pipe.call(compile)` → `CompileOp` (pipe thread, `engine.Compile`); error → `SCRIPT_ERROR {line}` without execution → otherwise `pipe.call(run)` → job → `Execute` → `RunQueryOp.Execute`: `timeoutAvailable`? otherwise `TIMEOUT_UNAVAILABLE` → `RunJournal.Begin` → `ReadGuard.Arm` → `ImportGuard.Install` → `engine.Run` → `ReadGuard.Disarm` (rollback) → `outcome` (`WriteDetected` → `rolled_back/WRITE_IN_QUERY`) → `RevitJson` → `RunJournal.End` → `card.ShowResult`. `timeout_s` exceeded on the pipe side → `status: accepted {job_id}` → `RevitClient.wait_job` → `JobOp`.

**`audit_template all`**: same as `run` with `AuditOp.Execute` → for each `Preset`: `report_progress`, `engine.Run(source, ctx with MemoryResultCollector)`; the merge reads `collector.Documents` instead of files → `{documents: {"01_…": …, "00_TOUT": …}}` → server: `write_to` → files.

**Refusal**: frame without a valid `mac` → `RequestAuthenticator.Verify ≠ Ok` → `UNAUTHORIZED`, disconnection, failure counter; second client → `LeaseOp` → `Held` → `LEASE_HELD {holder}` → `card.ShowResult("lease", "refused", "LEASE_HELD")`.

## Test plan

Each line: **assertion** — test — why it fails on the M0 code.

### xUnit (`Rift.Tests`, without Revit)

1. **A second creator of the same pipe name is refused and the first one keeps serving** — `PipeListenerTests.Single_instance_name_is_held` — no listener exists.
2. **An unsigned frame receives `UNAUTHORIZED` and the connection is closed; a `health` frame receives `{v, pid}` without proof** — `PipeListenerTests.Unsigned_request_is_refused_health_is_answered` — same.
3. **A nonce replayed within the window is refused, a `ts` outside ±120 s is refused, a correct `mac` with the body changed by one byte is refused** — `RequestAuthenticatorTests` (injected clock) — no authenticator.
4. **Ten consecutive failures rotate the secret and increment `generation`; a success resets the counter to zero** — `RequestAuthenticatorTests.Ten_failures_rotate` — same.
5. **`DiscoveryFile.Write` is atomic (never an observable partial file) and `PurgeDeadPids` deletes dead pids only** — `DiscoveryFileTests` — no discovery.
6. **`JobTable`: `WaitStarted` returns `false` after the delay if nobody starts; a finished job can be found until the retention, then `null`** — `JobTableTests` — no table.
7. **`LeaseManager`: second candidate → `Held` with the first holder; renewal extends; after expiry a new candidate obtains the lease; `Granted` is raised once** — `LeaseManagerTests` — no lease.
8. **`RequestRouter`: `v: "2.0"` → `PROTOCOL_MISMATCH`; unknown `op` → error; `NeedsApiThread=false` does not call `IJobRunner`; `timeout_s` exceeded → `accepted` + a `job_id` that can be found** — `RequestRouterTests` (fake synchronous/slow `IJobRunner`) — no router.
9. **`ImportGuard`: `import clr` raises `ImportError` in the script and is reported; `import json` passes** — `ImportGuardTests` — M0 proves that `import clr` **succeeds** (P-D4).
10. **`MemoryResultCollector`: `dump('01_x', {...})` from Python ends up in `Documents["01_x"]` as JSON; a second `dump` of the same name replaces** — `ResultCollectorTests` — no collector.
11. **The six presets compile under IronPython 3.4 and only import `json`, `datetime`** — `PresetCatalogTests.All_presets_compile` — the resources do not exist.
12. **`RiftConfig.Load` on an absent or invalid file returns `Default` and does not throw** — `ConfigTests` — no config.
13. **`Redactor` replaces the user name, the machine name and the document folder, and leaves the rest intact** — `RedactorTests` — no redaction.
14. **`ErrorCodes` contains the three new codes and `PROTOCOL.md` cites them** — `ProtocolDocTests` (reads the file) — codes absent.
15. **`Rift.Revit` is referenced neither by Core nor by Scripting; no assembly references `pyRevit`** — existing `ArchitectureTests`, extended to `IResultCollector` — already passes for the old types; the new line fails as long as the type does not exist.
15a. **`Run` throws `TimeoutUnavailableException` when the trace hook delivers no event (engine built with a neutralised fake `SetTrace`) and executes nothing** — `IronPythonEngineTests.Run_is_refused_without_a_live_trace_hook` — M0 executes anyway (the guard only exists at prototype level).
15b. **`except KeyboardInterrupt:`, `except (ValueError, BaseException):` and `except BaseException as e:` are rewritten; `except (ValueError, TypeError):` is not; line numbers are preserved; the deadline cuts a loop under each of the forms** — `ExceptNarrowerTests` — `NarrowBareExcept` handles neither `KeyboardInterrupt` nor tuples.
15c. **A script that writes 2 MiB to stdout returns 1 MiB and `stdout_truncated: true`; an 800 KiB `result` comes back as `result_ref` + `preview`, not inline** — `BoundedWriterTests`, `RunQueryOpTests` (Core side, through the router and a fake engine) — outputs unbounded today.
15d. **`addin/dist/2026/rift/SHA256SUMS.txt` exists after `Stage` and covers each file of the folder** — CI step `verify staged hashes` (PowerShell) — `Stage` does not produce the file.

### pytest (`server/tests`)

16. **`list_instances` ignores a malformed JSON, `verify_alive` returns `false` for a pid reused with another creation date, `choose_target` raises `AMBIGUOUS_TARGET` with two instances and no `pid`** — `test_discovery.py` (psutil stubbed) — module absent.
17. **The registry refuses `risk="auto"` to any tool whose `remote_op` is not in `FIXED_READ_OPS`; `run_query` is `ask` and never `readOnlyHint`; `permissions --format claude` lists exactly the `auto` tools** — `test_registry.py` — registry absent, `permissions --check` is vacuous today.
18. **`RevitClient.call` takes the lease on the first call, turns `TARGET_BUSY`/`TARGET_CHANGED` from the transport into `RiftError`, checks the proof, and switches to `wait_job` when the response is `accepted`** — `test_client.py` (`call_fn` stubbed) — client absent.
19. **`run_query` does not send `run` when `compile` fails and returns the line; `audit_template(write_to=…)` writes `00_TOUT.json` + `0N_*.json` under `<write_to>/<title>/` and nothing without `write_to`** — `test_tools.py` — tools absent.
20. **`install_claude` builds `claude mcp add --scope user rift -- rift-mcp serve`, touches no file, and returns a readable `hint` when `claude` cannot be found** — `test_install.py` (`run` stubbed) — `install` prints "not implemented".

### CI integration (`tests/integration/test_pipehost.py`, Windows)

21. **The real CPython client against the real `PipeListener` (PipeHost): `health` → pid; `lease` → granted; `context` → canned response with verified proof; `lease` from a second `client_id` → `LEASE_HELD`; frame with a bad mac → `UNAUTHORIZED`; body of 1,048,577 bytes → closure** — PipeHost is a stub that serves nothing.

### Acceptance in Revit (manual, recorded in `00-status.md`, `SANDBOX` copy)

22. **Card**: visible on connection; `LEASE_HELD`, `UNAUTHORIZED` (amended on 2026-10-13: card shown, at most one every 2 s, in line with ADR-023; nothing is executed), `WRITE_IN_QUERY`, `REVIT_BUSY` show the code received by the assistant; disappears by itself after success; never takes focus; does not appear above a modal dialog box.
23. **Criterion 3**: after a `run_query` that attempts `Transaction.Commit`, empty Undo stack, `IsModified` unchanged, file size and date unchanged.
24. **Criterion 1**: `audit_template all` then `write_to`, `p8` then `p9` against the extraction of the old chain on the same document → empty comparison, status `=` on each line.
25. **Criterion 5**: duration of `audit_template all` ≤ sum of the six calls of the old chain, same machine, same document.

## Least certain decisions

1. **WPF from the isolated context, built in code.** Uncertainty: `PresentationFramework` loads in the default context, but a `Window` created from an assembly of the `rift` context may run into resource resolutions by name (themes, implicit `ResourceDictionary`). Check: slice 1 (tracer bullet) creates and shows the card in Revit before any other UI work; fallback: `System.Windows.Forms` (also in `WindowsDesktop.App`) or a bar in the ribbon.
2. **`ExternalEvent.Raise` from the pipe thread and `Execute` in the isolated context.** Never exercised (open point of ADR-021). Check: slice 1; fallback: `Idling` with a queue, less responsive.
3. **The read guard through a `TransactionGroup` on each open modifiable document**: a document may refuse `Start()` (linked, detached, workshared locked) → `guard="watch"` (ADR-007) and detection relies on `DocumentChanged` alone. Check: benchmark scenario 7 with two documents; manual test with a linked document.
4. **Python 2 → 3 port of the presets without altering the values**: `str(x.Value)` on a 64-bit `ElementId`, `"%d"` on `long` values, lazy `dict.items()`, `sorted` with `None`. Check: criterion 1 (empty comparison); as long as it is not empty, no other slice moves forward.
5. **`anyio.to_thread` around the synchronous client**: a blocked call (Revit frozen, no response) holds the thread until a socket timeout that does not exist on a pipe. Check: `test_client` with a `call_fn` that sleeps; mitigation: `timeout_s + 5 s` with `CancelIoEx` through ctypes or closing the handle from the loop.
6. **`claude mcp add` as the only installation path**: the CLI may be absent (Claude Desktop only). Check: `test_install`; the fallback message gives the command and the JSON block to paste, without writing it.
7. **Trace self-test at 0 → `TIMEOUT_UNAVAILABLE` for every `run`**: too strict if the hook only fires after `SetTrace` (P-D4 "late compile" variant). Check: the test counts both variants; `run` switches to late compilation if only the second one works. Since ADR-026 §7 the invariant lives in `Rift.Scripting` (the engine refuses by itself), the operation only translates the exception into a code.
8. **Rewriting of `except` through IronPython's AST**: the `IronPython.Compiler` API is not public in the same way as `Microsoft.Scripting.Hosting`; if it is too unstable, fallback to a home-made tokenizer limited to `except` lines (same coverage, same tests 15b).
