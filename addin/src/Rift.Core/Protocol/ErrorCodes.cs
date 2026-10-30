// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
namespace Rift.Core.Protocol;

/// <summary>Error codes emitted by the add-in (docs/PROTOCOL.md). Server-side codes live in the Python package.</summary>
public static class ErrorCodes
{
    public const string Unauthorized = "UNAUTHORIZED";
    public const string ProtocolMismatch = "PROTOCOL_MISMATCH";
    public const string PayloadTooLarge = "PAYLOAD_TOO_LARGE";
    public const string RateLimited = "RATE_LIMITED";
    public const string LeaseHeld = "LEASE_HELD";
    public const string Paused = "PAUSED";
    public const string RevitBusy = "REVIT_BUSY";

    /// <summary>ADR-038: AutoCAD did not start the job in time (a command in progress, a modal dialog).</summary>
    public const string AcadBusy = "ACAD_BUSY";

    /// <summary>ADR-038: a tool of one host was aimed at another host. Produced by the server; declared for the shared table.</summary>
    public const string WrongHost = "WRONG_HOST";
    public const string ListenerDead = "LISTENER_DEAD";
    public const string AgentConflict = "AGENT_CONFLICT";

    /// <summary>ADR-037: the request declares no working mode (Heimdall or Loki): reads only until the user chooses one in the chat.</summary>
    public const string ModeRequired = "MODE_REQUIRED";

    /// <summary>The request declares another working mode than the one the add-in holds (switched in Revit or in another chat): call again.</summary>
    public const string ModeChanged = "MODE_CHANGED";
    public const string NoDocument = "NO_DOCUMENT";
    public const string DocumentMismatch = "DOCUMENT_MISMATCH";
    public const string ExpectedDocumentRequired = "EXPECTED_DOCUMENT_REQUIRED";
    public const string ConfirmTitleMismatch = "CONFIRM_TITLE_MISMATCH";
    public const string ScriptError = "SCRIPT_ERROR";
    public const string Timeout = "TIMEOUT";
    public const string Cancelled = "CANCELLED";
    public const string TimeoutUnavailable = "TIMEOUT_UNAVAILABLE";
    public const string JobNotFound = "JOB_NOT_FOUND";

    /// <summary>M4 exports: a file of that name is already in the folder and overwrite was not asked.</summary>
    public const string FileExists = "FILE_EXISTS";

    /// <summary>ADR-034: a baked command whose script no longer matches the SHA-256 recorded when the user accepted it.</summary>
    public const string HashMismatch = "HASH_MISMATCH";

    /// <summary>M4 exports: Revit's exporter returned false or threw.</summary>
    public const string ExportFailed = "EXPORT_FAILED";

    /// <summary>M4 exports: the exporter is not installed in this Revit (Navisworks NWC).</summary>
    public const string ExporterUnavailable = "EXPORTER_UNAVAILABLE";

    /// <summary>Not an error code but a rollback reason (ADR-025): the read guard saw a write in <c>mode: query</c>.</summary>
    public const string WriteInQuery = "WRITE_IN_QUERY";
    /// <summary>
    /// A modify run that wrote into another open document (F-R15) or opened or created one (F-R14): rolled back entirely,
    /// returned as this code with the whole run result (<c>other_documents</c>, <c>documents_left_open</c>) as details.
    /// </summary>
    public const string OtherDocumentWrite = "OTHER_DOCUMENT_WRITE";
    /// <summary>Malformed envelope or unknown operation.</summary>
    public const string BadRequest = "BAD_REQUEST";
    public const string Internal = "INTERNAL";
}
