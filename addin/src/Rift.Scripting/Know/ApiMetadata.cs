// Copyright 2026 Zhenko-J. Licensed under the Apache License, Version 2.0.
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;

namespace Rift.Scripting.Know;

/// <summary>What a public API type is.</summary>
public enum ApiTypeKind
{
    Class,
    Struct,
    Enum,
    Interface,
    Delegate,
}

/// <summary>What a public member is. <see cref="Value"/> is an enumeration value.</summary>
public enum ApiMemberKind
{
    Constructor,
    Method,
    Property,
    Field,
    Event,
    Value,
}

/// <summary>One parameter of a constructor, a method or an indexer.</summary>
/// <param name="Name">The parameter name.</param>
/// <param name="Type">Its type as C# writes it (short names: <c>IList&lt;ElementId&gt;</c>).</param>
/// <param name="Modifier"><c>out</c>, <c>ref</c>, <c>params</c> or null.</param>
/// <param name="Optional">Whether the caller may leave it out.</param>
public sealed record ApiParameter(string Name, string Type, string? Modifier, bool Optional);

/// <summary>One public member of an API type, read from metadata (nothing is ever invoked).</summary>
public sealed record ApiMember(
    ApiMemberKind Kind,
    string Name,
    bool IsStatic,
    IReadOnlyList<ApiParameter> Parameters,
    string? Type,
    bool CanRead,
    bool CanWrite,
    long? Value,
    string? Obsolete);

/// <summary>
/// One public type of an API assembly. Its members are decoded from the metadata on first use and kept.
/// </summary>
public sealed class ApiType
{
    private readonly ApiAssembly _owner;
    private readonly TypeDefinitionHandle _handle;
    private IReadOnlyList<ApiMember>? _members;

    internal ApiType(ApiAssembly owner, TypeDefinitionHandle handle, string ns, string name, string fullName, ApiTypeKind kind,
        string? baseFullName, IReadOnlyList<string> interfaces, string? declaringType, TypeAttributes attributes, string? obsolete)
    {
        _owner = owner;
        _handle = handle;
        Namespace = ns;
        Name = name;
        FullName = fullName;
        Kind = kind;
        BaseFullName = baseFullName;
        Interfaces = interfaces;
        DeclaringType = declaringType;
        IsAbstract = (attributes & TypeAttributes.Abstract) != 0 && kind == ApiTypeKind.Class;
        IsSealed = (attributes & TypeAttributes.Sealed) != 0 && kind == ApiTypeKind.Class;
        Obsolete = obsolete;
    }

    /// <summary>The assembly's simple name (<c>RevitAPI</c>).</summary>
    public string Assembly => _owner.Name;

    public string Namespace { get; }

    /// <summary>The short name, nested types as <c>Outer.Inner</c>, generic arity shown as <c>&lt;T&gt;</c>.</summary>
    public string Name { get; }

    /// <summary>Namespace and name with dots (<c>Autodesk.Revit.DB.Wall</c>).</summary>
    public string FullName { get; }

    public ApiTypeKind Kind { get; }

    /// <summary>The base type's full name (<c>System.Object</c> included), or null for an interface.</summary>
    public string? BaseFullName { get; }

    public IReadOnlyList<string> Interfaces { get; }

    public string? DeclaringType { get; }

    public bool IsAbstract { get; }

    public bool IsSealed { get; }

    /// <summary>A static class (abstract and sealed in metadata).</summary>
    public bool IsStatic => IsAbstract && IsSealed;

    public string? Obsolete { get; }

    /// <summary>The members the type itself declares, public only, in metadata order.</summary>
    public IReadOnlyList<ApiMember> Members => _members ??= _owner.ReadMembers(this, _handle);
}

/// <summary>
/// The public types of one API assembly, read with <see cref="System.Reflection.Metadata"/> from its file: the metadata of
/// the very assembly Revit loaded (so always the right year), or of the reference assembly the build uses (tests). Nothing
/// is loaded for execution and nothing is invoked: no static constructor, no property getter, no attribute constructor.
/// </summary>
public sealed class ApiAssembly
{
    private readonly MetadataReaderProvider _provider;
    private readonly MetadataReader _md;
    private readonly SignatureNames _names;
    private readonly object _gate = new();

    private ApiAssembly(MetadataReaderProvider provider)
    {
        _provider = provider;
        _md = provider.GetMetadataReader();
        _names = new SignatureNames(_md);
        AssemblyDefinition def = _md.GetAssemblyDefinition();
        Name = _md.GetString(def.Name);
        Version = def.Version.ToString();
        Types = ReadTypes();
    }

    /// <summary>The assembly's simple name.</summary>
    public string Name { get; }

    /// <summary>The assembly version (the API year shows in it: 26.x for Revit 2026).</summary>
    public string Version { get; }

    /// <summary>Every public type, nested public types included.</summary>
    public IReadOnlyList<ApiType> Types { get; }

    /// <summary>Reads the metadata of the assembly file at <paramref name="path"/>; only the metadata is kept in memory.</summary>
    public static ApiAssembly Read(string path)
    {
        ArgumentException.ThrowIfNullOrEmpty(path);
        using FileStream stream = File.OpenRead(path);
        return Read(stream);
    }

    /// <summary>Reads the metadata of a portable executable stream.</summary>
    public static ApiAssembly Read(Stream stream)
    {
        ArgumentNullException.ThrowIfNull(stream);
        using var pe = new PEReader(stream, PEStreamOptions.LeaveOpen | PEStreamOptions.PrefetchMetadata);
        if (!pe.HasMetadata)
        {
            throw new BadImageFormatException("not a .NET assembly");
        }
        ImmutableArray<byte> image = pe.GetMetadata().GetContent();
        return new ApiAssembly(MetadataReaderProvider.FromMetadataImage(image));
    }

    private List<ApiType> ReadTypes()
    {
        var types = new List<ApiType>();
        foreach (TypeDefinitionHandle handle in _md.TypeDefinitions)
        {
            TypeDefinition td = _md.GetTypeDefinition(handle);
            if (!IsVisible(td))
            {
                continue;
            }
            string ns = _md.GetString(td.Namespace);
            string name = _names.DefinitionName(handle);
            string? declaring = null;
            TypeDefinitionHandle outer = td.GetDeclaringType();
            if (!outer.IsNil)
            {
                declaring = _names.DefinitionFullName(outer);
                ns = Outermost(outer);
            }
            string full = ns.Length == 0 ? name : ns + "." + name;
            string? baseName = td.BaseType.IsNil ? null : _names.FullNameOf(td.BaseType);
            ApiTypeKind kind = (td.Attributes & TypeAttributes.Interface) != 0 ? ApiTypeKind.Interface
                : baseName switch
                {
                    "System.Enum" => ApiTypeKind.Enum,
                    "System.ValueType" => ApiTypeKind.Struct,
                    "System.MulticastDelegate" => ApiTypeKind.Delegate,
                    _ => ApiTypeKind.Class,
                };
            var interfaces = td.GetInterfaceImplementations()
                .Select(i => _names.Display(_md.GetInterfaceImplementation(i).Interface, GenericNames(handle, default)))
                .ToArray();
            types.Add(new ApiType(this, handle, ns, name, full, kind, baseName, interfaces, declaring, td.Attributes,
                ObsoleteOf(td.GetCustomAttributes())));
        }
        return types;
    }

    private string Outermost(TypeDefinitionHandle handle)
    {
        TypeDefinition td = _md.GetTypeDefinition(handle);
        while (!td.GetDeclaringType().IsNil)
        {
            td = _md.GetTypeDefinition(td.GetDeclaringType());
        }
        return _md.GetString(td.Namespace);
    }

    private bool IsVisible(TypeDefinition td)
    {
        TypeAttributes visibility = td.Attributes & TypeAttributes.VisibilityMask;
        if (visibility == TypeAttributes.Public)
        {
            return true;
        }
        if (visibility != TypeAttributes.NestedPublic)
        {
            return false;
        }
        return IsVisible(_md.GetTypeDefinition(td.GetDeclaringType()));
    }

    private (string[] Type, string[] Method) GenericNames(TypeDefinitionHandle type, MethodDefinitionHandle method)
    {
        string[] typeParams = _md.GetTypeDefinition(type).GetGenericParameters()
            .Select(g => _md.GetString(_md.GetGenericParameter(g).Name)).ToArray();
        string[] methodParams = method.IsNil
            ? Array.Empty<string>()
            : _md.GetMethodDefinition(method).GetGenericParameters().Select(g => _md.GetString(_md.GetGenericParameter(g).Name)).ToArray();
        return (typeParams, methodParams);
    }

    internal IReadOnlyList<ApiMember> ReadMembers(ApiType type, TypeDefinitionHandle handle)
    {
        lock (_gate)
        {
            TypeDefinition td = _md.GetTypeDefinition(handle);
            var members = new List<ApiMember>();
            bool isEnum = type.Kind == ApiTypeKind.Enum;
            foreach (FieldDefinitionHandle fh in td.GetFields())
            {
                FieldDefinition f = _md.GetFieldDefinition(fh);
                if ((f.Attributes & FieldAttributes.FieldAccessMask) != FieldAttributes.Public || (f.Attributes & FieldAttributes.SpecialName) != 0)
                {
                    continue;
                }
                bool literal = (f.Attributes & FieldAttributes.Literal) != 0;
                long? value = literal ? ConstantOf(f.GetDefaultValue()) : null;
                string fieldType = f.DecodeSignature(_names, GenericNames(handle, default));
                members.Add(new ApiMember(isEnum ? ApiMemberKind.Value : ApiMemberKind.Field, _md.GetString(f.Name),
                    isEnum || (f.Attributes & FieldAttributes.Static) != 0, Array.Empty<ApiParameter>(), isEnum ? null : fieldType,
                    true, !isEnum && !literal && (f.Attributes & FieldAttributes.InitOnly) == 0, value, ObsoleteOf(f.GetCustomAttributes())));
            }
            if (isEnum)
            {
                return members;
            }
            foreach (MethodDefinitionHandle mh in td.GetMethods())
            {
                MethodDefinition m = _md.GetMethodDefinition(mh);
                if ((m.Attributes & MethodAttributes.MemberAccessMask) != MethodAttributes.Public)
                {
                    continue;
                }
                string name = _md.GetString(m.Name);
                bool ctor = name == ".ctor";
                if (name == ".cctor" || (!ctor && (m.Attributes & MethodAttributes.SpecialName) != 0))
                {
                    continue;
                }
                MethodSignature<string> sig = m.DecodeSignature(_names, GenericNames(handle, mh));
                string[] generic = m.GetGenericParameters().Select(g => _md.GetString(_md.GetGenericParameter(g).Name)).ToArray();
                string shown = ctor ? type.Name.Split('<')[0].Split('.')[^1] : generic.Length == 0 ? name : name + "<" + string.Join(", ", generic) + ">";
                members.Add(new ApiMember(ctor ? ApiMemberKind.Constructor : ApiMemberKind.Method, shown,
                    (m.Attributes & MethodAttributes.Static) != 0, ParametersOf(m, sig), ctor ? null : sig.ReturnType, false, false, null,
                    ObsoleteOf(m.GetCustomAttributes())));
            }
            foreach (PropertyDefinitionHandle ph in td.GetProperties())
            {
                PropertyDefinition p = _md.GetPropertyDefinition(ph);
                PropertyAccessors acc = p.GetAccessors();
                bool get = IsPublic(acc.Getter);
                bool set = IsPublic(acc.Setter);
                if (!get && !set)
                {
                    continue;
                }
                MethodDefinitionHandle any = get ? acc.Getter : acc.Setter;
                MethodSignature<string> sig = p.DecodeSignature(_names, GenericNames(handle, default));
                IReadOnlyList<ApiParameter> index = sig.ParameterTypes.Length == 0
                    ? Array.Empty<ApiParameter>()
                    : get ? ParametersOf(_md.GetMethodDefinition(acc.Getter), sig) : sig.ParameterTypes.Select((t, i) => new ApiParameter("index" + i, t, null, false)).ToArray();
                members.Add(new ApiMember(ApiMemberKind.Property, _md.GetString(p.Name),
                    (_md.GetMethodDefinition(any).Attributes & MethodAttributes.Static) != 0, index, sig.ReturnType, get, set, null,
                    ObsoleteOf(p.GetCustomAttributes())));
            }
            foreach (EventDefinitionHandle eh in td.GetEvents())
            {
                EventDefinition e = _md.GetEventDefinition(eh);
                EventAccessors acc = e.GetAccessors();
                if (!IsPublic(acc.Adder))
                {
                    continue;
                }
                members.Add(new ApiMember(ApiMemberKind.Event, _md.GetString(e.Name),
                    (_md.GetMethodDefinition(acc.Adder).Attributes & MethodAttributes.Static) != 0, Array.Empty<ApiParameter>(),
                    _names.Display(e.Type, GenericNames(handle, default)), false, false, null, ObsoleteOf(e.GetCustomAttributes())));
            }
            return members;
        }
    }

    private bool IsPublic(MethodDefinitionHandle handle) =>
        !handle.IsNil && (_md.GetMethodDefinition(handle).Attributes & MethodAttributes.MemberAccessMask) == MethodAttributes.Public;

    private ApiParameter[] ParametersOf(MethodDefinition method, MethodSignature<string> sig)
    {
        var names = new Dictionary<int, Parameter>();
        foreach (ParameterHandle h in method.GetParameters())
        {
            Parameter p = _md.GetParameter(h);
            names[p.SequenceNumber] = p;
        }
        var list = new ApiParameter[sig.ParameterTypes.Length];
        for (int i = 0; i < list.Length; i++)
        {
            string type = sig.ParameterTypes[i];
            string name = "arg" + (i + 1);
            string? modifier = null;
            bool optional = false;
            if (names.TryGetValue(i + 1, out Parameter p))
            {
                name = _md.GetString(p.Name);
                optional = (p.Attributes & ParameterAttributes.Optional) != 0 || (p.Attributes & ParameterAttributes.HasDefault) != 0;
                if (type.StartsWith("ref ", StringComparison.Ordinal))
                {
                    bool isOut = (p.Attributes & ParameterAttributes.Out) != 0 && (p.Attributes & ParameterAttributes.In) == 0;
                    modifier = isOut ? "out" : "ref";
                    type = type[4..];
                }
                else if (p.GetCustomAttributes().Any(a => AttributeName(a) == "System.ParamArrayAttribute"))
                {
                    modifier = "params";
                }
            }
            else if (type.StartsWith("ref ", StringComparison.Ordinal))
            {
                modifier = "ref";
                type = type[4..];
            }
            list[i] = new ApiParameter(name, type, modifier, optional);
        }
        return list;
    }

    private long? ConstantOf(ConstantHandle handle)
    {
        if (handle.IsNil)
        {
            return null;
        }
        Constant c = _md.GetConstant(handle);
        BlobReader r = _md.GetBlobReader(c.Value);
        return c.TypeCode switch
        {
            ConstantTypeCode.Boolean => r.ReadBoolean() ? 1 : 0,
            ConstantTypeCode.Char => r.ReadChar(),
            ConstantTypeCode.SByte => r.ReadSByte(),
            ConstantTypeCode.Byte => r.ReadByte(),
            ConstantTypeCode.Int16 => r.ReadInt16(),
            ConstantTypeCode.UInt16 => r.ReadUInt16(),
            ConstantTypeCode.Int32 => r.ReadInt32(),
            ConstantTypeCode.UInt32 => r.ReadUInt32(),
            ConstantTypeCode.Int64 => r.ReadInt64(),
            ConstantTypeCode.UInt64 => unchecked((long)r.ReadUInt64()),
            _ => null,
        };
    }

    private string? AttributeName(CustomAttributeHandle handle)
    {
        CustomAttribute a = _md.GetCustomAttribute(handle);
        return a.Constructor.Kind switch
        {
            HandleKind.MemberReference => _names.FullNameOf(_md.GetMemberReference((MemberReferenceHandle)a.Constructor).Parent),
            HandleKind.MethodDefinition => _names.DefinitionFullName(_md.GetMethodDefinition((MethodDefinitionHandle)a.Constructor).GetDeclaringType()),
            _ => null,
        };
    }

    /// <summary>The message of an <c>[Obsolete]</c> attribute ("" when it has none), or null; read from the blob, never constructed.</summary>
    private string? ObsoleteOf(CustomAttributeHandleCollection attributes)
    {
        foreach (CustomAttributeHandle handle in attributes)
        {
            if (AttributeName(handle) != "System.ObsoleteAttribute")
            {
                continue;
            }
            CustomAttribute a = _md.GetCustomAttribute(handle);
            int count = a.Constructor.Kind switch
            {
                HandleKind.MemberReference => _md.GetMemberReference((MemberReferenceHandle)a.Constructor)
                    .DecodeMethodSignature(_names, (Array.Empty<string>(), Array.Empty<string>())).ParameterTypes.Length,
                HandleKind.MethodDefinition => _md.GetMethodDefinition((MethodDefinitionHandle)a.Constructor)
                    .DecodeSignature(_names, (Array.Empty<string>(), Array.Empty<string>())).ParameterTypes.Length,
                _ => 0,
            };
            if (count == 0)
            {
                return string.Empty;
            }
            try
            {
                BlobReader r = _md.GetBlobReader(a.Value);
                return r.ReadUInt16() == 1 ? r.ReadSerializedString() ?? string.Empty : string.Empty;
            }
            catch (BadImageFormatException)
            {
                return string.Empty;
            }
        }
        return null;
    }

    /// <summary>Type names as C# writes them, from signatures (short names; generic context = type and method parameter names).</summary>
    private sealed class SignatureNames : ISignatureTypeProvider<string, (string[] Type, string[] Method)>
    {
        private readonly MetadataReader _md;

        public SignatureNames(MetadataReader md) => _md = md;

        public string GetPrimitiveType(PrimitiveTypeCode typeCode) => typeCode switch
        {
            PrimitiveTypeCode.Boolean => "bool",
            PrimitiveTypeCode.Char => "char",
            PrimitiveTypeCode.SByte => "sbyte",
            PrimitiveTypeCode.Byte => "byte",
            PrimitiveTypeCode.Int16 => "short",
            PrimitiveTypeCode.UInt16 => "ushort",
            PrimitiveTypeCode.Int32 => "int",
            PrimitiveTypeCode.UInt32 => "uint",
            PrimitiveTypeCode.Int64 => "long",
            PrimitiveTypeCode.UInt64 => "ulong",
            PrimitiveTypeCode.Single => "float",
            PrimitiveTypeCode.Double => "double",
            PrimitiveTypeCode.String => "string",
            PrimitiveTypeCode.Object => "object",
            PrimitiveTypeCode.Void => "void",
            PrimitiveTypeCode.IntPtr => "IntPtr",
            PrimitiveTypeCode.UIntPtr => "UIntPtr",
            PrimitiveTypeCode.TypedReference => "TypedReference",
            _ => typeCode.ToString(),
        };

        public string GetTypeFromDefinition(MetadataReader reader, TypeDefinitionHandle handle, byte rawTypeKind) => DefinitionName(handle);

        public string GetTypeFromReference(MetadataReader reader, TypeReferenceHandle handle, byte rawTypeKind) => ReferenceName(handle);

        public string GetTypeFromSpecification(MetadataReader reader, (string[] Type, string[] Method) genericContext, TypeSpecificationHandle handle, byte rawTypeKind) =>
            reader.GetTypeSpecification(handle).DecodeSignature(this, genericContext);

        public string GetSZArrayType(string elementType) => elementType + "[]";

        public string GetArrayType(string elementType, ArrayShape shape) => elementType + "[" + new string(',', Math.Max(0, shape.Rank - 1)) + "]";

        public string GetByReferenceType(string elementType) => "ref " + elementType;

        public string GetPointerType(string elementType) => elementType + "*";

        public string GetPinnedType(string elementType) => elementType;

        public string GetModifiedType(string modifier, string unmodifiedType, bool isRequired) => unmodifiedType;

        public string GetFunctionPointerType(MethodSignature<string> signature) => "delegate*";

        public string GetGenericInstantiation(string genericType, ImmutableArray<string> typeArguments) =>
            genericType.Split('<')[0] + "<" + string.Join(", ", typeArguments) + ">";

        public string GetGenericTypeParameter((string[] Type, string[] Method) genericContext, int index) =>
            index < genericContext.Type.Length ? genericContext.Type[index] : "T" + index;

        public string GetGenericMethodParameter((string[] Type, string[] Method) genericContext, int index) =>
            index < genericContext.Method.Length ? genericContext.Method[index] : "M" + index;

        /// <summary>A type handle (definition, reference or specification) shown as C# writes it.</summary>
        public string Display(EntityHandle handle, (string[] Type, string[] Method) context) => handle.Kind switch
        {
            HandleKind.TypeDefinition => DefinitionName((TypeDefinitionHandle)handle),
            HandleKind.TypeReference => ReferenceName((TypeReferenceHandle)handle),
            HandleKind.TypeSpecification => _md.GetTypeSpecification((TypeSpecificationHandle)handle).DecodeSignature(this, context),
            _ => "?",
        };

        /// <summary>The short name of a definition: nested as <c>Outer.Inner</c>, generic parameters shown.</summary>
        public string DefinitionName(TypeDefinitionHandle handle)
        {
            TypeDefinition td = _md.GetTypeDefinition(handle);
            string name = WithParameters(_md.GetString(td.Name), td.GetGenericParameters().Select(g => _md.GetString(_md.GetGenericParameter(g).Name)));
            TypeDefinitionHandle outer = td.GetDeclaringType();
            return outer.IsNil ? name : DefinitionName(outer) + "." + name;
        }

        public string DefinitionFullName(TypeDefinitionHandle handle)
        {
            TypeDefinition td = _md.GetTypeDefinition(handle);
            TypeDefinitionHandle outer = td.GetDeclaringType();
            string name = StripArity(_md.GetString(td.Name));
            if (!outer.IsNil)
            {
                return DefinitionFullName(outer) + "." + name;
            }
            string ns = _md.GetString(td.Namespace);
            return ns.Length == 0 ? name : ns + "." + name;
        }

        private string ReferenceName(TypeReferenceHandle handle)
        {
            TypeReference tr = _md.GetTypeReference(handle);
            string name = StripArity(_md.GetString(tr.Name));
            return tr.ResolutionScope.Kind == HandleKind.TypeReference ? ReferenceName((TypeReferenceHandle)tr.ResolutionScope) + "." + name : name;
        }

        private string ReferenceFullName(TypeReferenceHandle handle)
        {
            TypeReference tr = _md.GetTypeReference(handle);
            string name = StripArity(_md.GetString(tr.Name));
            if (tr.ResolutionScope.Kind == HandleKind.TypeReference)
            {
                return ReferenceFullName((TypeReferenceHandle)tr.ResolutionScope) + "." + name;
            }
            string ns = _md.GetString(tr.Namespace);
            return ns.Length == 0 ? name : ns + "." + name;
        }

        /// <summary>The full name (no generic arguments) of a definition, reference or the generic type of a specification.</summary>
        public string? FullNameOf(EntityHandle handle)
        {
            switch (handle.Kind)
            {
                case HandleKind.TypeDefinition:
                    return DefinitionFullName((TypeDefinitionHandle)handle);
                case HandleKind.TypeReference:
                    return ReferenceFullName((TypeReferenceHandle)handle);
                case HandleKind.TypeSpecification:
                    BlobReader r = _md.GetBlobReader(_md.GetTypeSpecification((TypeSpecificationHandle)handle).Signature);
                    if (r.ReadSignatureTypeCode() == SignatureTypeCode.GenericTypeInstance)
                    {
                        _ = r.ReadSignatureTypeCode();
                        return FullNameOf(r.ReadTypeHandle());
                    }
                    return null;
                default:
                    return null;
            }
        }

        private static string WithParameters(string name, IEnumerable<string> parameters)
        {
            string[] list = parameters.ToArray();
            return list.Length == 0 ? StripArity(name) : StripArity(name) + "<" + string.Join(", ", list) + ">";
        }

        private static string StripArity(string name)
        {
            int tick = name.IndexOf('`', StringComparison.Ordinal);
            return tick < 0 ? name : name[..tick];
        }
    }
}
