// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Security.AccessControl;

using Rift.Core.IO;
using Rift.Core.Json;
using Rift.Core.Logging;
using Rift.Core.Security;

namespace Rift.Core.Discovery;

/// <summary>
/// Atomic writer of discovery files (temp file + move), with purge of files whose pid is dead. Each host writes under its
/// own prefix (ADR-038: <c>revit-</c>, <c>acad-</c>) and purges only its own files.
/// </summary>
public sealed class DiscoveryFile
{
    public const string RevitPrefix = "revit";
    public const string AcadPrefix = "acad";

    private readonly string _dir;
    private readonly FileLog _log;
    private readonly string _stem;

    public DiscoveryFile(string instancesDir, FileLog log, string prefix = RevitPrefix)
    {
        ArgumentException.ThrowIfNullOrEmpty(prefix);
        _dir = instancesDir;
        _log = log;
        Prefix = prefix;
        _stem = prefix + "-";
    }

    public string Prefix { get; }

    public static string FileName(int pid) => RevitPrefix + "-" + pid.ToString(CultureInfo.InvariantCulture) + ".json";

    public static string KeyFileName(int pid) => RevitPrefix + "-" + pid.ToString(CultureInfo.InvariantCulture) + ".key";

    public string FileNameFor(int pid) => _stem + pid.ToString(CultureInfo.InvariantCulture) + ".json";

    public string KeyFileNameFor(int pid) => _stem + pid.ToString(CultureInfo.InvariantCulture) + ".key";

    public string PathFor(int pid) => Path.Combine(_dir, FileNameFor(pid));

    public string KeyPathFor(int pid) => Path.Combine(_dir, KeyFileNameFor(pid));

    /// <summary>Writes the record atomically; returns the final path.</summary>
    public string Write(InstanceInfo info)
    {
        Directory.CreateDirectory(_dir);
        string final = PathFor(info.Pid);
        string tmp = final + "." + Environment.TickCount64.ToString(CultureInfo.InvariantCulture) + ".tmp";
        byte[] bytes = JsonCodec.Serialize(info);
        FileSecurity? acl = OwnerOnlyAcl.TryBuild(_log);
        if (acl is not null && OperatingSystem.IsWindows())
        {
            using (FileStream fs = FileSystemAclExtensions.Create(new FileInfo(tmp), FileMode.Create, FileSystemRights.Write, FileShare.None, 4096, FileOptions.None, acl))
            {
                fs.Write(bytes, 0, bytes.Length);
            }
        }
        else
        {
            File.WriteAllBytes(tmp, bytes);
        }
        AtomicFile.MoveReplacing(tmp, final);
        return final;
    }

    public void Delete(int pid)
    {
        try
        {
            File.Delete(PathFor(pid));
        }
        catch (IOException ex)
        {
            _log.Write("discovery delete failed: " + ex.Message);
        }
        catch (UnauthorizedAccessException ex)
        {
            _log.Write("discovery delete failed: " + ex.Message);
        }
    }

    /// <summary>
    /// Removes every <c>&lt;prefix&gt;-&lt;pid&gt;.*</c> file (record, key, leftover temp file) whose pid is not alive. Files that
    /// do not follow the naming scheme, other hosts' files included, are left alone. Returns the number of dead pids cleaned.
    /// </summary>
    public int PurgeDeadPids(Func<int, bool> isAlive)
    {
        if (!Directory.Exists(_dir))
        {
            return 0;
        }
        var verdicts = new Dictionary<int, bool>();
        var cleaned = new HashSet<int>();
        foreach (string file in Directory.EnumerateFiles(_dir, _stem + "*"))
        {
            string name = Path.GetFileName(file);
            int dot = name.IndexOf('.', StringComparison.Ordinal);
            if (dot <= _stem.Length
                || !int.TryParse(name.AsSpan(_stem.Length, dot - _stem.Length), NumberStyles.None, CultureInfo.InvariantCulture, out int pid))
            {
                continue;
            }
            if (!verdicts.TryGetValue(pid, out bool alive))
            {
                alive = isAlive(pid);
                verdicts[pid] = alive;
            }
            if (alive)
            {
                continue;
            }
            try
            {
                File.Delete(file);
                cleaned.Add(pid);
            }
            catch (IOException ex)
            {
                _log.Write("purge failed for " + name + ": " + ex.Message);
            }
            catch (UnauthorizedAccessException ex)
            {
                _log.Write("purge failed for " + name + ": " + ex.Message);
            }
        }
        return cleaned.Count;
    }
}
