# DN-23 literals and edition coverage

Literal fixtures preserve exact input bytes and record a construct-specific rationale; edition fixtures carry their explicit edition. These are hand expectations, not converter results. Primary categories are `literals/` and `editions/`; one fixture is counted only in its primary category.

| PLAN §9.3 topic | Representative fixture names |
| --- | --- |
| raw strings, multiple # | literals/raw-zero, raw-one, raw-two, raw-three, raw-multiline, raw-backslash |
| byte and C strings | literals/byte-string, byte-escape, raw-byte, c-string, c-string-escape, raw-c-string |
| character escapes | literals/char-escape, char-unicode-escape, char-quote, byte-char-null |
| suffixes and bases | literals/integer-decimal-suffix, integer-separated, integer-hex, integer-octal, integer-binary |
| floats | literals/float-trailing-dot, float-exponent-suffix, float-negative-exp, float-underscores |
| emoji string | literals/string-emoji |
| tuple indices | editions/2021-tuple-index-chain, 2024-tuple-index-chain |
| reserved prefixes | editions/2018-reserved-prefix, 2021-reserved-prefix |
| `gen` keyword | editions/2021-gen-identifier, 2024-gen-reserved, 2024-raw-gen |
| raw lifetime | editions/2021-raw-lifetime, 2024-raw-lifetime |
| legacy identifiers, bare trait, try! | editions/2015-async-name, 2015-dyn-name, 2015-try-name, 2015-bare-trait, 2015-try-macro |

Individual parser acceptance, error codes, semantic graph, opacity, and literal interpretation remain subject to converter/runtime testing. Materialization does not validate any of those claims. Some lexical distinctions may be represented as the same parser outcome; count no test as a pass until a relevant oracle executes.

All 24 edition expectations now state valid syntax versus intentional parse error, expected L2 for valid cases, and selected hand-authored symbol/occurrence byte spans. Full binding graphs and parser execution remain unverified.

All 43 literal expectations state nominal valid L2 and the single f definition span; exact source bytes are retained. Parser verification remains pending.
