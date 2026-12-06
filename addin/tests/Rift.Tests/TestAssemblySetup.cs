// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Runtime.CompilerServices;
using System.Threading;

namespace Rift.Tests;

/// <summary>Runs once when the test assembly loads.</summary>
internal static class TestAssemblySetup
{
    /// <summary>Test classes run in parallel and many of them block a pool thread (a sleep, a pipe read). On a
    /// machine with few cores the pool starts with as few threads and adds about one a second: a task queued by a
    /// test that measures a delay then waits seconds before it starts, and the test fails on a delay that is the
    /// pool's, not the code's. Threads are made available from the start instead.</summary>
    [ModuleInitializer]
    internal static void ReserveThreads()
    {
        ThreadPool.GetMinThreads(out int workers, out int io);
        ThreadPool.SetMinThreads(Math.Max(workers, 64), Math.Max(io, 64));
    }
}
