// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Runtime.Versioning;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

using Rift.Core.Json;
using Rift.Core.Logging;
using Rift.Core.Protocol;
using Rift.Core.Security;

namespace Rift.Core.Transport;

/// <summary>Handles one authenticated request body and returns the response envelope. Never throws.</summary>
public interface IRequestHandler
{
    ResponseEnvelope Handle(ReadOnlySpan<byte> body, CancellationToken cancellation);
}

/// <summary>
/// The add-in's endpoint (ADR-001): one named-pipe instance, one connection per request, byte mode, kernel ACL.
/// The listener thread reads a frame, authenticates it, hands the body to the handler, writes the signed
/// response and disconnects. Malformed or oversized frames close the connection without a response.
/// </summary>
[SupportedOSPlatform("windows")]
public sealed class PipeListener : IDisposable
{
    private readonly RequestAuthenticator _auth;
    private readonly IRequestHandler _handler;
    private readonly FileLog _log;
    private readonly CancellationTokenSource _stopping = new();
    private readonly TimeSpan _frameTimeout;
    private readonly TimeSpan _writeTimeout;
    private readonly object _gate = new();
    private NamedPipeServerStream? _pipe;
    private Thread? _thread;

    /// <summary>A connected client must send its whole frame (header and body) within this delay (M8).</summary>
    public static readonly TimeSpan DefaultFrameTimeout = TimeSpan.FromSeconds(10);

    /// <summary>The response must be written and read by the client within this delay (M8).</summary>
    public static readonly TimeSpan DefaultWriteTimeout = TimeSpan.FromSeconds(30);

    /// <param name="frameTimeout">M8: a client that connects and stalls (sends nothing, half a frame) is dropped after this
    /// delay instead of holding the single pipe instance forever; <see cref="DefaultFrameTimeout"/> by default.</param>
    /// <param name="writeTimeout">M8: a client that stops reading its response is dropped after this delay;
    /// <see cref="DefaultWriteTimeout"/> by default.</param>
    public PipeListener(string preferredName, RequestAuthenticator auth, IRequestHandler handler, FileLog log, TimeSpan? frameTimeout = null,
        TimeSpan? writeTimeout = null)
    {
        _auth = auth;
        _handler = handler;
        _log = log;
        _frameTimeout = frameTimeout ?? DefaultFrameTimeout;
        _writeTimeout = writeTimeout ?? DefaultWriteTimeout;
        PipeName = Create(preferredName);
    }

    /// <summary>Connections dropped because the peer stalled (M8): no complete frame in time, or a response it did not read.</summary>
    public int Stalled { get; private set; }

    /// <summary>The effective name: the preferred one, or a random-suffixed one when the preferred name is taken (squat detection).</summary>
    public string PipeName { get; }

    public int Served { get; private set; }

    /// <summary>
    /// Raised on the listener thread for every request refused by the authenticator, with the reason. The handler was
    /// not called. The host shows <c>UNAUTHORIZED</c> on the activity card (ADR-023); subscribers must not block.
    /// </summary>
    public event Action<AuthResult>? Unauthorized;

    public static string DefaultName(int pid) => DefaultName(pid, "revit");

    /// <summary><c>rift-&lt;prefix&gt;-&lt;pid&gt;</c>: one pipe per host process (ADR-038, <c>rift-acad-&lt;pid&gt;</c> for AutoCAD).</summary>
    public static string DefaultName(int pid, string prefix) => Brand.Id + "-" + prefix + "-" + pid.ToString(CultureInfo.InvariantCulture);

    public void Start()
    {
        if (_thread is not null)
        {
            throw new InvalidOperationException("already started");
        }
        _thread = new Thread(Loop) { IsBackground = true, Name = Brand.Id + "-pipe" };
        _thread.Start();
    }

    public void Dispose()
    {
        _stopping.Cancel();
        try
        {
            lock (_gate)
            {
                _pipe?.Dispose();   // unblocks WaitForConnection in the loop thread
            }
        }
        catch (IOException)
        {
        }
        _thread?.Join(TimeSpan.FromSeconds(2));
        _stopping.Dispose();
    }

    private string Create(string preferredName)
    {
        try
        {
            _pipe = Open(preferredName);
            return preferredName;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            string suffixed = preferredName + "-" + Convert.ToHexString(RandomNumberGenerator.GetBytes(4)).ToLowerInvariant();
            _log.Write("pipe name '" + preferredName + "' is taken (" + ex.GetType().Name + "); using '" + suffixed + "'");
            _pipe = Open(suffixed);
            return suffixed;
        }
    }

    private static NamedPipeServerStream Open(string name) =>
        NamedPipeServerStreamAcl.Create(name, PipeDirection.InOut, 1, PipeTransmissionMode.Byte,
            PipeOptions.Asynchronous | PipeOptions.WriteThrough, 64 * 1024, 64 * 1024, PipeAcl.Build(), HandleInheritability.None);

    private void Loop()
    {
        NamedPipeServerStream pipe = _pipe!;
        while (!_stopping.IsCancellationRequested)
        {
            try
            {
                pipe.WaitForConnection();
            }
            catch (IOException ex) when (!_stopping.IsCancellationRequested)
            {
                // An instance the runtime marked broken refuses every later connection: serve on a fresh one rather than stop.
                _log.Write("pipe: the instance no longer accepts connections (" + ex.Message + ") → reopened");
                NamedPipeServerStream? fresh = Reopen(pipe);
                if (fresh is null)
                {
                    break;
                }
                pipe = fresh;
                continue;
            }
            catch (Exception ex) when (ex is IOException or ObjectDisposedException or OperationCanceledException)
            {
                break;
            }
            bool abandoned = false;
            try
            {
                Served++;
                ServeOne(pipe);
            }
            catch (OperationCanceledException) when (!_stopping.IsCancellationRequested)
            {
                Stalled++;
                _log.Write("pipe: the client stalled (no complete frame within " + Seconds(_frameTimeout) + " s, or its response unread within "
                    + Seconds(_writeTimeout) + " s) → disconnect");
            }
            catch (Exception ex) when (ex is IOException or ObjectDisposedException or OperationCanceledException)
            {
                _log.Write("pipe: connection dropped: " + ex.Message);
            }
            catch (Exception ex)
            {
                _log.Write("pipe: unexpected: " + ex);
            }
            finally
            {
                abandoned = !Release(pipe);
            }
            if (abandoned)
            {
                NamedPipeServerStream? fresh = Reopen(pipe);
                if (fresh is null)
                {
                    break;
                }
                pipe = fresh;
            }
        }
    }

    /// <summary>
    /// Closes the instance and opens a new one under the same name. Closing is the only way to end a flush the client never
    /// let finish; left running, it ends later and marks the instance broken while the next client is being served.
    /// </summary>
    private NamedPipeServerStream? Reopen(NamedPipeServerStream old)
    {
        lock (_gate)
        {
            try
            {
                old.Dispose();
            }
            catch (IOException)
            {
            }
            if (_stopping.IsCancellationRequested)
            {
                return null;
            }
            try
            {
                _pipe = Open(PipeName);
                return _pipe;
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                _log.Write("pipe: could not reopen '" + PipeName + "': " + ex.Message + " → the listener stops");
                return null;
            }
        }
    }

    /// <summary>
    /// Ends the connection. DisconnectNamedPipe discards unread bytes, so the listener first waits until the client has read the
    /// response, but no longer than the write delay (M8): a client that stopped reading cannot hold the single instance.
    /// False when the instance cannot serve again: the client never read, so the flush is still pending, or the runtime
    /// already marked the instance broken.
    /// </summary>
    private bool Release(NamedPipeServerStream pipe)
    {
        try
        {
            if (!pipe.IsConnected)
            {
                return false;
            }
            Task drain = Task.Run(pipe.WaitForPipeDrain);
            bool drained;
            try
            {
                drained = drain.Wait(_writeTimeout);
            }
            catch (AggregateException)
            {
                drained = true;   // the client went away while draining: nothing left to wait for
            }
            if (!drained)
            {
                Stalled++;
                _log.Write("pipe: the client did not read its response within " + Seconds(_writeTimeout) + " s → disconnect");
            }
            pipe.Disconnect();
            return drained;
        }
        catch (Exception ex) when (ex is IOException or ObjectDisposedException or InvalidOperationException)
        {
            return false;
        }
    }

    private static string Seconds(TimeSpan t) => t.TotalSeconds.ToString("0.#", CultureInfo.InvariantCulture);

    private void ServeOne(NamedPipeServerStream pipe)
    {
        // M8: the whole frame within the frame delay; a stalled peer gets OperationCanceledException and is dropped.
        using var frame = CancellationTokenSource.CreateLinkedTokenSource(_stopping.Token);
        frame.CancelAfter(_frameTimeout);
        string? line = ReadHeaderLine(pipe, frame.Token);
        FrameHeader? header = line is null ? null : FrameHeader.TryParse(line);
        if (header is null)
        {
            _log.Write("pipe: malformed header → disconnect");
            return;
        }
        if (header.Kind == FrameKind.Response)
        {
            return;
        }
        byte[] body = ReadExactly(pipe, header.Length, frame.Token);
        if (header.Kind == FrameKind.Health)
        {
            byte[] health = Encoding.UTF8.GetBytes("{\"v\":\"" + ProtocolVersion.Current + "\",\"pid\":" + Environment.ProcessId.ToString(CultureInfo.InvariantCulture) + "}");
            WriteFrame(pipe, ProtocolVersion.FrameMagic + " proof=- len=" + health.Length.ToString(CultureInfo.InvariantCulture) + "\n", health);
            return;
        }
        AuthResult auth = _auth.Verify(header, body);
        byte[] response;
        if (auth != AuthResult.Ok)
        {
            _log.Write("pipe: unauthorized (" + auth + ")");
            response = JsonCodec.Serialize(ResponseEnvelope.Fail(null, ErrorCodes.Unauthorized, auth.ToString()));
            try
            {
                Unauthorized?.Invoke(auth);
            }
            catch (Exception ex)
            {
                _log.Write("pipe: unauthorized subscriber failed: " + ex.Message);
            }
        }
        else
        {
            ResponseEnvelope envelope = _handler.Handle(body, _stopping.Token);
            response = JsonCodec.Serialize(envelope);
            if (response.Length > ProtocolVersion.MaxBodyBytes)
            {
                // The client refuses a body above the frame limit: answer with a typed error rather than a frame it drops.
                _log.Write("pipe: response of " + response.Length.ToString(CultureInfo.InvariantCulture) + " bytes exceeds the frame limit");
                response = JsonCodec.Serialize(ResponseEnvelope.Fail(envelope.Id, ErrorCodes.PayloadTooLarge,
                    "response of " + response.Length.ToString(CultureInfo.InvariantCulture) + " bytes exceeds the 1 MiB frame limit", envelope.Target, envelope.ElapsedMs));
            }
        }
        string proof = _auth.Proof(header.Mac!, response);
        WriteFrame(pipe, FrameHeader.Response(proof, response.Length).Serialize(), response);
    }

    /// <summary>Writes the response; a client that does not read it within the write delay is dropped (M8).</summary>
    private void WriteFrame(Stream s, string headerLine, byte[] body)
    {
        using var write = CancellationTokenSource.CreateLinkedTokenSource(_stopping.Token);
        write.CancelAfter(_writeTimeout);
        byte[] h = Encoding.ASCII.GetBytes(headerLine);
        s.WriteAsync(h.AsMemory(), write.Token).AsTask().GetAwaiter().GetResult();
        s.WriteAsync(body.AsMemory(), write.Token).AsTask().GetAwaiter().GetResult();
        s.Flush();
    }

    private static string? ReadHeaderLine(Stream s, CancellationToken cancellation)
    {
        var buf = new byte[ProtocolVersion.MaxHeaderBytes];
        var one = new byte[1];
        int n = 0;
        while (n < buf.Length)
        {
            int r = s.ReadAsync(one.AsMemory(), cancellation).AsTask().GetAwaiter().GetResult();
            if (r <= 0)
            {
                return null;
            }
            if (one[0] == '\n')
            {
                return Encoding.ASCII.GetString(buf, 0, n);
            }
            buf[n++] = one[0];
        }
        return null;   // longer than 256 bytes: malformed
    }

    private static byte[] ReadExactly(Stream s, int length, CancellationToken cancellation)
    {
        var buf = new byte[length];
        int off = 0;
        while (off < length)
        {
            int r = s.ReadAsync(buf.AsMemory(off, length - off), cancellation).AsTask().GetAwaiter().GetResult();
            if (r <= 0)
            {
                throw new IOException("short read");
            }
            off += r;
        }
        return buf;
    }
}
