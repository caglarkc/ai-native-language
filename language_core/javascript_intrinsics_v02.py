"""Known string-named own properties of the modeled ECMAScript prototypes.

Their descriptors are still opaque: callers may skip a prototype only when a
key cannot be one of these properties. Symbol properties need separate handling.
This catalog is a fixed source profile, not a claim about future ECMAScript APIs.
"""

# hasInstance and newer disposal symbols remain guarded until their intrinsic
# prototype behavior is modeled across the supported realm profiles.
JS_WELL_KNOWN_SYMBOL_NAMES = ('toPrimitive', 'toStringTag', 'asyncIterator', 'isConcatSpreadable', 'match', 'matchAll', 'replace', 'search', 'species', 'split', 'unscopables')

PRIMITIVE_PROTOTYPE_NAMES = {
    'String': ('length constructor anchor at big blink bold charAt charCodeAt codePointAt concat endsWith fontcolor fontsize fixed includes indexOf isWellFormed italics lastIndexOf link localeCompare match matchAll normalize padEnd padStart repeat replace replaceAll search slice small split strike sub substr substring sup startsWith toString toWellFormed trim trimStart trimLeft trimEnd trimRight toLocaleLowerCase toLocaleUpperCase toLowerCase toUpperCase valueOf').split(),
    'Number': 'constructor toExponential toFixed toPrecision toString valueOf toLocaleString'.split(),
    'Boolean': 'constructor toString valueOf'.split(),
    'BigInt': 'constructor toLocaleString toString valueOf'.split(),
    'Symbol': 'constructor description toString valueOf'.split(),
    'Array': 'length constructor at concat copyWithin entries every fill filter find findIndex findLast findLastIndex flat flatMap forEach includes indexOf join keys lastIndexOf map pop push reduce reduceRight reverse shift slice some sort splice toLocaleString toReversed toSorted toSpliced toString unshift values with'.split(),
    'DateConstructor': 'parse now UTC'.split(),
    'Date': 'constructor getDate getDay getFullYear getHours getMilliseconds getMinutes getMonth getSeconds getTime getTimezoneOffset getUTCDate getUTCDay getUTCFullYear getUTCHours getUTCMilliseconds getUTCMinutes getUTCMonth getUTCSeconds getYear setDate setFullYear setHours setMilliseconds setMinutes setMonth setSeconds setTime setUTCDate setUTCFullYear setUTCHours setUTCMilliseconds setUTCMinutes setUTCMonth setUTCSeconds setYear toDateString toISOString toJSON toLocaleDateString toLocaleString toLocaleTimeString toString toTimeString toUTCString toGMTString valueOf'.split(),
    'ArrayIterator': ['next'],
    'StringIterator': ['next'],
    'Iterator': [],
}
PRIMITIVE_PROTOTYPE_KEYS = {kind: frozenset(tuple(map(ord, name)) for name in names) for kind, names in PRIMITIVE_PROTOTYPE_NAMES.items()}

# Initial string-key order of the supported Date prototype profile (including
# the legacy Annex B methods). Unmodeled methods remain opaque on access.
DATE_PROTOTYPE_OWN_STRING_ORDER = (
    "constructor toString toDateString toTimeString toISOString toUTCString toGMTString "
    "getDate setDate getDay getFullYear setFullYear getHours setHours "
    "getMilliseconds setMilliseconds getMinutes setMinutes getMonth setMonth "
    "getSeconds setSeconds getTime setTime getTimezoneOffset getUTCDate setUTCDate "
    "getUTCDay getUTCFullYear setUTCFullYear getUTCHours setUTCHours "
    "getUTCMilliseconds setUTCMilliseconds getUTCMinutes setUTCMinutes "
    "getUTCMonth setUTCMonth getUTCSeconds setUTCSeconds valueOf getYear setYear "
    "toJSON toLocaleString toLocaleDateString toLocaleTimeString"
).split()

# Standard function metadata for the materialized Date method profile.
DATE_METHOD_ARITY = {name: 0 for name in DATE_PROTOTYPE_OWN_STRING_ORDER if name not in ('constructor', 'toGMTString')}
DATE_METHOD_ARITY.update({
    'setDate': 1, 'setFullYear': 3, 'setHours': 4, 'setMilliseconds': 1,
    'setMinutes': 3, 'setMonth': 2, 'setSeconds': 2, 'setTime': 1,
    'setUTCDate': 1, 'setUTCFullYear': 3, 'setUTCHours': 4,
    'setUTCMilliseconds': 1, 'setUTCMinutes': 3, 'setUTCMonth': 2,
    'setUTCSeconds': 2, 'setYear': 1, 'toJSON': 1, 'toPrimitive': 1,
})
