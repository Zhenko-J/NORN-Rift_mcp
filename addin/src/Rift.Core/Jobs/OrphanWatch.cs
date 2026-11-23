// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Threading;

namespace Rift.Core.Jobs;

/// <summary>
/// Sweeps the job table every <c>period</c> for jobs whose client process has exited
/// (<see cref="JobTable.CancelOrphans"/>): a client that was closed or killed in the middle of a long run must not leave
/// the host working for nobody. Runs on a timer thread, never on the API thread, so it works while a script holds it.
/// </summary>
public sealed class OrphanWatch : IDisposable
{
    private readonly JobTable _jobs;
    private readonly Func<int, bool> _processAlive;
    private readonly TimeSpan _period;
    private Timer? _timer;
    private int _sweeping;

    public OrphanWatch(JobTable jobs, Func<int, bool> processAlive, TimeSpan? period = null)
    {
        ArgumentNullException.ThrowIfNull(jobs);
        ArgumentNullException.ThrowIfNull(processAlive);
        _jobs = jobs;
        _processAlive = processAlive;
        _period = period ?? TimeSpan.FromSeconds(5);
    }

    /// <summary>Raised on the timer thread for each job stopped because its client exited.</summary>
    public event Action<Job>? Stopped;

    public void Start()
    {
        _timer ??= new Timer(_ => Sweep(), null, _period, _period);
    }

    /// <summary>One sweep; a sweep still running (a slow liveness check) is not overlapped.</summary>
    public void Sweep()
    {
        if (Interlocked.Exchange(ref _sweeping, 1) != 0)
        {
            return;
        }
        try
        {
            foreach (Job job in _jobs.CancelOrphans(_processAlive))
            {
                try
                {
                    Stopped?.Invoke(job);
                }
                catch (Exception ex) when (ex is not OutOfMemoryException)
                {
                    // A subscriber (the log) must never stop the watch.
                }
            }
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            // An exception out of a timer callback would end the process.
        }
        finally
        {
            Volatile.Write(ref _sweeping, 0);
        }
    }

    public void Dispose()
    {
        _timer?.Dispose();
        _timer = null;
    }
}
