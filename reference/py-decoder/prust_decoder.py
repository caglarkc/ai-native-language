"""Independent P-Rust v0.2 decoder primitives; work in progress."""

class FormatError(ValueError):
    pass

class Reader:
    def __init__(self, data):
        self.data = memoryview(data)
        self.pos = 0

    def take(self, n):
        if n < 0 or n > len(self.data) - self.pos:
            raise FormatError("truncated")
        start = self.pos
        self.pos += n
        return bytes(self.data[start:self.pos])

    def u(self):
        value = 0
        for i in range(10):
            byte = self.take(1)[0]
            if i == 9 and byte > 1:
                raise FormatError("ULEB overflow")
            value |= (byte & 127) << (7 * i)
            if byte < 128:
                if i and byte == 0:
                    raise FormatError("noncanonical ULEB")
                return value
        raise FormatError("overlong ULEB")

    def bytes(self):
        return self.take(self.u())

    def text(self):
        try:
            return self.bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FormatError("invalid UTF-8") from exc

    def finish(self):
        if self.pos != len(self.data):
            raise FormatError("trailing bytes")


def encode_u(value):
    if not 0 <= value < (1 << 64):
        raise FormatError("integer out of range")
    out = bytearray()
    while value >= 128:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)

def framed(value):
    return encode_u(len(value)) + value

def tree_digest(entries):
    """Hash (path bytes, type, mode, content digest or link target)."""
    import hashlib
    encoded = bytearray(b"PRUST-TREE-02\0")
    encoded.extend(encode_u(len(entries)))
    previous = None
    for path, kind, mode, value in entries:
        if not path or b"\0" in path or any(x in (b"", b".", b"..") for x in path.split(b"/")):
            raise FormatError("invalid path")
        if previous is not None and previous >= path:
            raise FormatError("path order")
        if kind not in (0, 1, 2) or not 0 <= mode <= 4095:
            raise FormatError("entry type or mode")
        if (kind == 0 and len(value) != 32) or (kind == 1 and value != b""):
            raise FormatError("invalid entry value")
        if kind == 2 and (not value or b"\0" in value):
            raise FormatError("invalid link target")
        encoded.extend(framed(path))
        encoded.extend(encode_u(kind))
        encoded.extend(encode_u(mode & 0o111))
        if kind == 0:
            encoded.extend(value)
        elif kind == 2:
            encoded.extend(framed(value))
        previous = path
    return hashlib.sha256(encoded).digest()


def read_container(data, max_sections=4096):
    """Read and authenticate the directory; payload semantics are not yet decoded."""
    import hashlib
    r = Reader(data)
    if r.take(8) != b"PRUST02\0":
        raise FormatError("magic")
    major, minor = r.u(), r.u()
    if major != 0 or minor < 2:
        raise FormatError("version")
    rustc, ra = r.text(), r.text()
    kinds = r.u()
    digest = r.take(32)
    exclusion_count = r.u()
    if exclusion_count > len(data):
        raise FormatError("exclusion count")
    exclusions = [r.bytes() for _ in range(exclusion_count)]
    if any(not p or b"\0" in p or any(c in (b"", b".", b"..") for c in p.split(b"/")) for p in exclusions):
        raise FormatError("exclusion path")
    if any(a >= b for a, b in zip(exclusions, exclusions[1:])):
        raise FormatError("exclusion order")
    context_count = r.u()
    if context_count == 0 or context_count > len(data):
        raise FormatError("context count")
    contexts = []
    for _ in range(context_count):
        start = r.pos
        target = r.text()
        if not target or any(not x or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in x) for x in target.split("-")):
            raise FormatError("target")
        flags = r.u()
        if flags & ~31:
            raise FormatError("context flags")
        for _ in range(2):
            count = r.u()
            if count > len(data):
                raise FormatError("context list count")
            values = [r.bytes() for _ in range(count)]
            if any(not value for value in values) or any(a >= b for a, b in zip(values, values[1:])):
                raise FormatError("context values")
            try:
                for value in values:
                    value.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise FormatError("context UTF-8") from exc
        contexts.append((bytes(r.data[start:r.pos]), flags))
    if any(a[0] >= b[0] for a, b in zip(contexts, contexts[1:])):
        raise FormatError("context order")
    if any((flags & 18) != (contexts[0][1] & 18) for _, flags in contexts):
        raise FormatError("context options")
    count = r.u()
    if count > max_sections:
        raise FormatError("section limit")
    entries = []
    for _ in range(count):
        entries.append((r.u(), r.u(), r.u(), r.u(), r.take(32)))
    current = r.pos
    previous = 0
    sections = {}
    for kind, flags, offset, length, expected in entries:
        if kind <= previous or kind == 1 or flags & ~1:
            raise FormatError("directory ordering or flags")
        if 2 <= kind <= 14 and flags != (0 if kind == 13 else 1):
            raise FormatError("section flags")
        if kind > 14 and flags & 1:
            raise FormatError("unknown critical section")
        if offset != current or length > len(data) - current:
            raise FormatError("section bounds")
        value = bytes(r.data[current:current+length])
        if hashlib.sha256(value).digest() != expected:
            raise FormatError("section hash")
        sections[kind] = value
        previous, current = kind, current + length
    if current != len(data) or not set(range(2, 13)).union({14}).issubset(sections):
        raise FormatError("missing section or trailing bytes")
    return {"rustc": rustc, "ra": ra, "kinds": kinds, "tree_digest": digest,
            "exclusions": exclusions, "contexts": contexts, "sections": sections}


def bounded_count(r):
    n = r.u()
    if n > len(r.data) - r.pos:
        raise FormatError("count exceeds remaining input")
    return n

def read_string_pool(data):
    r = Reader(data)
    result = []
    for _ in range(bounded_count(r)):
        value = r.bytes()
        try:
            value.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FormatError("invalid pool UTF-8") from exc
        if result and result[-1] >= value:
            raise FormatError("string pool order")
        result.append(value)
    r.finish()
    return result

def read_blob_store(data, max_blob_bytes=(1 << 30)):
    """Decode blobs under a cumulative uncompressed byte budget."""
    import hashlib
    r = Reader(data)
    result = []
    previous = None
    remaining = max_blob_bytes
    if remaining < 0:
        raise FormatError("blob resource limit")
    for _ in range(bounded_count(r)):
        digest = r.take(32)
        length, count = r.u(), r.u()
        if length > remaining:
            raise FormatError("blob resource limit")
        remaining -= length
        expected_count = length // 1048576 + bool(length % 1048576)
        if count != expected_count or count > (len(r.data) - r.pos) // 33:
            raise FormatError("blob chunk count")
        chunks = []
        for i in range(count):
            chunk_hash = r.take(32)
            chunk = r.bytes()
            expected_size = min(1048576, length - i * 1048576)
            if len(chunk) != expected_size or hashlib.sha256(chunk).digest() != chunk_hash:
                raise FormatError("blob chunk size or hash")
            chunks.append(chunk)
        blob = b"".join(chunks)
        if len(blob) != length or hashlib.sha256(blob).digest() != digest:
            raise FormatError("blob hash or length")
        key = (digest, blob)
        if previous is not None and previous >= key:
            raise FormatError("blob order or duplicate")
        previous = key
        result.append(blob)
    r.finish()
    return result

def read_file_table(data, blobs):
    """Return raw metadata; L1/L2 content validation is deferred to their decoder."""
    import hashlib
    r = Reader(data)
    entries, by_path = [], {}
    for _ in range(bounded_count(r)):
        path, kind, mode = r.bytes(), r.u(), r.u()
        components = path.split(b"/")
        if not path or b"\0" in path or any(c in (b"", b".", b"..") for c in components):
            raise FormatError("invalid path")
        if entries and entries[-1]["path"] >= path:
            raise FormatError("file path order")
        if len(components) > 1 and by_path.get(b"/".join(components[:-1])) != 1:
            raise FormatError("missing directory parent")
        if kind not in (0, 1, 2) or mode > 4095:
            raise FormatError("file type or mode")
        entry = {"path": path, "kind": kind, "mode": mode}
        if kind == 0:
            level, edition, ref = r.u(), r.u(), r.u()
            digest = r.take(32)
            if level > 2 or edition > 4:
                raise FormatError("file level or edition")
            if level == 0:
                if ref >= len(blobs) or hashlib.sha256(blobs[ref]).digest() != digest:
                    raise FormatError("blob reference or content hash")
                entry["content"] = blobs[ref]
            elif ref != 0:
                raise FormatError("nonzero structured reference")
            entry.update(level=level, edition=edition, content_ref=ref, content_hash=digest)
        elif kind == 2:
            target = r.bytes()
            if not target or b"\0" in target:
                raise FormatError("invalid link target")
            entry["target"] = target
        entries.append(entry)
        by_path[path] = kind
    r.finish()
    return entries

def file_table_digest(entries):
    return tree_digest([(e["path"], e["kind"], e["mode"],
                         e["content_hash"] if e["kind"] == 0 else
                         e["target"] if e["kind"] == 2 else b"") for e in entries])


def _token_kinds():
    ranges = "2-5,13,24-26,28-29,31-32,34-35,38,41-44,46-47,50,53,57-58,60-63,67,70-74,77-83,85,87,89-90,96-98,100-101,103,107,110,112,115-118,121,123,127,130-135,139-140,143,147,152-157,162,165,172-173,175-176,178-180,182,185,187-190,192,194-195,197-199,213-221,223-224,226-228,231-232,242,248,251-256,258-266,270-271,273,275,277-281,286-287,290,297,303,305,308-309,311,314,319,323,326-327,330,332,335"
    out = set()
    for item in ranges.split(","):
        a, *b = item.split("-")
        out.update(range(int(a), int(b[0]) + 1 if b else int(a) + 1))
    return frozenset(out)

_TOKEN_KINDS = _token_kinds()
_BOTH_KINDS = frozenset((91, 334))
_FORBIDDEN_KINDS = frozenset((88, 284, 333))

def _kind_ok(kind, token):
    if not 1 <= kind <= 335 or kind in _FORBIDDEN_KINDS:
        return False
    return kind in _BOTH_KINDS or ((kind in _TOKEN_KINDS) == token)

def _read_chunks(data, pool, entries, level, max_records=10000000, output_budget=None):
    import hashlib
    r = Reader(data)
    count = bounded_count(r)
    expected = [i for i, entry in enumerate(entries) if entry["kind"] == 0 and entry["level"] == level]
    if count != len(expected):
        raise FormatError("chunk count does not match file levels")
    result = {}
    for file_id in expected:
        if r.u() != file_id:
            raise FormatError("chunk file id or order")
        n = bounded_count(r)
        if n > max_records:
            raise FormatError("record limit")
        pieces = []
        stack = []
        if level == 2 and n == 0:
            raise FormatError("missing CST root")
        for index in range(n):
            if level == 2:
                tag, kind, arg = r.u(), r.u(), r.u()
                if tag not in (0, 1) or not _kind_ok(kind, tag == 1):
                    raise FormatError("CST tag or kind")
                if index == 0:
                    if tag != 0:
                        raise FormatError("CST root must be node")
                else:
                    while stack and stack[-1] == 0:
                        stack.pop()
                    if not stack:
                        raise FormatError("multiple CST roots")
                    stack[-1] -= 1
                if tag == 0:
                    if arg > n - index - 1:
                        raise FormatError("CST child count")
                    stack.append(arg)
                    continue
            else:
                kind, arg = r.u(), r.u()
                if not _kind_ok(kind, True):
                    raise FormatError("token kind")
            if arg >= len(pool):
                raise FormatError("string reference")
            piece = pool[arg]
            if output_budget is not None:
                if len(piece) > output_budget[0]:
                    raise FormatError("output resource limit")
                output_budget[0] -= len(piece)
            pieces.append(piece)
        if level == 2 and any(stack):
            raise FormatError("incomplete CST")
        content = b"".join(pieces)
        if hashlib.sha256(content).digest() != entries[file_id]["content_hash"]:
            raise FormatError("file content hash")
        result[file_id] = content
    r.finish()
    return result

def decode_package(data, max_sections=4096, max_records=10000000, max_output_bytes=(1 << 30)):
    """Decode core tree sections; semantic/index section validation is pending."""
    container = read_container(data, max_sections=max_sections)
    if container["kinds"] < 1:
        raise FormatError("unsupported kind table version")
    sections = container["sections"]
    pool = read_string_pool(sections[2])
    if max_output_bytes < 0:
        raise FormatError("output resource limit")
    blobs = read_blob_store(sections[3], max_blob_bytes=max_output_bytes)
    entries = read_file_table(sections[4], blobs)
    validate_exclusions(entries, container["exclusions"])
    budget = [max_output_bytes]
    for entry in entries:
        if entry["kind"] == 0 and entry["level"] == 0:
            size = len(entry["content"])
            if size > budget[0]:
                raise FormatError("output resource limit")
            budget[0] -= size
    l2 = _read_chunks(sections[5], pool, entries, 2, max_records, budget)
    l1 = _read_chunks(sections[6], pool, entries, 1, max_records, budget)
    for file_id, content in list(l1.items()) + list(l2.items()):
        entries[file_id]["content"] = content
    if file_table_digest(entries) != container["tree_digest"]:
        raise FormatError("tree digest")
    validate_sections_7_10(sections, entries, pool, container["contexts"])
    return {"entries": entries, "tree_digest": container["tree_digest"],
            "container": container}


def framed_records(data):
    r = Reader(data)
    result = []
    for _ in range(bounded_count(r)):
        result.append(Reader(r.bytes()))
    r.finish()
    return result

def _reference(i, values, label):
    if i >= len(values):
        raise FormatError(label + " reference")
    return values[i]

def _file(i, entries):
    entry = _reference(i, entries, "file")
    if entry["kind"] != 0:
        raise FormatError("reference is not a file")
    return entry

def _span(r, entry):
    start, end = r.u(), r.u()
    if start > end or end > len(entry["content"]):
        raise FormatError("span")
    return (start, end)

def _ordered(keys, key):
    if keys and keys[-1] >= key:
        raise FormatError("record order or duplicate")
    keys.append(key)

def _cst_spans(data, pool):
    r = Reader(data)
    result = {}
    for _ in range(bounded_count(r)):
        fid, count = r.u(), bounded_count(r)
        records, stack, position = [], [], 0
        for _ in range(count):
            tag, kind, arg = r.u(), r.u(), r.u()
            while stack and stack[-1][1] == 0:
                idx, _ = stack.pop()
                records[idx] = (0, records[idx][1], position)
            if stack:
                stack[-1][1] -= 1
            start = position
            if tag == 1:
                position += len(_reference(arg, pool, "string"))
            records.append((tag, start, position))
            if tag == 0:
                stack.append([len(records)-1, arg])
        while stack:
            idx, left = stack.pop()
            if left:
                raise FormatError("unfinished CST")
            records[idx] = (0, records[idx][1], position)
        result[fid] = records
    r.finish()
    return result

def validate_struct_index(data, entries, cst):
    keys = []
    for r in framed_records(data):
        fid, ordinal = r.u(), r.u()
        entry = _file(fid, entries)
        span = _span(r, entry)
        cls, flags = r.u(), r.u()
        r.finish()
        _ordered(keys, (fid, ordinal, cls))
        if entry["level"] != 2 or fid not in cst:
            raise FormatError("struct target level")
        tag, start, end = _reference(ordinal, cst[fid], "CST")
        if cls > 13 or (tag != 0 and cls != 8) or span != (start, end):
            raise FormatError("struct class or span")
        if flags != (3 if cls in (1,3,4,5,6,7,8,9,10,11,12) else 0):
            raise FormatError("struct flags")

def validate_manifests(data, entries, pool):
    keys = []
    for r in framed_records(data):
        fid, kind = r.u(), r.u()
        entry = _file(fid, entries)
        if kind > 3:
            raise FormatError("manifest kind")
        _ordered(keys, fid)
        members = []
        for _ in range(bounded_count(r)):
            name = _reference(r.u(), pool, "string")
            start, end = _span(r, entry)
            value = r.u()
            if value > 4:
                raise FormatError("manifest value kind")
            _ordered(members, (name, start, end))
        r.finish()

def validate_symbols(data, entries, pool, contexts, cst, token_counts):
    keys = []
    for r in framed_records(data):
        context, sid, kind = r.u(), r.u(), r.u()
        _reference(context, contexts, "context")
        _reference(r.u(), pool, "string")
        _reference(r.u(), pool, "string")
        f, pos, scope = r.u(), r.u(), r.u()
        vis, cfg, flags, origin = r.u(), r.u(), r.u(), r.u()
        r.finish()
        _ordered(keys, (context, sid))
        if kind > 38 or vis > 2 or cfg > 2 or flags & ~31 or origin > 2 or bool(f) != bool(pos):
            raise FormatError("symbol fields")
        if f:
            fid, ordinal = f-1, pos-1
            entry = _file(fid, entries)
            if origin == 2 or entry["level"] == 0:
                raise FormatError("symbol definition level")
            if entry["level"] == 2:
                tag, _, _ = _reference(ordinal, cst.get(fid, []), "definition")
                if tag != 0:
                    raise FormatError("symbol definition is token")
            elif ordinal >= token_counts.get(fid, 0):
                raise FormatError("token definition")


def validate_project(data, entries, pool):
    groups = [[] for _ in range(6)]
    keys = []
    for r in framed_records(data):
        tag, ident = r.u(), r.u()
        if tag > 5 or ident != len(groups[tag]):
            raise FormatError("project tag or id")
        _ordered(keys, (tag, ident))
        if tag == 0:
            name = _reference(r.u(), pool, "string")
            version = _reference(r.u(), pool, "string")
            manifest = _file(r.u(), entries)
            edition = r.u()
            if edition > 4: raise FormatError("edition")
            record = (manifest["path"], name, version)
            source = (manifest["path"],)
        elif tag == 1:
            pkg, kind = r.u(), r.u()
            parent = _reference(pkg, groups[0], "package")
            name = _reference(r.u(), pool, "string")
            root = _file(r.u(), entries)
            edition = r.u()
            if kind > 5 or edition > 4: raise FormatError("target fields")
            source = (parent[0][0], kind, name, root["path"])
            record = source
        elif tag == 2:
            pkg = _reference(r.u(), groups[0], "package")
            name = _reference(r.u(), pool, "string")
            members = []
            for _ in range(bounded_count(r)):
                _ordered(members, _reference(r.u(), pool, "string"))
            source = (pkg[0][0], name)
            record = source
        elif tag == 3:
            pkg = _reference(r.u(), groups[0], "package")
            name = _reference(r.u(), pool, "string")
            target = r.u()
            if target: _reference(target-1, groups[0], "package")
            path = _reference(r.u(), pool, "string")
            source = (pkg[0][0], name, path)
            record = source
        elif tag == 4:
            entry = _file(r.u(), entries)
            target = _reference(r.u(), groups[1], "target")
            path = _reference(r.u(), pool, "string")
            source = (entry["path"], target[0], path)
            record = source
        else:
            entry = _file(r.u(), entries)
            start, end = _span(r, entry)
            kind, target = r.u(), r.u()
            if kind > 5: raise FormatError("link kind")
            if target: _reference(target-1, entries, "file")
            arg = _reference(r.u(), pool, "string")
            source = (entry["path"], start, end, kind, arg)
            record = source
        r.finish()
        if groups[tag] and groups[tag][-1][0] >= source:
            raise FormatError("project source order")
        groups[tag].append((source, record))
    return groups


def validate_sections_7_10(sections, entries, pool, contexts):
    cst = _cst_spans(sections[5], pool)
    r = Reader(sections[6])
    token_counts = {}
    for _ in range(bounded_count(r)):
        fid, n = r.u(), bounded_count(r)
        token_counts[fid] = n
        for _ in range(n):
            r.u(); r.u()
    r.finish()
    validate_struct_index(sections[7], entries, cst)
    validate_macro_arguments(sections[7], sections[5], cst)
    validate_project(sections[8], entries, pool)
    validate_manifests(sections[9], entries, pool)
    validate_manifest_coverage(sections[9], entries)
    validate_symbols(sections[10], entries, pool, contexts, cst, token_counts)
    sema = bool(contexts[0][1] & 2)
    if not sema and (framed_records(sections[10]) or framed_records(sections[11]) or framed_records(sections[12]) or 13 in sections):
        raise FormatError("semantic sections present without semantics")
    tokens = _token_spans(sections[5], pool, True)
    tokens.update(_token_spans(sections[6], pool, False))
    symbols = _symbols_by_context(sections[10])
    validate_occurrences(sections[11], entries, contexts, tokens, symbols)
    validate_scopes(sections[12], entries, contexts, symbols)
    if 13 in sections:
        validate_cache(sections[13], entries, pool, contexts)
    unknown = _unknown_positions(sections[5], 2) | _unknown_positions(sections[6], 1)
    validate_report(sections[14], entries, pool, sema, unknown)


def _token_spans(data, pool, cst_mode):
    r = Reader(data)
    result = {}
    for _ in range(bounded_count(r)):
        fid, n = r.u(), bounded_count(r)
        position, tokens = 0, []
        for _ in range(n):
            tag = r.u() if cst_mode else 1
            kind, arg = r.u(), r.u()
            if tag == 1:
                end = position + len(_reference(arg, pool, "string"))
                tokens.append((position, end, kind))
                position = end
        result[fid] = tokens
    r.finish()
    return result

def _symbols_by_context(data):
    symbols = {}
    for r in framed_records(data):
        context, sid = r.u(), r.u()
        for _ in range(5): r.u()  # kind, name, path, definition file and ordinal
        scope = r.u()
        for _ in range(4): r.u()
        r.finish()
        symbols[(context, sid)] = scope - 1 if scope else None
    return symbols

def validate_occurrences(data, entries, contexts, tokens, symbols):
    keys = []
    for r in framed_records(data):
        ctx, fid, ordinal = r.u(), r.u(), r.u()
        _reference(ctx, contexts, "context")
        entry = _file(fid, entries)
        start, end = _span(r, entry)
        tag, binding, role, flags = r.u(), r.u(), r.u(), r.u()
        r.finish()
        _ordered(keys, (ctx, fid, ordinal, start, end, role))
        if entry["level"] == 0 or tag > 1 or role > 16 or flags & ~15:
            raise FormatError("occurrence fields")
        first, last, _ = _reference(ordinal, tokens.get(fid, []), "token")
        if start < first or end > last:
            raise FormatError("occurrence token span")
        if (tag == 0 and (ctx, binding) not in symbols) or (tag == 1 and binding > 9):
            raise FormatError("occurrence binding")

def validate_scopes(data, entries, contexts, symbols):
    groups, keys, memberships = {}, [], {}
    for r in framed_records(data):
        ctx, sid, parent, fid = r.u(), r.u(), r.u(), r.u()
        _reference(ctx, contexts, "context")
        entry = _file(fid, entries)
        span = _span(r, entry)
        kind = r.u()
        if kind > 6: raise FormatError("scope kind")
        group = groups.setdefault(ctx, [])
        if sid != len(group) or (parent and parent-1 >= sid):
            raise FormatError("scope id or parent")
        if parent:
            pfid, pspan, _, _ = group[parent-1]
            if fid == pfid and (span[0] < pspan[0] or span[1] > pspan[1]):
                raise FormatError("scope span")
        _ordered(keys, (ctx, sid))
        members = []
        for _ in range(bounded_count(r)):
            member = r.u()
            _ordered(members, member)
            if (ctx, member) not in symbols or symbols[(ctx, member)] != sid:
                raise FormatError("scope membership")
            memberships[(ctx, member)] = sid
        pairs = []
        for _ in range(bounded_count(r)):
            pair = (r.u(), r.u())
            _ordered(pairs, pair)
            if any((ctx, v) not in symbols for v in pair):
                raise FormatError("shadow reference")
        r.finish()
        group.append((fid, span, parent, kind))
    for ctx, group in groups.items():
        children = {}
        for sid, (fid, span, parent, kind) in enumerate(group):
            key = (entries[fid]["path"], span[0], span[1], kind)
            children.setdefault(parent, []).append((key, sid))
        for siblings in children.values():
            if any(a[0] >= b[0] for a, b in zip(siblings, siblings[1:])):
                raise FormatError("scope sibling order")
        traversal, stack = [], list(reversed(children.get(0, [])))
        while stack:
            _, sid = stack.pop()
            traversal.append(sid)
            stack.extend(reversed(children.get(sid + 1, [])))
        if traversal != list(range(len(group))):
            raise FormatError("scope preorder")
    for key, scope in symbols.items():
        if scope is not None and memberships.get(key) != scope:
            raise FormatError("symbol scope reciprocity")
    return groups

def validate_cache(data, entries, pool, contexts):
    r = Reader(data)
    version = r.u()
    if version != 1:
        return
    records = framed_records(r.take(len(r.data) - r.pos))
    keys = []
    for item in records:
        ctx, tag, fid = item.u(), item.u(), item.u()
        _reference(ctx, contexts, "context")
        if tag > 3: raise FormatError("cache tag")
        span = _span(item, _file(fid, entries))
        value = _reference(item.u(), pool, "string")
        item.finish()
        _ordered(keys, (ctx, tag, fid, span[0], span[1], value))


def _unknown_positions(data, level):
    r = Reader(data)
    result = set()
    for _ in range(bounded_count(r)):
        fid, n = r.u(), bounded_count(r)
        token_ordinal = 0
        for ordinal in range(n):
            tag = r.u() if level == 2 else 1
            kind, arg = r.u(), r.u()
            if kind == 334:
                result.add((fid, level, 0 if tag == 0 else 1, ordinal if tag == 0 else token_ordinal))
            if tag == 1: token_ordinal += 1
    r.finish()
    return result

def validate_report(data, entries, pool, sema, unknown):
    keys, reported_l0, reported_unknown = [], set(), set()
    for r in framed_records(data):
        tag = r.u()
        if tag == 0:
            fid, old, new, reason, offset = r.u(), r.u(), r.u(), r.u(), r.u()
            entry = _file(fid, entries)
            if (old, new) not in ((2,1),(2,0),(1,0)) or reason > 5 or (offset and offset-1 > len(entry["content"])):
                raise FormatError("downgrade report")
            key = (tag, fid, old, new, reason, offset)
        elif tag == 1:
            path, kind = r.bytes(), r.u()
            if not path or b"\0" in path or any(c in (b"",b".",b"..") for c in path.split(b"/")) or kind > 2:
                raise FormatError("special file report")
            key = (tag, path, kind)
        elif tag == 2:
            reason, count = r.u(), r.u()
            if reason > 9: raise FormatError("report reason")
            key = (tag, reason, count)
        elif tag == 3:
            tool, version = r.u(), r.u()
            _reference(tool, pool, "string"); _reference(version, pool, "string")
            key = (tag, tool, version)
        elif tag == 4:
            a, b = r.u(), r.u()
            x, y = _reference(a, entries, "file"), _reference(b, entries, "file")
            if a >= b or x["path"].lower() != y["path"].lower():
                raise FormatError("case collision report")
            key = (tag, a, b)
        elif tag == 5:
            fid, reason = r.u(), r.u()
            entry = _file(fid, entries)
            if not sema or reason != 7 or entry["level"] != 0 or not entry["path"].endswith(b".rs"):
                raise FormatError("L0 report")
            reported_l0.add(fid)
            key = (tag, fid, reason)
        elif tag == 6:
            fid, level, position_kind, ordinal = r.u(), r.u(), r.u(), r.u()
            value = (fid, level, position_kind, ordinal)
            if value not in unknown: raise FormatError("unknown kind report")
            reported_unknown.add(value)
            key = (tag,) + value
        else:
            raise FormatError("report tag")
        r.finish()
        _ordered(keys, key)
    expected_l0 = {i for i,e in enumerate(entries) if e["kind"] == 0 and e["level"] == 0 and e["path"].endswith(b".rs")} if sema else set()
    if reported_l0 != expected_l0 or reported_unknown != unknown:
        raise FormatError("missing import report")


def validate_macro_arguments(index_data, cst_data, cst):
    """Check ancestry and non-overlap; expression parsing remains outside this check."""
    parents = {}
    r = Reader(cst_data)
    for _ in range(bounded_count(r)):
        fid, count = r.u(), bounded_count(r)
        stack, p = [], []
        for ordinal in range(count):
            while stack and stack[-1][1] == 0: stack.pop()
            p.append(stack[-1][0] if stack else None)
            if stack: stack[-1][1] -= 1
            tag, kind, arg = r.u(), r.u(), r.u()
            if tag == 0: stack.append([ordinal, arg])
        parents[fid] = p
    r.finish()
    macro, arguments = set(), []
    for rec in framed_records(index_data):
        fid, ordinal, start, end, cls, flags = (rec.u() for _ in range(6))
        rec.finish()
        if cls == 2: macro.add((fid, ordinal))
        if cls == 13: arguments.append((fid, ordinal, start, end))
    owners = {}
    for fid, ordinal, start, end in arguments:
        if start == end: raise FormatError("empty macro argument")
        parent = _reference(ordinal, parents.get(fid, []), "CST parent")
        while parent is not None and (fid, parent) not in macro:
            parent = parents[fid][parent]
        if parent is None: raise FormatError("macro argument without owner")
        owners.setdefault((fid, parent), []).append((start, end))
    for spans in owners.values():
        spans.sort()
        if any(a[1] > b[0] for a,b in zip(spans, spans[1:])):
            raise FormatError("overlapping macro arguments")

def validate_manifest_coverage(data, entries):
    found = {}
    for rec in framed_records(data):
        fid, kind = rec.u(), rec.u()
        found[fid] = kind
    for fid, entry in enumerate(entries):
        if entry["kind"] != 0: continue
        path = entry["path"]
        name = path.split(b"/")[-1]
        kind = (0 if name == b"Cargo.toml" else 1 if name == b"Cargo.lock" else
                2 if path in (b".cargo/config", b".cargo/config.toml") or path.endswith((b"/.cargo/config", b"/.cargo/config.toml")) else
                3 if name in (b"rust-toolchain", b"rust-toolchain.toml") else None)
        if kind is not None and found.get(fid) != kind:
            raise FormatError("manifest missing or kind mismatch")
        if fid in found and found[fid] != kind:
            raise FormatError("manifest file path mismatch")


def validate_exclusions(entries, exclusions):
    for entry in entries:
        path = entry["path"]
        for excluded in exclusions:
            if path == excluded or path.startswith(excluded + b"/"):
                raise FormatError("excluded path present")
