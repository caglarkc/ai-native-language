# Two-context semantic section profile

Synthetic manual wire records only; not a full package, semantic analyzer result, or BLAKE3 identity proof. Symbol ID 0 is a framing placeholder independently repeated in contexts 0 and 1. Both refer to F0 `a.rs`, content `61`, CST SOURCE_FILE→FN→IDENT, node ordinal 1, token ordinal 0, scope 0 in their own context. All values below are literal independently chosen bytes; no decoder output was used.

| Section | exact bytes | byte framing and links |
|---|---|---|
| cst | `01 00 03 00 8d 02 01 00 66 01 01 76 00` | total [0,13), record count at byte 0; file 0, three preorder records. |
| symbols | `02 0c 00 00 00 00 00 01 02 01 00 00 00 00 0c 01 00 00 00 00 01 02 01 00 00 00 00` | total [0,27), record count at byte 0; two framed records, contexts 0 and 1, lengths at byte 1 and byte 14. |
| scopes | `02 0a 00 00 00 00 00 01 00 01 00 00 0a 01 00 00 00 00 01 00 01 00 00` | total [0,23), record count at byte 0; two framed records, contexts 0 and 1, lengths at byte 1 and byte 12. |
| occurrences | `02 09 00 00 00 00 01 00 00 01 00 09 01 00 00 00 01 00 00 01 00` | total [0,21), record count at byte 0; two framed records, contexts 0 and 1, lengths at byte 1 and byte 11. |

Each context has symbol 0 with definition F0/node1 and scope0; each scope0 contains its own symbol0; each occurrence binds its context’s symbol0 with span [0,1). Negatives remove context-1 symbol from the checker mapping (expected occurrence binding and scope membership) or remove the context-1 scope membership while retaining its symbol (expected reciprocity). These are record-level validator tests; they do not validate complete packet header contexts, nor derive semantic IDs.

JSON Git-file SHA-256 `50602036d9892465a32b3fa7a46d2ba8d95676f7d69777a5998ee9d8ad49346c`; test Git-file SHA-256 `4a00eb9c5f4c16c58c69e7fd4bd1a2b6b323abb415669958a793a98ac8460228`. Original synthetic repository contribution; repository license applies; no separate grant asserted. No new spec question identified for this structural profile.
