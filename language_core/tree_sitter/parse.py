"""Isolated, bounded Tree-sitter concrete syntax extraction; never executes input."""
import json
import pathlib
import sys

root=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'.agent-local'/'tree-sitter'))
try:
    import tree_sitter
    request=json.load(sys.stdin)
    language=request['language'];source=request['source'].encode('utf-8')
    if len(source)>1024*1024: raise ValueError('size')
    if language=='csharp':
        import tree_sitter_c_sharp as grammar
        factory=grammar.language
    elif language=='kotlin':
        import tree_sitter_kotlin as grammar
        factory=grammar.language
    elif language=='rust':
        import tree_sitter_rust as grammar
        factory=grammar.language
    elif language=='php':
        import tree_sitter_php as grammar
        factory=grammar.language_php
    elif language=='lua':
        import tree_sitter_lua as grammar
        factory=grammar.language
    else: raise ValueError('language')
    tree=tree_sitter.Parser(tree_sitter.Language(factory())).parse(source)
    if tree.root_node.has_error: raise ValueError('parse')
    count=[0]
    def serialize(node,depth=0):
        count[0]+=1
        if count[0]>100000 or depth>128: raise ValueError('AST limit')
        return {'type':node.type,'start':node.start_byte,'end':node.end_byte,
                'children':[{'field':node.field_name_for_named_child(i),'node':serialize(child,depth+1)} for i,child in enumerate(node.named_children)]}
    result=json.dumps(serialize(tree.root_node),separators=(',',':'))
    if len(result)>8*1024*1024: raise ValueError('AST size')
    print(result)
except Exception:
    sys.stderr.write('unsupported parser input or dependency\n')
    sys.exit(2)
