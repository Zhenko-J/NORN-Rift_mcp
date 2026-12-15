// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Threading;
using System.Windows.Threading;

namespace Rift.Tests;

/// <summary>Runs WPF test code on a dedicated STA thread.</summary>
internal static class Sta
{
    /// <summary>
    /// Runs <paramref name="action"/> on a new STA thread and rethrows its failure on the calling thread.
    /// <para>
    /// The thread's WPF dispatcher is shut down before the thread ends. Without that, the windows and the hidden
    /// HWNDs WPF creates on the thread (the dispatcher's message window, the system-resources notification window,
    /// the window sources) outlive the managed thread: the system destroys them while the thread is torn down and
    /// calls their window procedure, HwndSubclass.SubclassWndProc, which reads Thread.CurrentThread after the
    /// managed thread is gone. The NullReferenceException that follows cannot even load its message, and the
    /// runtime fails fast ("infinite recursion while looking up resource 'Arg_NullReferenceException'"), which
    /// crashed the test host at random after every test had passed.
    /// </para>
    /// </summary>
    public static void Run(Action action)
    {
        Exception? failure = null;
        var thread = new Thread(() =>
        {
            try
            {
                action();
            }
            catch (Exception ex)
            {
                failure = ex;
            }
            finally
            {
                // Synchronous on the dispatcher's own thread: every HwndWrapper of the thread is disposed here,
                // while the managed thread is still alive.
                Dispatcher.FromThread(Thread.CurrentThread)?.InvokeShutdown();
            }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.IsBackground = true;
        thread.Start();
        thread.Join();
        if (failure is not null)
        {
            throw new Xunit.Sdk.XunitException("on STA: " + failure);
        }
    }
}
