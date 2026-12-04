"""Closed namespace normalization for parsed, same-namespace source bundles.

The caller must still validate every remaining declaration and expression.
This does not resolve imports, aliases, external symbols, or initialization.
"""
import re
from .codec import fail

def namespace_units(language,units,raw):
    def text(node): return raw[node['start']:node['end']].decode('utf-8')
    def field(node,name):
        result=[part['node'] for part in node['children'] if part['field']==name]
        if len(result)!=1: fail('UNSUPPORTED_FEATURE','source namespace field')
        return result[0]
    namespace=''
    if language=='kotlin' and units and units[0]['type']=='package_header':
        header=units[0];children=[part['node'] for part in header['children']]
        if len(children)!=1 or children[0]['type']!='qualified_identifier': fail('UNSUPPORTED_FEATURE','Kotlin package form')
        namespace=text(children[0])
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*',namespace) or not re.fullmatch(r'package\s+'+re.escape(namespace)+r'\s*;?',text(header)): fail('UNSUPPORTED_FEATURE','Kotlin package name')
        units=units[1:]
    elif language=='php' and units and units[0]['type']=='namespace_definition':
        header=units[0];namespace=text(field(header,'name'))
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(?:\\[A-Za-z_][A-Za-z0-9_]*)*',namespace) or not re.fullmatch(r'namespace\s+'+re.escape(namespace)+r'\s*;',text(header)): fail('UNSUPPORTED_FEATURE','PHP namespace form')
        units=units[1:]
        namespace=namespace.lower()
    elif language=='csharp' and units and units[0]['type'] in ('namespace_declaration','file_scoped_namespace_declaration'):
        header=units[0];namespace=text(field(header,'name'))
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*',namespace): fail('UNSUPPORTED_FEATURE','C# namespace name')
        if header['type']=='namespace_declaration':
            if len(units)!=1: fail('UNSUPPORTED_FEATURE','C# namespace declarations')
            units=[part['node'] for part in field(header,'body')['children']]
        else: units=units[1:]
    return namespace,units
