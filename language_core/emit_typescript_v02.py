"""Experimental P 0.2 TypeScript output sharing JavaScript region semantics.

The emitted module requires an ES2020-or-later target. Its generated runtime is
currently unchecked TypeScript; this is not a typed public API guarantee.
"""
from .emit_javascript_v02 import emit_javascript


def emit_typescript(program, *, effect_manifest=None, global_manifest=None):
    source = emit_javascript(program, effect_manifest=effect_manifest, global_manifest=global_manifest)
    suffix = ('module.exports = {run, VMThrow, createProjectState};\n' if global_manifest is not None else 'module.exports = {run, VMThrow};\n')
    if not source.endswith(suffix):
        raise RuntimeError('unexpected JavaScript emitter module format')
    return '// @ts-nocheck\n' + source[:-len(suffix)] + ('export {run, VMThrow, createProjectState};\n' if global_manifest is not None else 'export {run, VMThrow};\n')
