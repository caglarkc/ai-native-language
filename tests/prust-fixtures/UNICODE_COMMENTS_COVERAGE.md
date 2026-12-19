# DN-23 Unicode and comment coverage (in progress)

Names below refer to `unicode/<name>` or `comments/<name>`. Each recipe supplies exact source bytes; spans are zero-based UTF-8 byte offsets. Results are expectations, not converter evidence.

| PLAN §9.3 | Fixtures |
| --- | --- |
| Turkish identifiers | turkish-lower, turkish-upper, turkish-dotless |
| Chinese, Arabic RTL | chinese-function, arabic-function |
| combining marks and NFC/NFD | combining-sequence, nfc-identifier, nfd-identifier |
| mixed script confusables | mixed-latin-cyrillic, mixed-latin-greek |
| emoji string and comments | comments/line-emoji, comments/doc-comment-unicode, literals/string-emoji |
| additional identifier contexts | unicode-struct, unicode-enum, unicode-field, unicode-trait, unicode-type-alias, unicode-constant, unicode-local, unicode-parameter, unicode-lifetime |
| nested block comments | block-nested, block-double-nested |
| doc forms | outer-line-doc, inner-line-doc, outer-block-doc, inner-block-doc, doc-attribute, doc-include |
| doc links | doc-link-self, doc-link-unresolved |

Semantic context and exact chosen representation still require runtime verification; byte spans and source preservation are separate from a resolved semantic graph. No Unicode normalization of stored source bytes is permitted. A comment-only case does not imply macro expansion or compiler execution.

All 24 Unicode expectations state nominal valid L2 and hand-selected declaration/use byte spans and roles. Source bytes remain exact for NFC/NFD; no assertion that source is normalized is made. Parser and semantic verification remain pending.

Comment/doc quality: 24 records now specify source representation, opaque attributes where applicable, selected definition/doc-link byte spans or an explicit no-definition reason. Documentation include assets are L0 and macros are not expanded. Parser and semantic results remain untested.
