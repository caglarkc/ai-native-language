"""Known string-named own properties of the modeled ECMAScript prototypes.

Their descriptors are still opaque: callers may skip a prototype only when a
key cannot be one of these properties. Symbol properties need separate handling.
This catalog is a fixed source profile, not a claim about future ECMAScript APIs.
"""

PRIMITIVE_PROTOTYPE_NAMES = {
    'String': ('length constructor anchor at big blink bold charAt charCodeAt codePointAt concat endsWith fontcolor fontsize fixed includes indexOf isWellFormed italics lastIndexOf link localeCompare match matchAll normalize padEnd padStart repeat replace replaceAll search slice small split strike sub substr substring sup startsWith toString toWellFormed trim trimStart trimLeft trimEnd trimRight toLocaleLowerCase toLocaleUpperCase toLowerCase toUpperCase valueOf').split(),
    'Number': 'constructor toExponential toFixed toPrecision toString valueOf toLocaleString'.split(),
    'Boolean': 'constructor toString valueOf'.split(),
    'BigInt': 'constructor toLocaleString toString valueOf'.split(),
    'Symbol': 'constructor description toString valueOf'.split(),
    'Array': 'length constructor at concat copyWithin entries every fill filter find findIndex findLast findLastIndex flat flatMap forEach includes indexOf join keys lastIndexOf map pop push reduce reduceRight reverse shift slice some sort splice toLocaleString toReversed toSorted toSpliced toString unshift values with'.split(),
    'DateConstructor': 'parse now UTC'.split(),
    'Date': 'constructor getTime valueOf getUTCFullYear getUTCMonth getUTCDate getUTCDay getUTCHours getUTCMinutes getUTCSeconds getUTCMilliseconds toISOString toString toUTCString toJSON'.split(),
    'ArrayIterator': ['next'],
    'StringIterator': ['next'],
    'Iterator': [],
}
PRIMITIVE_PROTOTYPE_KEYS = {kind: frozenset(tuple(map(ord, name)) for name in names) for kind, names in PRIMITIVE_PROTOTYPE_NAMES.items()}
