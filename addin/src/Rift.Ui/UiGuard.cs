// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.IO;
using System.Windows.Threading;
using Rift.Core.Logging;

namespace Rift.Ui;

/// <summary>
/// Guards for callbacks that Revit's dispatcher calls (window timers, icon decoding): an exception escaping one of them
/// is an unhandled dispatcher exception, which can take Revit down. Never throws.
/// </summary>
public static class UiGuard
{
    /// <summary>Consecutive failures after which a guarded timer is stopped.</summary>
    public const int MaxConsecutiveFailures = 3;

    private static FileLog s_log = FileLog.Null;

    /// <summary>The add-in log the guards write to (set once by the ribbon at start-up).</summary>
    public static void UseLog(FileLog log) => s_log = log ?? FileLog.Null;

    /// <summary>Writes a line to the add-in log; never throws.</summary>
    internal static void Log(string line)
    {
        try
        {
            s_log.Write(line);
        }
        catch (Exception)
        {
        }
    }

    /// <summary>
    /// True for what a WPF image decoder or an embedded-resource read can raise: the icon is then replaced by nothing
    /// (the caption stays) instead of the failure reaching Revit.
    /// </summary>
    internal static bool IsIconFailure(Exception ex) =>
        ex is InvalidOperationException or NotSupportedException or IOException or ArgumentException
            or FormatException or BadImageFormatException or System.Runtime.InteropServices.COMException or UnauthorizedAccessException;

    /// <summary>Same as <see cref="IsIconFailure"/>, with the log line.</summary>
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
    /// Runs <paramref name="action"/>, logs any exception, and counts consecutive failures; returns false once
    /// <see cref="MaxConsecutiveFailures"/> is reached (the caller stops its timer).
    /// </summary>
    internal sealed class Tick
    {
        private readonly string _name;
        private int _failures;

        public Tick(string name) => _name = name;

        public int Failures => _failures;

        public bool Run(Action action)
        {
            try
            {
                action();
                _failures = 0;
                return true;
            }
            catch (Exception ex)
            {
                _failures++;
                Log("ui: " + _name + " refresh failed (" + _failures + "/" + MaxConsecutiveFailures + "): "
                    + ex.GetType().Name + ": " + ex.Message);
                return _failures < MaxConsecutiveFailures;
            }
        }
    }

    internal static void StopIfFailed(DispatcherTimer timer, bool keepGoing, string name)
    {
        if (!keepGoing)
        {
            timer.Stop();
            Log("ui: " + name + " timer stopped after " + MaxConsecutiveFailures + " consecutive failures");
        }
    }
}
