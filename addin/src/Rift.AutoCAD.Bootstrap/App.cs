// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Globalization;
using System.IO;
using System.Reflection;

using Autodesk.AutoCAD.Runtime;

using Rift.Addin;
using Rift.Core;

using AcApp = Autodesk.AutoCAD.ApplicationServices.Application;

[assembly: ExtensionApplication(typeof(Rift.AutoCAD.Bootstrap.App))]
[assembly: CommandClass(typeof(Rift.AutoCAD.Bootstrap.Commands))]

namespace Rift.AutoCAD.Bootstrap;

/// <summary>
/// The only class AutoCAD instantiates (PackageContents.xml, ADR-038). It never throws towards AutoCAD and never references
/// anything but the AutoCAD API: it loads Rift.AutoCAD into an isolated context and relays Start/Stop, like Rift.Addin does
/// for Revit (ADR-021).
/// </summary>
public sealed class App : IExtensionApplication
{
    internal static object? Host { get; private set; }

    private static MethodInfo? s_stop;
    private static MethodInfo? s_status;

    public void Initialize()
    {
        try
        {
            string dir = Path.GetDirectoryName(typeof(App).Assembly.Location) ?? throw new InvalidOperationException("assembly location unknown");
            string hostDll = Path.Combine(dir, "Rift.AutoCAD.dll");
            var context = new RiftLoadContext(hostDll);
            Assembly hostAssembly = context.LoadFromAssemblyPath(hostDll);
            Type hostType = hostAssembly.GetType("Rift.AutoCAD.AcadHost", throwOnError: true)!;
            Host = Activator.CreateInstance(hostType) ?? throw new InvalidOperationException("AcadHost could not be created");
            s_stop = hostType.GetMethod("Stop");
            s_status = hostType.GetMethod("StatusText");
            hostType.GetMethod("Start")!.Invoke(Host, new object[] { Path.Combine(dir, "Rift.AutoCAD.Bootstrap.dll") });
        }
        catch (System.Exception ex)
        {
            BootstrapLog.Write("Initialize failed: " + ex);
        }
    }

    public void Terminate()
    {
        try
        {
            s_stop?.Invoke(Host, null);
        }
        catch (System.Exception ex)
        {
            BootstrapLog.Write("Terminate failed: " + ex);
        }
    }

    internal static string StatusText()
    {
        try
        {
            return s_status?.Invoke(Host, null) as string ?? Brand.Product + ": host not loaded (see the bootstrap log)";
        }
        catch (System.Exception ex)
        {
            return Brand.Product + ": status failed: " + ex.Message;
        }
    }
}

/// <summary>RIFTSTATUS (ADR-038 §5): the connection state as text on the command line. Nothing is asked in AutoCAD.</summary>
public static class Commands
{
    [CommandMethod("RIFT", "RIFTSTATUS", CommandFlags.Modal | CommandFlags.NoUndoMarker)]
    public static void Status()
    {
        string text = App.StatusText();
        AcApp.DocumentManager.MdiActiveDocument?.Editor.WriteMessage("\n" + text + "\n");
    }
}

internal static class BootstrapLog
{
    public static void Write(string line)
    {
        try
        {
            string root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Brand.Id, "logs");
            Directory.CreateDirectory(root);
            File.AppendAllText(Path.Combine(root, "bootstrap-acad-" + Environment.ProcessId.ToString(CultureInfo.InvariantCulture) + ".log"),
                DateTime.UtcNow.ToString("O", CultureInfo.InvariantCulture) + " " + line + Environment.NewLine);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }
}
