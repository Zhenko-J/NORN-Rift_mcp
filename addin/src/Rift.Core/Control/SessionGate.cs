// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;

namespace Rift.Core.Control;

/// <summary>Where the assistant may change the model during a session.</summary>
public enum WorkScope
{
    /// <summary>SANDBOX copies only (ADR-009, the default policy).</summary>
    Sandbox,

    /// <summary>The project that was active when the user chose, plus any SANDBOX copy.</summary>
    ActiveProject,
}

/// <summary>Whether a kept change waits for the user.</summary>
public enum Supervision
{
    /// <summary>Changes are kept without a dialog.</summary>
    FullAuto,

    /// <summary>Every kept change shows Keep/Discard in Revit first (dry runs and reads never ask).</summary>
    Supervised,
}

/// <summary>The user's answer for one assistant session, given in Revit (never by the assistant).</summary>
/// <param name="ClientId">The <c>session_id</c> of the client that holds the lease.</param>
/// <param name="ProjectPath">File path of the project chosen with <see cref="WorkScope.ActiveProject"/> (null when unsaved).</param>
/// <param name="ProjectTitle">Title of that project, also used when it has no path.</param>
public sealed record SessionChoice(string ClientId, WorkScope Scope, Supervision Supervision, string? ProjectPath, string? ProjectTitle,
    DateTimeOffset ChosenUtc)
{
    /// <summary>"sandbox copies · supervised", "active project · full auto".</summary>
    public string Text() =>
        (Scope == WorkScope.Sandbox ? "sandbox copies" : "active project") + " · " + (Supervision == Supervision.FullAuto ? "full auto" : "supervised");

    /// <summary>True when a document with this path and title is the chosen project.</summary>
    public bool IsProject(string? path, string? title)
    {
        if (Scope != WorkScope.ActiveProject)
        {
            return false;
        }
        if (!string.IsNullOrEmpty(ProjectPath))
        {
            return string.Equals(ProjectPath, path, StringComparison.OrdinalIgnoreCase);
        }
        return string.IsNullOrEmpty(path) && !string.IsNullOrEmpty(ProjectTitle) && string.Equals(ProjectTitle, title, StringComparison.Ordinal);
    }
}

/// <summary>How a client that obtained the lease relates to the session (<see cref="SessionGate.Begin"/>).</summary>
public enum SessionStart
{
    /// <summary>The client of the current session: nothing changes (its lease was granted again).</summary>
    Same,

    /// <summary>A new session: no answer yet; the question is asked at its first change (<see cref="SessionGate.Ask"/>).</summary>
    New,

    /// <summary>A client with the same name as a session that ended less than the resume window ago takes its answer back.</summary>
    Resumed,
}

/// <summary>
/// The session question (ADR-033, revised 2026-10-23). A client that obtains the lease starts a session without an
/// answer, but the question is only asked in Revit at its first change (<see cref="Ask"/>), so a client that only reads
/// (a selftest, a probe, a short script) never opens the window. The same client keeps its answer when its lease is
/// granted again. When a lease ends early (released, or its holder process exited: <see cref="End"/>), its answer stays
/// resumable for <c>resumeWindow</c> (10 minutes): the next client with the same name takes it back without a question
/// (a restarted assistant), whatever other clients came in between; another name never does. Nothing survives Revit.
/// Thread-safe; <see cref="Changed"/> is raised outside the lock.
/// </summary>
public sealed class SessionGate
{
    /// <summary>How long the answer of a session whose lease ended stays resumable by a client of the same name.</summary>
    public static readonly TimeSpan DefaultResumeWindow = TimeSpan.FromMinutes(10);

    private readonly object _gate = new();
    private readonly Func<DateTimeOffset> _clock;
    private readonly TimeSpan _resumeWindow;
    private string? _client;
    private string? _name;
    private SessionChoice? _choice;
    private bool _asked;
    private (string Name, SessionChoice Choice, DateTimeOffset EndedUtc)? _resumable;

    public SessionGate(Func<DateTimeOffset>? clock = null, TimeSpan? resumeWindow = null)
    {
        _clock = clock ?? (() => DateTimeOffset.UtcNow);
        _resumeWindow = resumeWindow ?? DefaultResumeWindow;
    }

    /// <summary>Raised when the question is asked (choice null) or answered.</summary>
    public event Action<string, SessionChoice?>? Changed;

    /// <summary>The client of the current session, or null before the first lease.</summary>
    public string? Client
    {
        get
        {
            lock (_gate)
            {
                return _client;
            }
        }
    }

    /// <summary>The answer of the current session, or null while there is none.</summary>
    public SessionChoice? Choice
    {
        get
        {
            lock (_gate)
            {
                return _choice;
            }
        }
    }

    /// <summary>True once the question was asked for the current session (at its first change, or from Status).</summary>
    public bool Asked
    {
        get
        {
            lock (_gate)
            {
                return _asked;
            }
        }
    }

    /// <summary>
    /// A client obtained the lease. <paramref name="name"/> is the name it declared (<c>client.name</c>); a client
    /// without a name never resumes an answer. Asks nothing: see <see cref="Ask"/>.
    /// </summary>
    public SessionStart Begin(string clientId, string? name = null)
    {
        ArgumentNullException.ThrowIfNull(clientId);
        lock (_gate)
        {
            if (string.Equals(_client, clientId, StringComparison.Ordinal))
            {
                return SessionStart.Same;
            }
            _client = clientId;
            _name = string.IsNullOrEmpty(name) ? null : name;
            _asked = false;
            _choice = null;
            if (_resumable is { } r && _name is not null && string.Equals(r.Name, _name, StringComparison.Ordinal)
                && _clock() - r.EndedUtc <= _resumeWindow)
            {
                _resumable = null;
                _choice = r.Choice with { ClientId = clientId };
                _asked = true;
                return SessionStart.Resumed;
            }
            return SessionStart.New;
        }
    }

    /// <summary>
    /// The lease of <paramref name="clientId"/> ended before its expiry (released, or its process exited). When that
    /// client's session was answered, the answer becomes resumable by the next client of the same name. Returns true then.
    /// </summary>
    public bool End(string clientId)
    {
        lock (_gate)
        {
            if (!string.Equals(_client, clientId, StringComparison.Ordinal) || _choice is null || _name is null)
            {
                return false;
            }
            _resumable = (_name, _choice, _clock());
            return true;
        }
    }

    /// <summary>
    /// A change of the current session was refused because there is no answer yet (<c>SESSION_PENDING</c>). Returns true
    /// the first time for this session (the window must be shown); false when it was already asked, answered, or no
    /// session runs.
    /// </summary>
    public bool Ask()
    {
        string client;
        lock (_gate)
        {
            if (_client is null || _choice is not null || _asked)
            {
                return false;
            }
            _asked = true;
            client = _client;
        }
        Changed?.Invoke(client, null);
        return true;
    }

    /// <summary>The user answered in Revit. Ignored (false) when another session started meanwhile.</summary>
    public bool Choose(string clientId, WorkScope scope, Supervision supervision, string? projectPath, string? projectTitle)
    {
        SessionChoice choice;
        lock (_gate)
        {
            if (!string.Equals(_client, clientId, StringComparison.Ordinal))
            {
                return false;
            }
            choice = new SessionChoice(clientId, scope, supervision,
                scope == WorkScope.ActiveProject ? projectPath : null, scope == WorkScope.ActiveProject ? projectTitle : null, _clock());
            _choice = choice;
            _asked = true;
        }
        Changed?.Invoke(clientId, choice);
        return true;
    }
}
