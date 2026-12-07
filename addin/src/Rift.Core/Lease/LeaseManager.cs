// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;

namespace Rift.Core.Lease;

/// <summary>The client holding the lease. <paramref name="Pid"/> is the process the client declared (ADR-004), when it did.</summary>
public sealed record LeaseHolder(string ClientId, string Name, string Version, DateTimeOffset Since, int? Pid = null);

public sealed record LeaseResult(bool Granted, DateTimeOffset? Until, LeaseHolder? Holder);

/// <summary>
/// One client per Revit instance (ADR-004): a lease of <c>duration</c> (60 s in the add-in) held by a single client,
/// renewed by every signed request of its holder (<see cref="Admit"/>), taken by another client once it expired, once
/// its holder released it (<see cref="Release"/>), or once the process its holder declared has exited
/// (<c>processAlive</c>), so that a client that quit or crashed does not block the next one for a minute.
/// The lease is coordination, not authentication: every caller already proved it holds the secret, and a client that
/// declares a wrong pid only loses its own lease.
/// </summary>
public sealed class LeaseManager
{
    private readonly TimeSpan _duration;
    private readonly Func<DateTimeOffset> _clock;
    private readonly Func<int, bool>? _processAlive;
    private readonly object _gate = new();
    private LeaseHolder? _holder;
    private DateTimeOffset _until;

    /// <param name="processAlive">Whether a local process still runs; null keeps a lease until it expires (Core has no process API).</param>
    public LeaseManager(TimeSpan duration, Func<DateTimeOffset>? clock = null, Func<int, bool>? processAlive = null)
    {
        _duration = duration;
        _clock = clock ?? (() => DateTimeOffset.UtcNow);
        _processAlive = processAlive;
    }

    /// <summary>Raised on the calling thread (the pipe thread) when a new holder obtains the lease; never while the lock is held.</summary>
    public event Action<LeaseHolder>? Granted;

    /// <summary>Raised when a live lease ends before its expiry: <c>released</c> by its holder or <c>holder_exited</c>.</summary>
    public event Action<LeaseHolder, string>? Ended;

    /// <summary>The live holder, or null when nobody holds the lease or it expired.</summary>
    public LeaseHolder? Holder
    {
        get
        {
            lock (_gate)
            {
                return IsExpired(_clock()) ? null : _holder;
            }
        }
    }

    /// <summary>End of the current lease, or null when nobody holds it.</summary>
    public DateTimeOffset? Until
    {
        get
        {
            lock (_gate)
            {
                return IsExpired(_clock()) ? null : _until;
            }
        }
    }

    /// <summary><c>op: lease</c>: grants (or renews) the lease to <paramref name="candidate"/>, or reports the live holder.</summary>
    public LeaseResult Acquire(LeaseHolder candidate)
    {
        LeaseHolder? granted = null;
        LeaseHolder? exited = null;
        LeaseResult result;
        lock (_gate)
        {
            DateTimeOffset now = _clock();
            if (!IsExpired(now) && !IsHolder(candidate.ClientId))
            {
                if (!HolderExited())
                {
                    return new LeaseResult(false, _until, _holder);
                }
                exited = _holder;
                _holder = null;
            }
            if (IsExpired(now) || !IsHolder(candidate.ClientId))
            {
                _holder = candidate with { Since = now };
                granted = _holder;
            }
            else if (_holder!.Pid is null && candidate.Pid is not null)
            {
                // A holder that declares its process on a later request (an older lease op, then a newer call).
                _holder = _holder with { Pid = candidate.Pid };
            }
            _until = now + _duration;
            result = new LeaseResult(true, _until, _holder);
        }
        if (exited is not null)
        {
            Ended?.Invoke(exited, "holder_exited");
        }
        if (granted is not null)
        {
            Granted?.Invoke(granted);
        }
        return result;
    }

    /// <summary>
    /// <c>op: lease {release: true}</c>: ends the lease when <paramref name="clientId"/> holds it (a client that quits).
    /// Returns false when it does not (nobody, someone else, or already expired): nothing changes.
    /// </summary>
    public bool Release(string clientId)
    {
        LeaseHolder? released;
        lock (_gate)
        {
            if (IsExpired(_clock()) || !IsHolder(clientId))
            {
                return false;
            }
            released = _holder;
            _holder = null;
        }
        Ended?.Invoke(released!, "released");
        return true;
    }

    /// <summary>
    /// Any other signed request: renews the lease when <paramref name="clientId"/> holds it, refuses (<c>Granted=false</c>)
    /// when another client holds a live lease, and grants it when nobody does (a client idle past its lease simply
    /// takes it back). A request without a client id is admitted only when nobody holds the lease, and takes nothing.
    /// </summary>
    public LeaseResult Admit(string? clientId, string? name, string? version, int? pid = null)
    {
        if (string.IsNullOrEmpty(clientId))
        {
            lock (_gate)
            {
                return IsExpired(_clock()) ? new LeaseResult(true, null, null) : new LeaseResult(false, _until, _holder);
            }
        }
        return Acquire(new LeaseHolder(clientId, string.IsNullOrEmpty(name) ? clientId : name, string.IsNullOrEmpty(version) ? "?" : version, _clock(), pid));
    }

    /// <summary>
    /// A request that only reads (ADR-004 revision 2026-12-07): always admitted, whoever holds the lease. It renews the
    /// lease when <paramref name="clientId"/> is its live holder and otherwise takes, renews or changes nothing, so that a
    /// second client (a reader such as a survey tool) can read while an assistant holds the lease. The result carries the
    /// live holder, or null.
    /// </summary>
    public LeaseResult AdmitRead(string? clientId)
    {
        lock (_gate)
        {
            DateTimeOffset now = _clock();
            if (IsExpired(now))
            {
                return new LeaseResult(true, null, null);
            }
            if (!string.IsNullOrEmpty(clientId) && IsHolder(clientId))
            {
                _until = now + _duration;
            }
            return new LeaseResult(true, _until, _holder);
        }
    }

    /// <summary>Whole seconds until <paramref name="until"/> (0 when past, at most the lease duration): when a refused client may try again.</summary>
    public int RetryAfterSeconds(DateTimeOffset? until)
    {
        if (until is not DateTimeOffset end)
        {
            return 0;
        }
        double s = Math.Ceiling((end - _clock()).TotalSeconds);
        return (int)Math.Clamp(s, 0, Math.Ceiling(_duration.TotalSeconds));
    }

    /// <summary>Renews when <paramref name="clientId"/> is the live holder; returns false otherwise.</summary>
    public bool Renew(string clientId)
    {
        lock (_gate)
        {
            DateTimeOffset now = _clock();
            if (IsExpired(now) || !IsHolder(clientId))
            {
                return false;
            }
            _until = now + _duration;
            return true;
        }
    }

    public void Revoke()
    {
        lock (_gate)
        {
            _holder = null;
        }
    }

    /// <summary>Called under the lock, only when another client asks for a live lease: the holder's declared process exited.</summary>
    private bool HolderExited()
    {
        if (_processAlive is null || _holder?.Pid is not int pid || pid <= 0)
        {
            return false;
        }
        try
        {
            return !_processAlive(pid);
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            // When in doubt the lease stays with its holder until it expires.
            return false;
        }
    }

    private bool IsHolder(string clientId) => _holder is not null && string.Equals(_holder.ClientId, clientId, StringComparison.Ordinal);

    private bool IsExpired(DateTimeOffset now) => _holder is null || now > _until;
}
