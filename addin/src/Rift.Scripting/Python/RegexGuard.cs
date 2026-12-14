// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Threading;

namespace Rift.Scripting.Python;

/// <summary>
/// M8 (reliability): a regular expression matched inside .NET emits no trace event, so a catastrophic pattern (nested
/// quantifiers on a long input) would hold Revit's API thread past the cooperative timeout, for ever. Every regular
/// expression a script builds gets a match timeout instead: <see cref="Current"/>, the run's own timeout capped at
/// <see cref="MaxMatchTimeout"/>. A match that takes longer throws <see cref="RegexMatchTimeoutException"/>, which ends the
/// script with a clear error (<see cref="Message"/>). Two paths: the façade <c>System.Text.RegularExpressions.Regex</c> of an
/// assistant's script is <see cref="TimedRegex"/> (in Loki, the <c>Regex</c> of the real <c>System</c> the script imports,
/// ADR-052); the Python <c>re</c> module of every script, Loki included, hands out patterns whose .NET regular expressions
/// are rebuilt with the timeout (<see cref="Arm"/>, IronPython's <c>PythonRegex.Pattern</c>).
/// </summary>
public static class RegexGuard
{
    /// <summary>The longest any single match may take, whatever the run's timeout.</summary>
    public static readonly TimeSpan MaxMatchTimeout = TimeSpan.FromSeconds(5);

    [ThreadStatic]
    private static TimeSpan? s_current;

    private static readonly FieldInfo? s_re = typeof(IronPython.Modules.PythonRegex.Pattern).GetField("_re", BindingFlags.Instance | BindingFlags.NonPublic);
    private static readonly FieldInfo? s_reFull = typeof(IronPython.Modules.PythonRegex.Pattern).GetField("_re_fullmatch", BindingFlags.Instance | BindingFlags.NonPublic);

    /// <summary>The match timeout of the run in progress on this thread (<see cref="MaxMatchTimeout"/> outside a run).</summary>
    public static TimeSpan Current => s_current ?? MaxMatchTimeout;

    /// <summary>True when IronPython's <c>re</c> patterns can be armed (the fields this guard rebuilds exist in this IronPython).</summary>
    public static bool CanArm => s_re is not null && s_reFull is not null;

    /// <summary>Sets <see cref="Current"/> for the run that starts on this thread: its timeout, capped at <see cref="MaxMatchTimeout"/>.</summary>
    public static IDisposable Scope(TimeSpan runTimeout)
    {
        TimeSpan? previous = s_current;
        TimeSpan limit = runTimeout <= TimeSpan.Zero || runTimeout > MaxMatchTimeout ? MaxMatchTimeout : runTimeout;
        s_current = limit;
        return new Restore(previous);
    }

    /// <summary>A timeout a script asked for, never longer than <see cref="Current"/> (infinite included).</summary>
    public static TimeSpan Clamp(TimeSpan asked) =>
        asked == Regex.InfiniteMatchTimeout || asked <= TimeSpan.Zero || asked > Current ? Current : asked;

    /// <summary>
    /// Gives an IronPython <c>re</c> pattern the match timeout of the run (<see cref="Current"/>): its .NET regular expressions
    /// are rebuilt with the same pattern and options. Returns true when the pattern's full-match expression is not built yet
    /// (IronPython builds it on the first <c>fullmatch</c>): the caller builds it, then arms again.
    /// </summary>
    public static bool Arm(object? pattern)
    {
        if (pattern is not IronPython.Modules.PythonRegex.Pattern p || !CanArm)
        {
            return false;
        }
        TimeSpan timeout = Current;
        if (s_re!.GetValue(p) is Regex re && re.MatchTimeout != timeout)
        {
            s_re.SetValue(p, new Regex(re.ToString(), re.Options, timeout));
        }
        if (s_reFull!.GetValue(p) is Regex full)
        {
            if (full.MatchTimeout != timeout)
            {
                s_reFull.SetValue(p, new Regex(full.ToString(), full.Options, timeout));
            }
            return false;
        }
        return true;
    }

    /// <summary>The script error of a match stopped by its timeout.</summary>
    public static string Message(TimeSpan timeout) =>
        "a regular expression ran longer than " + timeout.TotalSeconds.ToString("0.#", System.Globalization.CultureInfo.InvariantCulture)
        + " s on one match and was stopped (excessive backtracking, such as nested quantifiers on a long text): simplify or anchor the pattern";

    /// <summary>The <see cref="RegexMatchTimeoutException"/> behind <paramref name="ex"/>, or null.</summary>
    public static RegexMatchTimeoutException? Find(Exception? ex)
    {
        for (int depth = 0; ex is not null && depth < 8; depth++, ex = ex.InnerException)
        {
            if (ex is RegexMatchTimeoutException timeout)
            {
                return timeout;
            }
        }
        return null;
    }

    private sealed class Restore : IDisposable
    {
        private readonly TimeSpan? _previous;
        private int _done;

        public Restore(TimeSpan? previous) => _previous = previous;

        public void Dispose()
        {
            if (Interlocked.Exchange(ref _done, 1) == 0)
            {
                s_current = _previous;
            }
        }
    }
}

/// <summary>
/// The <c>Regex</c> of an assistant script's façade <c>System</c> (M8): every constructor and every static helper that would
/// match without a timeout uses <see cref="RegexGuard.Current"/>; a timeout the script passes is capped by it. Instance members
/// (<c>Match</c>, <c>Replace</c>…) and the <c>Match</c> objects they return keep the instance's timeout.
/// </summary>
#pragma warning disable CA1724 // the name the script sees is the façade's "Regex", not this one
public class TimedRegex : Regex
#pragma warning restore CA1724
{
    public TimedRegex(string pattern)
        : base(pattern, RegexOptions.None, RegexGuard.Current)
    {
    }

    public TimedRegex(string pattern, RegexOptions options)
        : base(pattern, options, RegexGuard.Current)
    {
    }

    public TimedRegex(string pattern, RegexOptions options, TimeSpan matchTimeout)
        : base(pattern, options, RegexGuard.Clamp(matchTimeout))
    {
    }

    private static TimedRegex Of(string pattern, RegexOptions options = RegexOptions.None) => new(pattern, options);

    private static TimedRegex Of(string pattern, RegexOptions options, TimeSpan matchTimeout) => new(pattern, options, matchTimeout);

    public static new bool IsMatch(string input, string pattern) => Of(pattern).IsMatch(input);

    public static new bool IsMatch(string input, string pattern, RegexOptions options) => Of(pattern, options).IsMatch(input);

    public static new bool IsMatch(string input, string pattern, RegexOptions options, TimeSpan matchTimeout) =>
        Of(pattern, options, matchTimeout).IsMatch(input);

    public static new Match Match(string input, string pattern) => Of(pattern).Match(input);

    public static new Match Match(string input, string pattern, RegexOptions options) => Of(pattern, options).Match(input);

    public static new Match Match(string input, string pattern, RegexOptions options, TimeSpan matchTimeout) =>
        Of(pattern, options, matchTimeout).Match(input);

    public static new MatchCollection Matches(string input, string pattern) => Of(pattern).Matches(input);

    public static new MatchCollection Matches(string input, string pattern, RegexOptions options) => Of(pattern, options).Matches(input);

    public static new MatchCollection Matches(string input, string pattern, RegexOptions options, TimeSpan matchTimeout) =>
        Of(pattern, options, matchTimeout).Matches(input);

    public static new int Count(string input, string pattern) => Of(pattern).Count(input);

    public static new int Count(string input, string pattern, RegexOptions options) => Of(pattern, options).Count(input);

    public static new int Count(string input, string pattern, RegexOptions options, TimeSpan matchTimeout) =>
        Of(pattern, options, matchTimeout).Count(input);

    public static new string Replace(string input, string pattern, string replacement) => Of(pattern).Replace(input, replacement);

    public static new string Replace(string input, string pattern, string replacement, RegexOptions options) =>
        Of(pattern, options).Replace(input, replacement);

    public static new string Replace(string input, string pattern, string replacement, RegexOptions options, TimeSpan matchTimeout) =>
        Of(pattern, options, matchTimeout).Replace(input, replacement);

    public static new string Replace(string input, string pattern, MatchEvaluator evaluator) => Of(pattern).Replace(input, evaluator);

    public static new string Replace(string input, string pattern, MatchEvaluator evaluator, RegexOptions options) =>
        Of(pattern, options).Replace(input, evaluator);

    public static new string Replace(string input, string pattern, MatchEvaluator evaluator, RegexOptions options, TimeSpan matchTimeout) =>
        Of(pattern, options, matchTimeout).Replace(input, evaluator);

    public static new string[] Split(string input, string pattern) => Of(pattern).Split(input);

    public static new string[] Split(string input, string pattern, RegexOptions options) => Of(pattern, options).Split(input);

    public static new string[] Split(string input, string pattern, RegexOptions options, TimeSpan matchTimeout) =>
        Of(pattern, options, matchTimeout).Split(input);
}
