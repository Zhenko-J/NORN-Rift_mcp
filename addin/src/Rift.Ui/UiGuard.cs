// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using Rift.Core.Logging;

namespace Rift.Ui;

/// <summary>
/// Guards for callbacks that Revit's dispatcher or events call (window timers, deferred lambdas, icon decoding, document
/// events): an exception escaping one of them is an unhandled exception in Revit, which can take it down. Never throws,
/// except <see cref="OutOfMemoryException"/>, which is never swallowed.
/// </summary>
public static class UiGuard
{
    /// <summary>Longest wait between two ticks of a timer that keeps failing.</summary>
    public static readonly TimeSpan MaxBackoff = TimeSpan.FromSeconds(30);

    private static FileLog s_log = FileLog.Null;

    /// <summary>The add-in log the guards write to (set once by the ribbon at start-up).</summary>
    public static void UseLog(FileLog log) => s_log = log ?? FileLog.Null;

    /// <summary>Writes a line to the add-in log; never throws.</summary>
    public static void Log(string line)
    {
        try
        {
            s_log.Write(line);
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
        }
    }

    /// <summary>
    /// Runs a callback Revit will call, logging (under <paramref name="name"/>) what it raises instead of letting it out;
    /// false when it failed.
    /// </summary>
    public static bool Run(string name, Action action)
    {
        try
        {
            action();
            return true;
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            Log("ui: " + name + " failed: " + ex.GetType().Name + ": " + ex.Message);
            return false;
        }
    }

    /// <summary>
    /// A handler that blocks an operation: the <paramref name="bookkeeping"/> (what the receipt will say) may fail without
    /// consequence, and <paramref name="cancel"/> always runs afterwards (even for <see cref="OutOfMemoryException"/>), so
    /// an exception can never let a blocked operation through. A failing cancel is logged, never thrown.
    /// </summary>
    public static void Cancelling(string name, Action bookkeeping, Action cancel)
    {
        try
        {
            Run(name + " bookkeeping", bookkeeping);
        }
        finally
        {
            Run(name + " cancel", cancel);
        }
    }

    /// <summary>
    /// A handler that decides what to block: when it raises, <paramref name="failSafe"/> (the blocking path) runs and the
    /// exception is logged. <see cref="OutOfMemoryException"/> is rethrown after the fail-safe has run.
    /// </summary>
    public static void FailSafe(string name, Action handler, Action failSafe)
    {
        try
        {
            handler();
        }
        catch (Exception ex)
        {
            Log("ui: " + name + " failed, blocking: " + ex.GetType().Name + ": " + ex.Message);
            Run(name + " fail-safe", failSafe);
            if (ex is OutOfMemoryException)
            {
                throw;
            }
        }
    }

    /// <summary>
    /// True for what a WPF image decoder or an embedded-resource read can raise: the icon is then replaced by nothing
    /// (the caption stays) instead of the failure reaching Revit.
    /// </summary>
    internal static bool IsIconFailure(Exception ex) =>
        ex is InvalidOperationException or NotSupportedException or IOException or ArgumentException
            or FormatException or BadImageFormatException or System.Runtime.InteropServices.COMException or UnauthorizedAccessException;

    /// <summary>Same as <see cref="IsIconFailure(Exception)"/>, with the log line.</summary>
    internal static bool IsIconFailure(Exception ex, string what)
    {
        bool known = IsIconFailure(ex);
        if (known)
        {
            Log("ui: icon " + what + " failed: " + ex.GetType().Name + ": " + ex.Message);
        }
        return known;
    }

    /// <summary>
    /// Runs a timer's callback under the guard. Failures are logged and counted; <see cref="Interval"/> then doubles the
    /// wait up to <see cref="MaxBackoff"/> and returns to normal on the first success. The timer is never stopped.
    /// </summary>
    internal sealed class Tick
    {
        private readonly string _name;
        private int _failures;

        public Tick(string name) => _name = name;

        public int Failures => _failures;

        /// <summary>True when the callback ran without raising.</summary>
        public bool Run(Action action)
        {
            try
            {
                action();
                _failures = 0;
                return true;
            }
            catch (Exception ex) when (ex is not OutOfMemoryException)
            {
                _failures = Math.Min(_failures + 1, 30);
                Log("ui: " + _name + " refresh failed (" + _failures + " in a row): " + ex.GetType().Name + ": " + ex.Message);
                return false;
            }
        }

        /// <summary>The wait before the next tick: <paramref name="normal"/>, doubled per failure in a row, at most 30 s.</summary>
        public TimeSpan Interval(TimeSpan normal)
        {
            if (_failures == 0)
            {
                return normal;
            }
            double cap = Math.Max(MaxBackoff.TotalMilliseconds, normal.TotalMilliseconds);
            return TimeSpan.FromMilliseconds(Math.Min(normal.TotalMilliseconds * Math.Pow(2, _failures), cap));
        }
    }
}
