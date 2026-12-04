'use strict';
const Parser = require('tree-sitter');
const grammar = require('@davisvaughan/tree-sitter-r');
let chunks=[], size=0;
process.stdin.on('data', chunk => { size+=chunk.length; if(size>1048576) process.exit(2); chunks.push(chunk); });
process.stdin.on('end', () => {
  try {
    const source=Buffer.concat(chunks).toString('utf8');
    if (/[^\x20-\x7e\t\r\n]/.test(source)) process.exit(2);
    const parser=new Parser(); parser.setLanguage(grammar); const tree=parser.parse(source,null,{bufferSize:Math.max(32768,Buffer.byteLength(source)+1)});
    if (tree.rootNode.hasError) process.exit(2);
    if (process.argv.includes("--syntax-only")) { process.stdout.write("ok"); return; }
    let count=0;
    function encode(n,depth=0) {
      if(++count>100000 || depth>128) throw Error('limit');
      const children=[];
      for(let i=0;i<n.childCount;i++) { const c=n.child(i); if(c.isNamed) children.push({field:n.fieldNameForChild(i),node:encode(c,depth+1)}); }
      const op=n.childForFieldName('operator');
      return {type:n.type,start:n.startIndex,end:n.endIndex,operator:op?op.text:null,children};
    }
    const output=JSON.stringify(encode(tree.rootNode)); if(Buffer.byteLength(output)>8388608) process.exit(2); process.stdout.write(output);
  } catch (_) { process.exit(2); }
});
