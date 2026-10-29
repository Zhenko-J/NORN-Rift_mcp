// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Linq;
using System.Reflection;

using Xunit;

namespace Rift.Tests;

/// <summary>ADR-021: Core and Scripting never reference the Revit API.</summary>
public sealed class ArchitectureTests
{
    private static readonly string[] s_acadApi = { "AcDbMgd", "AcMgd", "AcCoreMgd" };

    [Theory]
    [InlineData(typeof(Rift.Core.Protocol.ProtocolVersion))]
    [InlineData(typeof(Rift.Scripting.IScriptEngine))]
    [InlineData(typeof(Rift.Scripting.Runs.RunQueryOp))]
    public void Revit_agnostic_assemblies_do_not_reference_the_revit_api(Type anchor)
    {
        AssemblyName[] refs = anchor.Assembly.GetReferencedAssemblies();
        Assert.DoesNotContain(refs, r => r.Name!.StartsWith("RevitAPI", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(refs, r => r.Name!.Contains("pyRevit", StringComparison.OrdinalIgnoreCase));
        // M5 test 10 (ADR-038): nor the AutoCAD API.
        Assert.DoesNotContain(refs, r => s_acadApi.Contains(r.Name, StringComparer.OrdinalIgnoreCase));
    }

    /// <summary>M5 test 10 (ADR-038): each host's assembly references its own API only (read from the built files).</summary>
    [Theory]
    [InlineData("Rift.AutoCAD", "RevitAPI")]
    [InlineData("Rift.AutoCAD.Bootstrap", "RevitAPI")]
    [InlineData("Rift.Revit", "AcDbMgd")]
    [InlineData("Rift.Addin", "AcDbMgd")]
    public void Host_assemblies_do_not_reference_the_other_host(string assembly, string forbidden)
    {
        // tests/Rift.Tests/bin/<configuration>/net8.0-windows → src/<assembly>/bin/<configuration>/<assembly>.dll
        var here = new System.IO.DirectoryInfo(AppContext.BaseDirectory.TrimEnd(System.IO.Path.DirectorySeparatorChar));
        string configuration = here.Parent!.Name;
        string src = System.IO.Path.GetFullPath(System.IO.Path.Combine(here.FullName, "..", "..", "..", "..", "..", "src"));
        string dll = System.IO.Path.Combine(src, assembly, "bin", configuration, assembly + ".dll");
        Assert.True(System.IO.File.Exists(dll), "build the solution first: " + dll);
        using var stream = System.IO.File.OpenRead(dll);
        using var pe = new System.Reflection.PortableExecutable.PEReader(stream);
        System.Reflection.Metadata.MetadataReader md = System.Reflection.Metadata.PEReaderExtensions.GetMetadataReader(pe);
        string[] names = md.AssemblyReferences.Select(h => md.GetString(md.GetAssemblyReference(h).Name)).ToArray();
        Assert.DoesNotContain(names, n => n.StartsWith(forbidden, StringComparison.OrdinalIgnoreCase));
        Assert.Contains(names, n => n == "Rift.Core" || n.StartsWith("RevitAPI", StringComparison.Ordinal) || s_acadApi.Contains(n, StringComparer.OrdinalIgnoreCase));
    }

    [Fact]
    public void Core_does_not_reference_networking_or_process_apis()
    {
        AssemblyName[] refs = typeof(Rift.Core.Protocol.ProtocolVersion).Assembly.GetReferencedAssemblies();
        Assert.DoesNotContain(refs, r => r.Name!.StartsWith("System.Net", StringComparison.Ordinal));
        Assert.DoesNotContain(refs, r => r.Name == "System.Diagnostics.Process");
        Assert.All(refs, r => Assert.NotEqual("System.Net.Sockets", r.Name));
    }

    [Fact]
    public void Core_does_not_reference_the_script_engine()
    {
        AssemblyName[] refs = typeof(Rift.Core.Protocol.ProtocolVersion).Assembly.GetReferencedAssemblies();
        Assert.DoesNotContain(refs, r => r.Name == "Rift.Scripting" || r.Name!.StartsWith("IronPython", StringComparison.Ordinal));
    }
}
