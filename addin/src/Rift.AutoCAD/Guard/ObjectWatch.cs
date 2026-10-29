// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;

using Autodesk.AutoCAD.DatabaseServices;

namespace Rift.AutoCAD.Guard;

internal enum ChangeKind
{
    Added,
    Modified,
    Erased,
}

/// <summary>
/// What happened to the objects of one drawing database while a run was armed (ADR-039 §2-3): subscribes
/// <c>ObjectAppended</c>, <c>ObjectModified</c> and <c>ObjectErased</c> for its lifetime only, and records each object once
/// with its handle, DXF class and layer (entities only). The handlers are RIFT's own code, not the script's: they never run
/// outside an armed run because <see cref="Dispose"/> unsubscribes them.
/// </summary>
internal sealed class ObjectWatch : IDisposable
{
    private readonly Database _db;
    private readonly Dictionary<string, (string Class, string? Layer, ChangeKind Kind)> _seen = new(StringComparer.Ordinal);
    private bool _disposed;

    public ObjectWatch(Database db)
    {
        _db = db;
        _db.ObjectAppended += OnAppended;
        _db.ObjectModified += OnModified;
        _db.ObjectErased += OnErased;
    }

    public int Count => _seen.Count;

    public IReadOnlyCollection<(string Handle, string Class, string? Layer, ChangeKind Kind)> Seen
    {
        get
        {
            var list = new List<(string, string, string?, ChangeKind)>(_seen.Count);
            foreach (KeyValuePair<string, (string Class, string? Layer, ChangeKind Kind)> kv in _seen)
            {
                list.Add((kv.Key, kv.Value.Class, kv.Value.Layer, kv.Value.Kind));
            }
            return list;
        }
    }

    public void Dispose()
    {
        if (_disposed)
        {
            return;
        }
        _disposed = true;
        _db.ObjectAppended -= OnAppended;
        _db.ObjectModified -= OnModified;
        _db.ObjectErased -= OnErased;
    }

    private void OnAppended(object sender, ObjectEventArgs e) => Record(e.DBObject, ChangeKind.Added);

    private void OnModified(object sender, ObjectEventArgs e) => Record(e.DBObject, ChangeKind.Modified);

    private void OnErased(object sender, ObjectErasedEventArgs e) => Record(e.DBObject, e.Erased ? ChangeKind.Erased : ChangeKind.Added);

    private void Record(DBObject? obj, ChangeKind kind)
    {
        if (obj is null)
        {
            return;
        }
        try
        {
            string handle = obj.Handle.ToString(CultureInfo.InvariantCulture);
            if (_seen.TryGetValue(handle, out var known))
            {
                // Added then modified stays "added"; anything then erased is "erased".
                if (kind == ChangeKind.Erased || known.Kind == ChangeKind.Modified && kind == ChangeKind.Added)
                {
                    _seen[handle] = (known.Class, known.Layer, kind);
                }
                return;
            }
            string cls = obj.GetRXClass().DxfName;
            string? layer = obj is Entity ent ? SafeLayer(ent) : null;
            _seen[handle] = (string.IsNullOrEmpty(cls) ? obj.GetType().Name : cls, layer, kind);
        }
        catch (Autodesk.AutoCAD.Runtime.Exception)
        {
            // An object in a state that cannot be read still counts as a change.
            _seen["?" + _seen.Count.ToString(CultureInfo.InvariantCulture)] = ("?", null, kind);
        }
    }

    private static string? SafeLayer(Entity ent)
    {
        try
        {
            return ent.Layer;
        }
        catch (Autodesk.AutoCAD.Runtime.Exception)
        {
            return null;
        }
    }
}
