# Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
"""Command-line entry point (ADR-013, M1 tranche 6).

- ``serve`` — the MCP server over stdio (what the MCP client launches); ``--profile`` starts with
  a named surface (read, document, model, mep, structure, autocad) instead of every tool.
- ``install claude [--scope user|local|project] [--print]`` — register the server through
  ``claude mcp add``; prints the command and the config block for other clients.
  ``--with-permissions --profile ask|loki|session`` also merges the permission rules.
- ``tools``, ``permissions``, ``schemas`` — listings generated from the registry: the tool
  table in ``docs/TOOLS.md`` and ``docs/pamphlet/tools.json``, the Claude Code permission rules
  (``docs/pamphlet/permissions.claude.json``), the input schemas of the shipped tools
  (``docs/pamphlet/schemas.json``). Each takes ``--check`` (CI) and ``--write``.
  ``tools --weight [--format md|json]`` prints what the tool list costs a client, in bytes.
- ``doctor`` — which Revit instance the server would talk to, and why the others are ignored.
- ``selftest [--write] [--keep]`` — acceptance checks against the open Revit (reads; write
  tools as dry runs on a SANDBOX copy with ``--write``; one kept change with ``--keep``).
  ``selftest --tools [--only a,b]`` (M8): every typed tool once, writes as dry runs, SANDBOX
  copy only; per tool ok / refused / failed / skipped (``selftest_tools.py``).
- ``purge [--days N]`` — delete run journals older than N days (default: every journal).
- ``export-logs [--days N] [--out DIR]`` — the logs and journals of the last N days (default 7),
  redacted, in one zip to send for support (``support.py``).
- ``share [--dir DIR] [--label NAME] [--off] [--push]`` — the field share (ADR-047): the server
  pushes the new journals of this machine to a shared folder by itself (``share.py``).
- ``field-report --from DIR [--days N] [--out FILE]`` — the runs of every machine of a shared
  folder, grouped by outcome, reason, error and Revit failure (``field.py``).
- ``default-mode [loki|heimdall|ask]`` — the working mode a session starts in (ADR-054), kept in
  the add-in's ``config.json``; no argument shows it (``mode.py``).
- ``pause`` / ``resume`` — commanded from the Revit ribbon (ADR-029), not from here.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

from . import PROTOCOL_VERSION, __version__

NOT_FROM_CLI = (
    "{name}: the server is paused and resumed from the RIFT panel of the Revit ribbon "
    "(ADR-029); nothing to do from the command line"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rift-mcp")
    parser.add_argument(
        "--version",
        action="version",
        version=f"rift-mcp {__version__} (protocol {PROTOCOL_VERSION})",
    )
    sub = parser.add_subparsers(dest="command")

    serve = sub.add_parser("serve", help="run the MCP server over stdio")
    serve.add_argument(
        "--toolsets",
        help="comma-separated toolsets to serve (default: all); session, code, safety, history "
        "and documents are always served",
    )
    serve.add_argument(
        "--toolsets-on-demand",
        dest="toolsets_on_demand",
        action="store_true",
        help="start with the core toolsets only; the assistant lists the others (list_toolsets) "
        "and switches them on (enable_toolsets) during the session",
    )
    serve.add_argument(
        "--profile",
        default=None,
        metavar="NAME",
        help="a named surface instead of toolset names: read (read-only tools only), document, "
        "model, mep, structure or autocad (the core and the toolsets of that work); default: "
        "every tool",
    )

    install = sub.add_parser("install", help="register the server in an MCP client")
    install.add_argument("target", nargs="?", default="claude", choices=("claude",))
    install.add_argument("--scope", default="user", choices=("user", "local", "project"))
    install.add_argument(
        "--print", dest="print_only", action="store_true", help="print the command, do not run it"
    )
    install.add_argument(
        "--with-permissions",
        action="store_true",
        help="also merge the permission rules into the Claude Code settings of the same scope",
    )
    install.add_argument(
        "--permission-profile",
        "--profile",
        dest="permission_profile",
        default=None,
        choices=("ask", "loki", "session"),
        help="with --with-permissions. ask (default): scripts and writes asked in Claude Code; "
        "loki: only deleting, purging, closing, synchronising and worksharing asked; session: "
        "nothing asked in Claude Code, the working mode governs changes",
    )

    listings: dict[str, argparse.ArgumentParser] = {}
    for name, help_text in (
        ("tools", "the tool catalogue (docs/TOOLS.md table, docs/pamphlet/tools.json)"),
        ("permissions", "Claude Code permission rules of the shipped tools"),
        ("schemas", "input schemas of the shipped tools"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--format", choices=("json", "md", "claude"), default=None)
        p.add_argument("--check", action="store_true", help="fail when the committed file is stale")
        p.add_argument("--write", action="store_true", help="update the committed file in place")
        listings[name] = p
    listings["tools"].add_argument(
        "--weight",
        action="store_true",
        help="print what the tool list costs a client: bytes per toolset, for the core of "
        "--toolsets-on-demand and in total, as tools/list sends them (--format md or json)",
    )
    listings["permissions"].add_argument(
        "--install",
        action="store_true",
        help="merge the rules into a Claude Code settings file (backup first, other rules kept)",
    )
    listings["permissions"].add_argument(
        "--scope",
        default="user",
        choices=("user", "project", "local"),
        help="user: ~/.claude/settings.json; project: .claude/settings.json; "
        "local: .claude/settings.local.json",
    )
    listings["permissions"].add_argument(
        "--profile",
        default="ask",
        choices=("ask", "loki", "session"),
        help="ask (default): reads allowed, scripts and writes asked first; loki: everything "
        "allowed but deleting, purging, closing, synchronising and worksharing; session: every "
        "RIFT tool allowed, changes governed by the working mode (ADR-037); printed, or merged "
        "with --install (--check and --write cover the generated file: the ask profile)",
    )

    sub.add_parser("doctor", help="list the Revit instances seen and the one that would be used")

    selftest = sub.add_parser("selftest", help="acceptance checks against the open Revit")
    selftest.add_argument("--write", action="store_true", help="also dry-run write tools (SANDBOX)")
    selftest.add_argument("--keep", action="store_true", help="keep one change (one undo entry)")
    selftest.add_argument(
        "--tools",
        action="store_true",
        help="play every typed tool once, writes as dry runs (SANDBOX copy only; keeps nothing)",
    )
    selftest.add_argument(
        "--only", default=None, help="with --tools: only these tools (comma-separated)"
    )
    selftest.add_argument("--pid", type=int, default=None)

    purge = sub.add_parser("purge", help="delete run journals under the data folder")
    purge.add_argument("--days", type=int, default=0, help="keep journals younger than N days")

    export = sub.add_parser(
        "export-logs",
        help="zip the RIFT logs and journals of this machine (redacted) to send for support",
    )
    export.add_argument("--days", type=int, default=7, help="the last N days (default 7)")
    export.add_argument(
        "--out", default=None, help="absolute folder of the zip (default: the Desktop)"
    )

    share = sub.add_parser(
        "share",
        help="push this machine's journals to a shared folder, by itself (ADR-047); "
        "no option: show the settings",
    )
    share.add_argument("--dir", default=None, help="absolute shared folder (it must exist)")
    share.add_argument("--label", default=None, help="name of this machine in the share")
    share.add_argument(
        "--off",
        action="store_true",
        help="stop pushing from this machine, RIFT_SHARE_DIR included, until --dir",
    )
    share.add_argument("--push", action="store_true", help="push what changed now")

    field_report = sub.add_parser(
        "field-report", help="group the runs of every machine of a shared folder (ADR-047)"
    )
    field_report.add_argument("--from", dest="source", required=True, help="the shared folder")
    field_report.add_argument("--days", type=int, default=7, help="the last N days (default 7)")
    field_report.add_argument(
        "--out", default=None, help="absolute .json or .md file (default: JSON on stdout)"
    )

    default_mode = sub.add_parser(
        "default-mode",
        help="the working mode a session starts in (ADR-054); no argument: show it",
    )
    default_mode.add_argument(
        "mode",
        nargs="?",
        choices=["loki", "heimdall", "ask"],
        default=None,
        help="loki (default), heimdall, or ask: no mode until the user chooses",
    )

    sub.add_parser("pause")
    sub.add_parser("resume")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 0
    if args.command == "serve":
        from .server import main_serve

        wanted = {t.strip() for t in (args.toolsets or "").split(",") if t.strip()}
        if args.profile is None:
            return main_serve(frozenset(wanted) or None, args.toolsets_on_demand)
        refusal = serve_profile_refusal(args.profile, args.toolsets_on_demand)
        if refusal:
            print(f"serve: {refusal}", file=sys.stderr)
            return 2
        return main_serve(frozenset(wanted) or None, False, profile=args.profile.strip().lower())
    if args.command == "install":
        if args.permission_profile and not args.with_permissions:
            print("install: --profile has no effect without --with-permissions", file=sys.stderr)
        return install_command(
            args.scope,
            print_only=args.print_only,
            with_permissions=args.with_permissions,
            profile=args.permission_profile or "ask",
        )
    if args.command == "tools":
        if args.weight:
            if args.check or args.write:
                print("tools --weight only prints: no --check or --write", file=sys.stderr)
                return 2
            return weight_command(args.format or "md")
        return listing_command("tools", args.format or "md", check=args.check, write=args.write)
    if args.command == "permissions":
        fmt = args.format or "claude"
        if fmt != "claude":
            print("permissions: only --format claude is supported", file=sys.stderr)
            return 2
        if args.install:
            return permissions_install(args.scope, args.profile)
        if args.profile != "ask" and not (args.check or args.write):
            return permissions_print(args.profile)
        return listing_command("permissions", fmt, check=args.check, write=args.write)
    if args.command == "schemas":
        return listing_command("schemas", args.format or "json", check=args.check, write=args.write)
    if args.command == "doctor":
        return doctor()
    if args.command == "selftest":
        if args.tools and (args.write or args.keep):
            print("--tools plays every write as a dry run: no --write or --keep", file=sys.stderr)
            return 2
        only = [t.strip() for t in (args.only or "").split(",") if t.strip()] or None
        return selftest_command(
            write=args.write, keep=args.keep, pid=args.pid, tools=args.tools, only=only
        )
    if args.command == "purge":
        return purge(args.days)
    if args.command == "export-logs":
        return export_logs_command(args.days, args.out)
    if args.command == "share":
        return share_command(args.dir, args.label, off=args.off, push_now=args.push)
    if args.command == "field-report":
        return field_report_command(args.source, args.days, args.out)
    if args.command == "default-mode":
        return default_mode_command(args.mode)
    print(NOT_FROM_CLI.format(name=args.command), file=sys.stderr)
    return 2


def default_mode_command(mode: str | None) -> int:
    """Shows or writes ``default_mode`` in the add-in's ``config.json`` (ADR-054). Revit is not
    called: the add-in reads the key at its next start, the server at its next start."""
    from . import mode as _mode
    from .errors import RiftError

    if mode is None:
        print(f"default_mode: {_mode.default_mode() or _mode.ASK}")
        return 0
    try:
        path = _mode.set_default_mode(mode)
    except (RiftError, OSError) as exc:
        print(f"default-mode: {exc}", file=sys.stderr)
        return 1
    print(f"default_mode: {mode} ({path}); in force at the next start of Revit and of the server")
    return 0


def install_command(
    scope: str, *, print_only: bool, with_permissions: bool = False, profile: str = "ask"
) -> int:
    from .install import install_claude, render

    report = install_claude(scope, print_only=print_only)
    sys.stdout.write(render(report))
    if not report.ok:
        return 1
    if with_permissions and not print_only:
        # `claude mcp add` scopes map to the settings files:
        # user → ~/.claude, local and project → .claude/.
        return permissions_install(scope, profile)
    return 0


def permission_rules() -> dict[str, list[str]]:
    from .catalog import render_permissions_claude, to_document

    rules: dict[str, list[str]] = json.loads(render_permissions_claude(to_document()))[
        "permissions"
    ]
    return rules


def serve_profile_refusal(profile: str, on_demand: bool) -> str | None:
    """Why ``serve --profile`` cannot start, or None: an unknown name is answered with the list
    of profiles, and a profile is a start-up surface of its own, not the core only."""
    from .domains._know_toolsets import SERVE_PROFILES

    if profile.strip().lower() not in SERVE_PROFILES:
        return f"unknown profile {profile!r} (profiles: {', '.join(sorted(SERVE_PROFILES))})"
    if on_demand:
        return "--profile and --toolsets-on-demand both choose the first tool list: pick one"
    return None


def permissions_print(profile: str) -> int:
    """Prints the rules of a profile other than ``ask`` (the generated file is the ask profile)."""
    from .registry import RegistryError
    from .settings import profile_rules

    try:
        rules = profile_rules(permission_rules(), profile)
    except RegistryError as exc:
        print(f"registry: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(json.dumps({"permissions": rules}, indent=2) + "\n")
    return 0


def permissions_install(scope: str, profile: str = "ask") -> int:
    """Merges the generated rules of ``profile`` into the Claude Code settings of ``scope``.

    A backup is written first and the file is replaced atomically."""
    from .settings import install, profile_rules, settings_path

    path = settings_path(scope)
    try:
        report = install(path, profile_rules(permission_rules(), profile))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"permissions not installed: {path}: {exc}", file=sys.stderr)
        return 1
    out = report.to_dict()
    out["result"] = "updated" if report.written else "already up to date"
    out["profile"] = profile
    print(json.dumps(out, indent=2))
    return 0


def listing_command(kind: str, fmt: str, *, check: bool, write: bool) -> int:
    from . import catalog
    from .registry import RegistryError

    try:
        if check:
            stale = catalog.check(kind)
            for item in stale:
                print(f"stale: {item}", file=sys.stderr)
            return 1 if stale else 0
        if write:
            print(f"written: {catalog.write(kind, fmt)}")
            return 0
        sys.stdout.write(catalog.render(kind, fmt))
    except RegistryError as exc:
        print(f"registry: {exc}", file=sys.stderr)
        return 1
    return 0


def weight_command(fmt: str) -> int:
    """Prints the weight of the tool list (``catalog.weight``); Revit is not called."""
    from . import catalog
    from .registry import RegistryError

    if fmt not in ("md", "json"):
        print("tools --weight: --format md or json", file=sys.stderr)
        return 2
    try:
        doc = catalog.weight()
    except RegistryError as exc:
        print(f"registry: {exc}", file=sys.stderr)
        return 1
    render = catalog.render_weight_json if fmt == "json" else catalog.render_weight_markdown
    sys.stdout.write(render(doc))
    return 0


def selftest_command(
    *,
    write: bool,
    keep: bool,
    pid: int | None,
    tools: bool = False,
    only: list[str] | None = None,
) -> int:
    """Runs the acceptance checks against the live Revit and prints the report (JSON); with
    ``tools``, every typed tool once on a SANDBOX copy (writes as dry runs, M8)."""
    import anyio

    from .errors import RiftError
    from .selftest import selftest
    from .selftest_tools import selftest_tools
    from .server import default_client_factory

    try:
        client = default_client_factory(pid)
    except RiftError as exc:
        print(json.dumps({"error": exc.to_dict()}, indent=2))
        return 1
    client.client_name = "rift-selftest"
    try:
        if tools:
            report = anyio.run(lambda: selftest_tools(client, only=only))
        else:
            report = anyio.run(lambda: selftest(client, write=write, keep=keep))
    finally:
        # ADR-004: the MCP session that comes next gets Revit at once.
        client.release_lease_sync()
    print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    return 1 if report.failed else 0


def doctor() -> int:
    """Lists the discovery files, probes each pipe with an unsigned health frame (no secret
    involved) and says which instance ``get_context`` would use — or why none."""
    from .discovery import choose_target, instances_dir, list_instances, verify_alive
    from .errors import RiftError
    from .transport import pipe

    report: dict[str, object] = {
        "server": {"version": __version__, "protocol": PROTOCOL_VERSION},
        "instances_dir": str(instances_dir()),
        "instances": [],
    }
    instances = list_instances()
    entries: list[dict[str, object]] = []
    live = []
    for inst in instances:
        alive = verify_alive(inst)
        entry: dict[str, object] = {
            "pid": inst.pid,
            "pipe": inst.pipe,
            "revit": inst.revit_version,
            "build": inst.build,
            "addin": inst.addin_version,
            "protocol": inst.protocol,
            "generation": inst.generation,
            "capabilities": list(inst.capabilities),
            # pid alive and created when the discovery file says (a reused pid is not a target)
            "alive": alive,
        }
        problems: list[str] = []
        if not alive:
            problems.append("process gone or not the one that wrote the record (stale file)")
        if inst.protocol.split(".")[0] != PROTOCOL_VERSION.split(".")[0]:
            problems.append(f"protocol {inst.protocol} differs from {PROTOCOL_VERSION}")
        if not inst.key_path.is_file():
            problems.append("secret file missing")
        try:
            health = pipe.health(inst.pipe)
            entry["health"] = health.body
            entry["pipe_pid_matches"] = health.server_pid == inst.pid
            if health.server_pid != inst.pid:
                problems.append("the pipe is served by another process")
        except OSError as exc:
            entry["health_error"] = str(exc)
            problems.append("pipe unreachable")
        entry["problems"] = problems
        entries.append(entry)
        if alive and not problems:
            live.append(inst)
    report["instances"] = entries
    try:
        report["target"] = {"pid": choose_target(live).pid, "reason": "the only live instance"}
    except RiftError as exc:
        report["target"] = None
        report["error"] = exc.to_dict()
        if exc.code == "NO_TARGET" and not instances:
            report["hint"] = (
                "no discovery file: is Revit running with the RIFT add-in installed "
                "(install.ps1) and loaded (NORN tab, RIFT panel)?"
            )
    claude = shutil.which("claude")
    report["claude_cli"] = claude or "not on PATH (rift-mcp install claude --print)"
    # Whether code and writes ask before running in this user's Claude Code settings
    # (P1 of the 2026-10-16 benchmark, ADR-030 §3).
    from .settings import SCOPES as SETTINGS_SCOPES
    from .settings import audit, settings_path

    report["permissions"] = audit([settings_path(s) for s in SETTINGS_SCOPES])
    print(json.dumps(report, indent=2))
    return 0 if report["target"] else 1


def purge(days: int) -> int:
    """Deletes ``runs/<folder>`` journals under the data folder older than ``days`` days."""
    from .discovery import data_root

    runs = data_root() / "runs"
    if not runs.is_dir():
        print(f"nothing to purge under {runs}")
        return 0
    cutoff = time.time() - days * 86400
    deleted = 0
    for folder in sorted(runs.iterdir()):
        if not folder.is_dir():
            continue
        try:
            if folder.stat().st_mtime <= cutoff:
                shutil.rmtree(folder)
                deleted += 1
        except OSError as exc:
            print(f"skipped {folder.name}: {exc}", file=sys.stderr)
    index = runs / "runs-index.jsonl"
    if days == 0 and index.is_file():
        Path(index).unlink(missing_ok=True)
    print(f"purged {deleted} run folder(s) under {runs}")
    return 0


def export_logs_command(days: int, out: str | None) -> int:
    """Writes the support zip and prints where it is."""
    from .support import export_logs

    try:
        report = export_logs(days, Path(out).expanduser() if out else None)
    except (OSError, ValueError) as exc:
        print(f"export-logs: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


def share_command(folder: str | None, label: str | None, *, off: bool, push_now: bool) -> int:
    """Sets the field share, shows it, or pushes at once (``share.py``)."""
    from . import share

    if off and folder is not None:
        print("share: --off and --dir together", file=sys.stderr)
        return 2
    try:
        if folder is not None or label is not None or off:
            report: dict = {"settings": share.configure(folder, label, off=off)}
        else:
            report = {"settings": share.status()}
        if push_now:
            report["push"] = share.push(force=True)
    except (OSError, ValueError) as exc:
        print(f"share: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report.get("push", {}).get("ok", True) else 1


def field_report_command(source: str, days: int, out: str | None) -> int:
    """Groups the runs of a field share (``field.py``)."""
    from . import field

    try:
        report = field.build(Path(source).expanduser(), days)
        if out:
            print(json.dumps({"written": field.write(report, Path(out).expanduser())}, indent=2))
        else:
            print(json.dumps(report, indent=2, ensure_ascii=False))
    except (OSError, ValueError) as exc:
        print(f"field-report: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
