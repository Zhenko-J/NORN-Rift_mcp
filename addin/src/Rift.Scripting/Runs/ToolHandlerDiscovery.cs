// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;

namespace Rift.Scripting.Runs;

/// <summary>
/// ADR-043: marks an <see cref="IToolHandler"/> that the host finds by itself, so that adding an add-in operation of M8 is
/// adding one file: the class carries this attribute and has a constructor taking the host's services
/// (<c>RevitToolServices</c> in Revit, <c>AcadToolServices</c> in AutoCAD). No shared list is edited.
/// </summary>
[AttributeUsage(AttributeTargets.Class, Inherited = false, AllowMultiple = false)]
public sealed class DiscoveredToolHandlerAttribute : Attribute
{
}

/// <summary>
/// Finds the <see cref="DiscoveredToolHandlerAttribute"/> handlers of an assembly and builds them in a fixed order (by full
/// type name). Refused, before the host serves anything: a marked class that is not an <see cref="IToolHandler"/>, one
/// without a constructor taking <typeparamref name="TServices"/>, an empty prefix (it would serve every name), and a
/// prefix that is equal to, or starts with, the prefix of another handler (the first one found would win silently).
/// </summary>
public static class ToolHandlerDiscovery
{
    public static IReadOnlyList<IToolHandler> Create<TServices>(Assembly assembly, TServices services, IEnumerable<string> reservedPrefixes)
        where TServices : class
    {
        ArgumentNullException.ThrowIfNull(assembly);
        return Create(Marked(assembly), services, reservedPrefixes);
    }

    /// <summary>Builds <paramref name="types"/>, in the order given, with the same refusals.</summary>
    public static IReadOnlyList<IToolHandler> Create<TServices>(IEnumerable<Type> types, TServices services, IEnumerable<string> reservedPrefixes)
        where TServices : class
    {
        ArgumentNullException.ThrowIfNull(types);
        ArgumentNullException.ThrowIfNull(services);
        ArgumentNullException.ThrowIfNull(reservedPrefixes);
        var handlers = new List<IToolHandler>();
        foreach (Type type in types)
        {
            if (!typeof(IToolHandler).IsAssignableFrom(type) || type.IsAbstract)
            {
                throw new InvalidOperationException(type.FullName + " is marked [DiscoveredToolHandler] but is not a concrete IToolHandler");
            }
            ConstructorInfo ctor = type.GetConstructor(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic, null, new[] { typeof(TServices) }, null)
                ?? throw new InvalidOperationException(type.FullName + " needs a constructor taking " + typeof(TServices).Name);
            handlers.Add((IToolHandler)ctor.Invoke(new object[] { services }));
        }
        CheckPrefixes(handlers, reservedPrefixes);
        return handlers;
    }

    /// <summary>The marked types of <paramref name="assembly"/>, ordered by full name.</summary>
    public static IReadOnlyList<Type> Marked(Assembly assembly)
    {
        ArgumentNullException.ThrowIfNull(assembly);
        return assembly.GetTypes()
            .Where(t => t.GetCustomAttribute<DiscoveredToolHandlerAttribute>() is not null)
            .OrderBy(t => t.FullName, StringComparer.Ordinal)
            .ToArray();
    }

    private static void CheckPrefixes(IReadOnlyList<IToolHandler> handlers, IEnumerable<string> reservedPrefixes)
    {
        var taken = reservedPrefixes.Where(p => p.Length > 0).Select(p => (Prefix: p, Owner: "the host")).ToList();
        foreach (IToolHandler handler in handlers)
        {
            string prefix = handler.Prefix;
            string owner = handler.GetType().FullName ?? handler.GetType().Name;
            if (prefix.Length == 0 || !prefix.EndsWith('.'))
            {
                throw new InvalidOperationException(owner + ": a discovered handler's prefix is 'name.' (got '" + prefix + "')");
            }
            foreach ((string other, string by) in taken)
            {
                if (prefix.StartsWith(other, StringComparison.Ordinal) || other.StartsWith(prefix, StringComparison.Ordinal))
                {
                    throw new InvalidOperationException(owner + ": prefix '" + prefix + "' overlaps '" + other + "' of " + by);
                }
            }
            taken.Add((prefix, owner));
        }
    }
}
