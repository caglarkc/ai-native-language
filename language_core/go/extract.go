// Read-only go/parser and go/types extraction of a conservative scalar subset.
package main

import (
    "encoding/json"
    "fmt"
    "go/ast"
    "go/constant"
    "go/parser"
    "go/token"
    "go/types"
    "io"
    "math"
    "os"
    "path"
    "strings"
)

type extractor struct { info *types.Info; functions map[types.Object]string; vars map[types.Object]string; globals map[types.Object]string; bounds map[types.Object]int; upperBounds map[types.Object]int; lowerBounds map[types.Object]int; capacities map[types.Object]int; rangeIndexes map[types.Object]int; rangeUppers map[types.Object]int; rangeSources map[types.Object]types.Object; frozen map[types.Object]bool; branchDepth int; loopDepth int; loopAppendAllowed map[types.Object]bool; nextVar int }
func reject() { panic("unsupported Go source") }
// Until build contexts are modeled, reject names that may select a platform,
// architecture or test build. This also conservatively rejects other underscores.
func plainSourceName(name string) bool {
    base:=path.Base(name)
    return strings.HasSuffix(base,".go") && !strings.HasPrefix(base,".") && !strings.Contains(base,"_")
}
func kind(t types.Type) string {
    if pointer,ok:=t.(*types.Pointer);ok { element:=kind(pointer.Elem());named,ok:=pointer.Elem().(*types.Named);if !ok || !strings.HasPrefix(element,"struct:") { reject() };st,ok:=named.Underlying().(*types.Struct);if !ok || st.NumFields()==0 { reject() };return "ptr:"+element }
    if named,ok:=t.(*types.Named); ok {
        if st,ok:=named.Underlying().(*types.Struct); ok {
            if named.Obj().Pkg()==nil || st.NumFields()>4096 { reject() }
            for i:=0;i<st.NumFields();i++ { f:=st.Field(i);if f.Embedded() { reject() };k:=kind(f.Type());if k!="i32" && k!="i64" && k!="bool" && k!="bytes" { reject() } }
            return "struct:"+named.Obj().Pkg().Path()+"."+named.Obj().Name()
        }
    }
    if slice,ok:=t.(*types.Slice); ok { element:=kind(slice.Elem()); if element!="i32" && element!="i64" && element!="u8" && element!="u16" && element!="u32" && element!="u64" && element!="bool" && element!="bytes" { reject() }; return "slice:"+element }
    switch { case types.Identical(t,types.Typ[types.Float32]): return "f32"; case types.Identical(t,types.Typ[types.Float64]) || types.Identical(t,types.Typ[types.UntypedFloat]): return "f64"; case types.Identical(t,types.Typ[types.Bool]) || types.Identical(t,types.Typ[types.UntypedBool]): return "bool"; case types.Identical(t,types.Typ[types.Uint8]): return "u8"; case types.Identical(t,types.Typ[types.Uint16]): return "u16"; case types.Identical(t,types.Typ[types.Uint32]): return "u32"; case types.Identical(t,types.Typ[types.Uint64]): return "u64"; case types.Identical(t,types.Typ[types.Int32]): return "i32"; case types.Identical(t,types.Typ[types.Int64]): return "i64"; case types.Identical(t,types.Typ[types.String]) || types.Identical(t,types.Typ[types.UntypedString]): return "bytes" }; reject(); return ""
}
// Address-taken struct locals keep a stable P heap cell across assignments.
func (e *extractor) selfAppend(obj types.Object,x ast.Expr) int {
    call,ok:=x.(*ast.CallExpr);if !ok || call.Ellipsis.IsValid() || len(call.Args)<2 { return 0 };fn,ok:=call.Fun.(*ast.Ident);if !ok { return 0 };builtin,ok:=e.info.Uses[fn].(*types.Builtin);if !ok || builtin.Name()!="append" { return 0 };id,ok:=call.Args[0].(*ast.Ident);if !ok || e.info.Uses[id]!=obj { return 0 };return len(call.Args)-1
}
func (e *extractor) rangeAppendBudgets(body *ast.BlockStmt,iterations int) map[types.Object]int {
    counts:=map[types.Object]int{};invalid:=map[types.Object]bool{};nested:=false
    ast.Inspect(body,func(n ast.Node) bool {
        switch node:=n.(type) {
        case *ast.ForStmt,*ast.RangeStmt: nested=true;return false
        case *ast.AssignStmt:
            for _,target:=range node.Lhs { id,ok:=target.(*ast.Ident);if !ok { continue };obj:=e.info.Uses[id];if _,ok:=e.bounds[obj];!ok { continue };if node.Tok!=token.ASSIGN || len(node.Lhs)!=1 || len(node.Rhs)!=1 { invalid[obj]=true;continue };count:=e.selfAppend(obj,node.Rhs[0]);if count==0 { invalid[obj]=true } else { counts[obj]+=count } }
        };return true
    })
    allowed:=map[types.Object]int{};if nested || iterations<0 { return allowed }
    for obj,count:=range counts { capacity:=e.capacities[obj];upper:=e.upperBounds[obj];if !invalid[obj] && capacity>=0 && count<=1000000 && iterations<=1000000 && upper+count*iterations<=capacity { allowed[obj]=count*iterations } }
    return allowed
}
func (e *extractor) freezeAddressed(body *ast.BlockStmt) {
    e.frozen=map[types.Object]bool{}
    ast.Inspect(body,func(n ast.Node) bool { if u,ok:=n.(*ast.UnaryExpr);ok && u.Op==token.AND { if id,ok:=u.X.(*ast.Ident);ok { obj:=e.info.Uses[id];if obj!=nil { e.frozen[obj]=true } } };return true })
}
func (e *extractor) constantIndex(x ast.Expr) int {
    value:=e.info.Types[x].Value;if value==nil { reject() };n,ok:=constant.Int64Val(value);if !ok || n<0 || n>1000000 { reject() };return int(n)
}
func (e *extractor) sliceLower(x ast.Expr) int {
    if p,ok:=x.(*ast.ParenExpr);ok { return e.sliceLower(p.X) }
    if id,ok:=x.(*ast.Ident);ok { obj:=e.info.Uses[id];if _,ok:=obj.(*types.Nil);ok { return 0 };lower,ok:=e.lowerBounds[obj];if !ok { reject() };return lower }
    if slice,ok:=x.(*ast.SliceExpr);ok && slice.High==nil { lower:=e.sliceLower(slice.X);low:=0;if slice.Low!=nil { low=e.constantIndex(slice.Low) };if low>lower { reject() };return lower-low }
    if call,ok:=x.(*ast.CallExpr);ok { if id,ok:=call.Fun.(*ast.Ident);ok { if builtin,ok:=e.info.Uses[id].(*types.Builtin);ok && builtin.Name()=="append" { lower:=e.sliceLower(call.Args[0]);count:=len(call.Args)-1;if call.Ellipsis.IsValid() { if len(call.Args)!=2 { reject() };count=e.sliceLower(call.Args[1]) };return lower+count } } }
    length,_:=e.sliceLimits(x);if length<0 { reject() };return length
}
func (e *extractor) sliceUpper(x ast.Expr) int {
    if p,ok:=x.(*ast.ParenExpr);ok { return e.sliceUpper(p.X) }
    if id,ok:=x.(*ast.Ident);ok { obj:=e.info.Uses[id];if _,ok:=obj.(*types.Nil);ok { return 0 };upper,ok:=e.upperBounds[obj];if !ok { reject() };return upper }
    if slice,ok:=x.(*ast.SliceExpr);ok && slice.High==nil { upper:=e.sliceUpper(slice.X);low:=0;if slice.Low!=nil { low=e.constantIndex(slice.Low) };if low>e.sliceLower(slice.X) { reject() };return upper-low }
    if call,ok:=x.(*ast.CallExpr);ok { if id,ok:=call.Fun.(*ast.Ident);ok { if builtin,ok:=e.info.Uses[id].(*types.Builtin);ok && builtin.Name()=="append" { upper:=e.sliceUpper(call.Args[0]);count:=len(call.Args)-1;if call.Ellipsis.IsValid() { if len(call.Args)!=2 { reject() };count=e.sliceUpper(call.Args[1]) };return upper+count } } }
    length,_:=e.sliceLimits(x);if length<0 { reject() };return length
}
func (e *extractor) sliceLimits(x ast.Expr) (int,int) {
    if p,ok:=x.(*ast.ParenExpr);ok { return e.sliceLimits(p.X) }
    if literal,ok:=x.(*ast.CompositeLit);ok { if len(literal.Elts)>1000000 { reject() };for _,item:=range literal.Elts { if _,ok:=item.(*ast.KeyValueExpr);ok { reject() } };return len(literal.Elts),len(literal.Elts) }
    if id,ok:=x.(*ast.Ident);ok { obj:=e.info.Uses[id];if _,ok:=obj.(*types.Nil);ok { return 0,0 };length,exists:=e.bounds[obj];capacity,valid:=e.capacities[obj];if exists && valid { return length,capacity } }
    if slice,ok:=x.(*ast.SliceExpr);ok { length,capacity:=e.sliceLimits(slice.X);low,high,max:=0,length,capacity;if slice.Low!=nil { low=e.constantIndex(slice.Low) };if slice.High!=nil { high=e.constantIndex(slice.High) };if slice.Slice3 { if slice.Max==nil { reject() };max=e.constantIndex(slice.Max) };limit:=capacity;if limit<0 { limit=e.sliceLower(slice.X) };if high<0 { if slice.High!=nil || low>e.sliceLower(slice.X) || slice.Slice3 { reject() };if max<0 { return -1,max };return -1,max-low };if low>high || high>limit || max>=0 && (high>max || max>limit) { reject() };if max<0 { return high-low,max };return high-low,max-low }
    if call,ok:=x.(*ast.CallExpr);ok { name,ok:=call.Fun.(*ast.Ident);if !ok { reject() };builtin,ok:=e.info.Uses[name].(*types.Builtin);if !ok { reject() }
        if builtin.Name()=="make" && (len(call.Args)==2 || len(call.Args)==3) { length:=e.constantIndex(call.Args[1]);capacity:=length;if len(call.Args)==3 { capacity=e.constantIndex(call.Args[2]) };if length>capacity { reject() };return length,capacity }
        if builtin.Name()=="append" && len(call.Args)>=2 { length,capacity:=e.sliceLimits(call.Args[0]);if capacity==-1 { reject() };count:=len(call.Args)-1;if call.Ellipsis.IsValid() { if len(call.Args)!=2 { reject() };if _,ok:=call.Args[1].(*ast.Ident);!ok { reject() };count,_=e.sliceLimits(call.Args[1]);if count>1000000 { reject() };if count<0 { if capacity==-2 { return -1,-1 };if e.sliceUpper(call.Args[0])+e.sliceUpper(call.Args[1])<=capacity { return -1,capacity };if e.sliceLower(call.Args[0])+e.sliceLower(call.Args[1])>capacity { return -1,-1 };return -1,-1 } };if capacity==-2 { if length<0 { return -1,-1 };length+=count;if length>1000000 { reject() };return length,-1 };if length<0 { if e.sliceUpper(call.Args[0])+count<=capacity { return -1,capacity };if e.sliceLower(call.Args[0])+count>capacity { return -1,-1 };return -1,-1 };length+=count;if length>1000000 { reject() };if length>capacity { return length,-1 };return length,capacity }
    }
    reject();return 0,0
}
func (e *extractor) sliceBound(x ast.Expr) int { length,_:=e.sliceLimits(x);return length }
func (e *extractor) sliceValue(x ast.Expr,t string,depth int) map[string]any {
    if id,ok:=x.(*ast.Ident);ok { if _,ok:=e.info.Uses[id].(*types.Nil);ok { return map[string]any{"kind":"sliceNil","type":t} } }
    return e.expr(x,depth+1)
}
func (e *extractor) isRangeIndex(obj types.Object) bool { _,ok:=e.rangeIndexes[obj];return ok }
func (e *extractor) sliceIndex(n *ast.IndexExpr,depth int) (map[string]any,any) {
    id,ok:=n.X.(*ast.Ident);if !ok { reject() };obj:=e.info.Uses[id];_,local:=e.bounds[obj];_,global:=e.globals[obj];if !local && !(global && strings.HasPrefix(kind(obj.Type()),"slice:u")) { reject() };minimum:=e.lowerBounds[obj]
    v:=e.info.Types[n.Index].Value
    if v!=nil { index,ok:=constant.Int64Val(v);if !ok || index<0 { reject() };if local && index<int64(minimum) { return e.expr(n.X,depth+1),index };return e.expr(n.X,depth+1),map[string]any{"kind":"checkedIndex","value":map[string]any{"kind":"literal","type":"i64","value":fmt.Sprint(index)}} }
    index,ok:=n.Index.(*ast.Ident);if !ok { reject() };indexObject:=e.info.Uses[index];name,ok:=e.vars[indexObject];if !ok { reject() };indexBound,isRange:=e.rangeIndexes[indexObject];indexType:="i32";if !isRange { indexType=kind(indexObject.Type()) };if indexType!="i32" && indexType!="i64" && indexType!="u8" && indexType!="u16" && indexType!="u32" && indexType!="u64" { reject() }
    if isRange && indexBound<0 { indexBound=e.rangeUppers[indexObject] };if local && isRange && indexType=="i32" && !((indexBound<0 || indexBound>minimum) && e.rangeSources[indexObject]!=obj) { return e.expr(n.X,depth+1),map[string]any{"kind":"variable","type":"i32","name":name} }
    return e.expr(n.X,depth+1),map[string]any{"kind":"checkedIndex","value":map[string]any{"kind":"variable","type":indexType,"name":name}}
}
func (e *extractor) sliceCopy(call *ast.CallExpr,depth int) map[string]any {
    name,ok:=call.Fun.(*ast.Ident);if !ok || call.Ellipsis.IsValid() || len(call.Args)!=2 { reject() };builtin,ok:=e.info.Uses[name].(*types.Builtin);if !ok || builtin.Name()!="copy" { reject() }
    if _,ok:=call.Args[0].(*ast.Ident);!ok { reject() };if _,ok:=call.Args[1].(*ast.Ident);!ok { reject() }
    left,right:=e.expr(call.Args[0],depth+1),e.expr(call.Args[1],depth+1);if left["type"]!=right["type"] || !strings.HasPrefix(left["type"].(string),"slice:") { reject() }
    n,_:=e.sliceLimits(call.Args[0]);other,_:=e.sliceLimits(call.Args[1]);if n<0 || other<0 { n=-1 } else if other<n { n=other };if n>1000000 { reject() }
    return map[string]any{"kind":"sliceCopy","type":"i32","destination":left,"source":right,"count":n}
}
func zeroValue(t types.Type) map[string]any {
    k:=kind(t)
    if strings.HasPrefix(k,"struct:") {
        named:=t.(*types.Named);st:=named.Underlying().(*types.Struct);fields:=[]map[string]any{}
        for i:=0;i<st.NumFields();i++ { f:=st.Field(i);fields=append(fields,map[string]any{"name":f.Name(),"type":kind(f.Type()),"value":zeroValue(f.Type())}) }
        order:=[]string{};for i:=0;i<st.NumFields();i++ { order=append(order,st.Field(i).Name()) }
        return map[string]any{"kind":"structNew","type":k,"fields":fields,"fieldOrder":order}
    }
    if strings.HasPrefix(k,"slice:") { return map[string]any{"kind":"sliceNil","type":k} }
    if k=="f64" || k=="f32" { return map[string]any{"kind":"literal","type":k,"bits":"0000000000000000"} }
    if k=="bool" { return map[string]any{"kind":"literal","type":k,"value":false} }
    if k=="bytes" { return map[string]any{"kind":"literal","type":k,"value":[]int{}} }
    if k=="i32" || k=="i64" || k=="u8" || k=="u16" || k=="u32" || k=="u64" { return map[string]any{"kind":"literal","type":k,"value":"0"} }
    reject();return nil
}
func (e *extractor) expr(x ast.Expr, depth int) map[string]any {
    if depth>64 { reject() }
    if p,ok:=x.(*ast.ParenExpr); ok { return e.expr(p.X,depth+1) }
    t:=kind(e.info.TypeOf(x)); tv:=e.info.Types[x]
    if tv.Value!=nil {
        if t=="f32" { value,_:=constant.Float32Val(tv.Value);if math.IsInf(float64(value),0) || math.IsNaN(float64(value)) { reject() };return map[string]any{"kind":"literal","type":t,"bits":fmt.Sprintf("%016x",math.Float64bits(float64(value)))} }
        if t=="f64" { value,_:=constant.Float64Val(tv.Value);if math.IsInf(value,0) || math.IsNaN(value) { reject() };return map[string]any{"kind":"literal","type":t,"bits":fmt.Sprintf("%016x",math.Float64bits(value))} }
        if t=="bool" { return map[string]any{"kind":"literal","type":t,"value":constant.BoolVal(tv.Value)} }
        if t=="bytes" { data:=[]int{}; for _,b:=range []byte(constant.StringVal(tv.Value)) { data=append(data,int(b)) }; return map[string]any{"kind":"literal","type":t,"value":data} }
        if t=="u8" || t=="u16" || t=="u32" || t=="u64" { value,ok:=constant.Uint64Val(tv.Value);if !ok { reject() };return map[string]any{"kind":"literal","type":t,"value":fmt.Sprint(value)} }
        value,ok:=constant.Int64Val(tv.Value); if !ok { reject() }
        return map[string]any{"kind":"literal","type":t,"value":fmt.Sprint(value)}
    }
    switch n:=x.(type) {
    case *ast.CompositeLit:
        if strings.HasPrefix(t,"struct:") {
            named,ok:=e.info.TypeOf(n).(*types.Named);if !ok { reject() };st,ok:=named.Underlying().(*types.Struct);if !ok || len(n.Elts)>st.NumFields() { reject() }
            fields:=[]map[string]any{};seen:=map[string]bool{}
            for i,item:=range n.Elts {
                field:=st.Field(i);valueExpr:=item
                if keyed,ok:=item.(*ast.KeyValueExpr); ok { id,ok:=keyed.Key.(*ast.Ident);if !ok { reject() };field=nil;for j:=0;j<st.NumFields();j++ { if st.Field(j).Name()==id.Name { field=st.Field(j);break } };if field==nil { reject() };valueExpr=keyed.Value }
                if seen[field.Name()] { reject() };seen[field.Name()]=true;value:=e.expr(valueExpr,depth+1);ft:=kind(field.Type());if value["type"]!=ft { reject() }
                fields=append(fields,map[string]any{"name":field.Name(),"type":ft,"value":value})
            }
            for i:=0;i<st.NumFields();i++ { f:=st.Field(i);if !seen[f.Name()] { fields=append(fields,map[string]any{"name":f.Name(),"type":kind(f.Type()),"value":zeroValue(f.Type())}) } }
            order:=[]string{};for i:=0;i<st.NumFields();i++ { order=append(order,st.Field(i).Name()) }
            return map[string]any{"kind":"structNew","type":t,"fields":fields,"fieldOrder":order}
        }
        if !strings.HasPrefix(t,"slice:") { reject() };values:=[]map[string]any{};element:=strings.TrimPrefix(t,"slice:")
        for _,item:=range n.Elts { if _,ok:=item.(*ast.KeyValueExpr);ok { reject() };value:=e.expr(item,depth+1);if value["type"]!=element { reject() };values=append(values,value) }
        if len(values)>1000000 { reject() };return map[string]any{"kind":"sliceNew","type":t,"values":values}
    case *ast.SliceExpr:
        if !strings.HasPrefix(t,"slice:") { reject() };_,capacity:=e.sliceLimits(n.X);low:=0;if n.Low!=nil { low=e.constantIndex(n.Low) };length,newCapacity:=e.sliceLimits(n);if capacity>=0 && low>capacity { reject() }
        return map[string]any{"kind":"sliceReslice","type":t,"array":e.expr(n.X,depth+1),"low":low,"length":length,"capacity":newCapacity}
    case *ast.IndexExpr:
        array,index:=e.sliceIndex(n,depth+1);if array["type"]!="slice:"+t { reject() };return map[string]any{"kind":"sliceIndex","type":t,"array":array,"index":index}
    case *ast.Ident:
        obj:=e.info.Uses[n]; if name,ok:=e.vars[obj]; ok { return map[string]any{"kind":"variable","type":t,"name":name} }; if name,ok:=e.globals[obj]; ok { return map[string]any{"kind":"global","type":t,"name":name} }; reject()
    case *ast.SelectorExpr:
        if selection:=e.info.Selections[n]; selection!=nil && selection.Kind()==types.FieldVal {
            id,ok:=n.X.(*ast.Ident);if !ok { reject() };obj:=e.info.Uses[id];if _,ok:=e.vars[obj]; !ok || !(strings.HasPrefix(kind(obj.Type()),"struct:") || strings.HasPrefix(kind(obj.Type()),"ptr:struct:")) || len(selection.Index())!=1 { reject() }
            return map[string]any{"kind":"structLoad","type":t,"object":e.expr(n.X,depth+1),"field":n.Sel.Name}
        }
        if name,ok:=e.globals[e.info.Uses[n.Sel]]; ok { return map[string]any{"kind":"global","type":t,"name":name} }; reject()
    case *ast.StarExpr:
        if !strings.HasPrefix(t,"struct:") { reject() };value:=e.expr(n.X,depth+1);if value["type"]!="ptr:"+t { reject() };return map[string]any{"kind":"derefStruct","type":t,"value":value}
    case *ast.UnaryExpr:
        if n.Op==token.AND && strings.HasPrefix(t,"ptr:struct:") {
            switch operand:=n.X.(type) { case *ast.CompositeLit: case *ast.Ident: if !e.frozen[e.info.Uses[operand]] { reject() };if _,ok:=e.vars[e.info.Uses[operand]];!ok { reject() };default: reject() }
            value:=e.expr(n.X,depth+1);if value["type"]!=strings.TrimPrefix(t,"ptr:") { reject() };return map[string]any{"kind":"addressStruct","type":t,"value":value}
        }
        if (t=="f64" || t=="f32") && (n.Op==token.SUB || n.Op==token.ADD) { return map[string]any{"kind":"floatUnary","type":t,"negative":n.Op==token.SUB,"value":e.expr(n.X,depth+1)} }
        if n.Op==token.XOR && (t=="i32" || t=="i64" || t=="u8" || t=="u16" || t=="u32" || t=="u64") { return map[string]any{"kind":"bitNot","type":t,"value":e.expr(n.X,depth+1)} }
        if n.Op!=token.NOT || t!="bool" { reject() }; return map[string]any{"kind":"not","type":t,"value":e.expr(n.X,depth+1)}
    case *ast.BinaryExpr:
        if n.Op==token.SHL || n.Op==token.SHR {
            if t!="i32" && t!="i64" && t!="u8" && t!="u16" && t!="u32" && t!="u64" { reject() };info,ok:=e.info.Types[n.Y];if !ok { reject() }
            left:=e.expr(n.X,depth+1);if left["type"]!=t { reject() };mode:="left";if n.Op==token.SHR { mode="right" }
            if info.Value!=nil { count,ok:=constant.Uint64Val(info.Value);if !ok { reject() };width:=uint64(32);if t=="u8" { width=8 };if t=="u16" { width=16 };if t=="i64" || t=="u64" { width=64 };if count>width { count=width };return map[string]any{"kind":"shiftConst","type":t,"value":left,"count":int(count),"mode":mode} }
            count:=e.expr(n.Y,depth+1);if count["type"]!="i32" && count["type"]!="i64" && count["type"]!="u8" && count["type"]!="u16" && count["type"]!="u32" && count["type"]!="u64" { reject() }
            return map[string]any{"kind":"shiftDynamic","type":t,"value":left,"count":count,"mode":mode,"exception":"go.runtime.Panic"}
        }
        if n.Op==token.EQL || n.Op==token.NEQ {
            isNil:=func(x ast.Expr) bool { id,ok:=x.(*ast.Ident);if !ok { return false };_,ok=e.info.Uses[id].(*types.Nil);return ok }
            var operand ast.Expr;if isNil(n.X) { operand=n.Y } else if isNil(n.Y) { operand=n.X }
            if operand!=nil { value:=e.expr(operand,depth+1);if !strings.HasPrefix(value["type"].(string),"slice:") { reject() };return map[string]any{"kind":"sliceIsNil","type":"bool","value":value,"invert":n.Op==token.NEQ} }
        }
        ops:=map[token.Token]string{token.ADD:"add",token.SUB:"sub",token.MUL:"mul",token.QUO:"div",token.REM:"rem",token.EQL:"eq",token.NEQ:"ne",token.LSS:"lt",token.GTR:"gt",token.LEQ:"le",token.GEQ:"ge",token.LAND:"and",token.LOR:"or",token.AND:"bitAnd",token.OR:"bitOr",token.XOR:"bitXor",token.AND_NOT:"bitAndNot"}
        op,ok:=ops[n.Op]; if !ok { reject() }; a,b:=e.expr(n.X,depth+1),e.expr(n.Y,depth+1); if a["type"]!=b["type"] { reject() }; operand:=a["type"].(string)
        if strings.HasPrefix(operand,"struct:") { if op!="eq" && op!="ne" { reject() };return map[string]any{"kind":"structEq","type":"bool","op":op,"left":a,"right":b} }
        if strings.HasPrefix(operand,"slice:") || strings.HasPrefix(operand,"ptr:") && op!="eq" && op!="ne" { reject() }
        return map[string]any{"kind":"binary","type":t,"op":op,"left":a,"right":b}
    case *ast.CallExpr:
        if info,ok:=e.info.Types[n.Fun];ok && info.IsType() {
            if (t=="u8" || t=="u16" || t=="u32" || t=="u64") && len(n.Args)==1 && !n.Ellipsis.IsValid() { value:=e.expr(n.Args[0],depth+1);if value["type"]=="f64" || value["type"]=="f32" { return map[string]any{"kind":"castFloatUnsigned","type":t,"value":value} } }
            if (t=="f64" || t=="f32") && len(n.Args)==1 && !n.Ellipsis.IsValid() { value:=e.expr(n.Args[0],depth+1);v,ok:=value["type"].(string);if !ok || (v!="i32" && v!="i64" && v!="u8" && v!="u16" && v!="u32" && v!="u64" && v!="f64" && v!="f32") { reject() };return map[string]any{"kind":"castFloat","type":t,"value":value} }
            if len(n.Args)!=1 || n.Ellipsis.IsValid() || (t!="i32" && t!="i64" && t!="u8" && t!="u16" && t!="u32" && t!="u64") { reject() }
            value:=e.expr(n.Args[0],depth+1);v,ok:=value["type"].(string);if !ok || (v!="i32" && v!="i64" && v!="u8" && v!="u16" && v!="u32" && v!="u64") { reject() }
            return map[string]any{"kind":"castInteger","type":t,"value":value}
        }
        name,isIdent:=n.Fun.(*ast.Ident)
        if selector,ok:=n.Fun.(*ast.SelectorExpr); ok {
            obj:=e.info.Uses[selector.Sel]; callee,ok:=e.functions[obj]; if !ok { reject() }
            args:=[]map[string]any{}; for _,arg:=range n.Args { args=append(args,e.expr(arg,depth+1)) }
            return map[string]any{"kind":"call","type":t,"callee":callee,"args":args}
        }
        if !isIdent { reject() }
        if builtin,ok:=e.info.Uses[name].(*types.Builtin);ok && strings.HasPrefix(t,"slice:") {
            if builtin.Name()=="make" { length,capacity:=e.sliceLimits(n);return map[string]any{"kind":"sliceMake","type":t,"length":length,"capacity":capacity} }
            if builtin.Name()=="append" { _,newCapacity:=e.sliceLimits(n);if len(n.Args)<2 { reject() };_,oldCapacity:=e.sliceLimits(n.Args[0]);minimum:=e.sliceLower(n.Args[0]);maximum:=e.sliceUpper(n.Args[0]);if n.Ellipsis.IsValid() { minimum+=e.sliceLower(n.Args[1]);maximum+=e.sliceUpper(n.Args[1]) } else { minimum+=len(n.Args)-1;maximum+=len(n.Args)-1 };var mode any=newCapacity<0;if oldCapacity==-2 || minimum<=oldCapacity && maximum>oldCapacity { mode="conditional" }
                array:=e.expr(n.Args[0],depth+1);if array["type"]!=t { reject() };values:=[]map[string]any{};element:=strings.TrimPrefix(t,"slice:");if n.Ellipsis.IsValid() { source:=e.expr(n.Args[1],depth+1);if source["type"]!=t { reject() };count,_:=e.sliceLimits(n.Args[1]);if count<0 || count>256 { return map[string]any{"kind":"sliceAppend","type":t,"array":array,"values":values,"grow":mode,"sourceRange":source,"count":count} };for i:=0;i<count;i++ { values=append(values,map[string]any{"kind":"sliceIndex","type":element,"array":source,"index":i}) } } else { for _,arg:=range n.Args[1:] { value:=e.expr(arg,depth+1);if value["type"]!=element { reject() };values=append(values,value) } };return map[string]any{"kind":"sliceAppend","type":t,"array":array,"values":values,"grow":mode} }
        }
        if n.Ellipsis.IsValid() { reject() }
        if _,ok:=e.info.Uses[name].(*types.TypeName); ok && t=="i32" && len(n.Args)==1 {
            if index,ok:=n.Args[0].(*ast.Ident);ok && e.isRangeIndex(e.info.Uses[index]) { obj:=e.info.Uses[index];name,ok:=e.vars[obj];if !ok { reject() };return map[string]any{"kind":"variable","type":"i32","name":name} }
            call,ok:=n.Args[0].(*ast.CallExpr); if !ok { reject() }
            builtin,ok:=call.Fun.(*ast.Ident); if !ok { reject() }; object,ok:=e.info.Uses[builtin].(*types.Builtin)
            if ok && object.Name()=="copy" { return e.sliceCopy(call,depth+1) }
            if !ok || (object.Name()!="len" && object.Name()!="cap") || len(call.Args)!=1 { reject() }; value:=e.expr(call.Args[0],depth+1); if value["type"]!="bytes" && !strings.HasPrefix(value["type"].(string),"slice:") || object.Name()=="cap" && !strings.HasPrefix(value["type"].(string),"slice:") { reject() }
            k:="length";if object.Name()=="cap" { _,capacity:=e.sliceLimits(call.Args[0]);if capacity==-1 { reject() };k="capacity" };return map[string]any{"kind":k,"type":"i32","value":value}
        }
        obj:=e.info.Uses[name]; callee,ok:=e.functions[obj]; if !ok { reject() }
        args:=[]map[string]any{}; for _,arg:=range n.Args { args=append(args,e.expr(arg,depth+1)) }
        return map[string]any{"kind":"call","type":t,"callee":callee,"args":args}
    }; reject();return nil
}
func (e *extractor) sequence(items []ast.Stmt,depth int) map[string]any {
    if depth>64 { reject() }
    if depth==1 { count:=0; for _,item:=range items { if _,ok:=item.(*ast.DeferStmt); ok { count++ } }; if count>32 { reject() } }
    out:=[]map[string]any{}
    for i,item:=range items {
        if deferred,ok:=item.(*ast.DeferStmt); ok {
            if depth!=1 || deferred.Call.Ellipsis.IsValid() || len(deferred.Call.Args)!=0 { reject() }
            fn,ok:=deferred.Call.Fun.(*ast.FuncLit); if !ok || fn.Type.Params.NumFields()!=0 || (fn.Type.Results!=nil && fn.Type.Results.NumFields()!=0) { reject() }
            for _,cleanup:=range fn.Body.List {
                switch x:=cleanup.(type) {
                case *ast.AssignStmt: if x.Tok==token.DEFINE { reject() }
                case *ast.IncDecStmt:
                default: reject()
                }
            }
            cleanup:=e.sequence(fn.Body.List,depth+1)
            rest:=e.sequence(items[i+1:],depth)
            out=append(out,map[string]any{"kind":"try","stateful":true,"body":rest,"finally":cleanup})
            break
        }
        out=append(out,e.stmt(item,depth+1))
    }
    return map[string]any{"kind":"sequence","items":out}
}
func (e *extractor) stmt(s ast.Stmt,depth int) map[string]any {
    if depth>64 { reject() }
    switch n:=s.(type) {
    case *ast.BlockStmt:
        return e.sequence(n.List,depth+1)
    case *ast.ExprStmt:
        call,ok:=n.X.(*ast.CallExpr);if !ok { reject() };name,ok:=call.Fun.(*ast.Ident);if !ok { reject() };builtin,ok:=e.info.Uses[name].(*types.Builtin);if !ok { reject() }
        if builtin.Name()=="copy" { return map[string]any{"kind":"effect","value":e.sliceCopy(call,depth+1)} }
        if builtin.Name()=="clear" && !call.Ellipsis.IsValid() && len(call.Args)==1 { if _,ok:=call.Args[0].(*ast.Ident);!ok { reject() };slice:=e.expr(call.Args[0],depth+1);if !strings.HasPrefix(slice["type"].(string),"slice:") { reject() };length,_:=e.sliceLimits(call.Args[0]);return map[string]any{"kind":"effect","value":map[string]any{"kind":"sliceClear","type":"i32","array":slice,"count":length}} }
        reject()
    case *ast.ReturnStmt:
        if len(n.Results)!=1 { reject() };return map[string]any{"kind":"return","value":e.expr(n.Results[0],0)}
    case *ast.IfStmt:
        if n.Init!=nil { reject() };condition:=e.expr(n.Cond,0);beforeLengths:=map[types.Object]int{};beforeUppers:=map[types.Object]int{};beforeLowers:=map[types.Object]int{};beforeCaps:=map[types.Object]int{};for obj,n:=range e.bounds { beforeLengths[obj]=n };for obj,n:=range e.upperBounds { beforeUppers[obj]=n };for obj,n:=range e.lowerBounds { beforeLowers[obj]=n };for obj,n:=range e.capacities { beforeCaps[obj]=n }
        e.branchDepth++;yes:=e.stmt(n.Body,depth+1);e.branchDepth--;yesLengths:=e.bounds;yesUppers:=e.upperBounds;yesLowers:=e.lowerBounds;yesCaps:=e.capacities;e.bounds=map[types.Object]int{};e.upperBounds=map[types.Object]int{};e.lowerBounds=map[types.Object]int{};e.capacities=map[types.Object]int{};for obj,n:=range beforeLengths { e.bounds[obj]=n };for obj,n:=range beforeUppers { e.upperBounds[obj]=n };for obj,n:=range beforeLowers { e.lowerBounds[obj]=n };for obj,n:=range beforeCaps { e.capacities[obj]=n }
        otherwise:=map[string]any{"kind":"sequence","items":[]map[string]any{}};if n.Else!=nil { e.branchDepth++;otherwise=e.stmt(n.Else,depth+1);e.branchDepth-- }
        for obj:=range beforeLengths { if yesLengths[obj]!=e.bounds[obj] { e.bounds[obj]=-1 };if yesUppers[obj]>e.upperBounds[obj] { e.upperBounds[obj]=yesUppers[obj] };if yesLowers[obj]<e.lowerBounds[obj] { e.lowerBounds[obj]=yesLowers[obj] };if yesCaps[obj]!=e.capacities[obj] { if yesCaps[obj]==-1 || e.capacities[obj]==-1 { e.capacities[obj]=-1 } else { e.capacities[obj]=-2 } } }
        return map[string]any{"kind":"if","condition":condition,"then":yes,"else":otherwise}
    case *ast.DeclStmt:
        decl,ok:=n.Decl.(*ast.GenDecl); if !ok || decl.Tok!=token.VAR || len(decl.Specs)!=1 { reject() }
        spec,ok:=decl.Specs[0].(*ast.ValueSpec); if !ok || len(spec.Names)!=1 || len(spec.Values)>1 || spec.Names[0].Name=="_" { reject() }
        obj:=e.info.Defs[spec.Names[0]]; if obj==nil { reject() }; k:=kind(obj.Type());var value map[string]any
        if len(spec.Values)==0 { if strings.HasPrefix(k,"slice:") { e.bounds[obj]=0;e.upperBounds[obj]=0;e.lowerBounds[obj]=0;e.capacities[obj]=0 };value=zeroValue(obj.Type()) } else { if strings.HasPrefix(k,"slice:") { e.bounds[obj],e.capacities[obj]=e.sliceLimits(spec.Values[0]);e.upperBounds[obj]=e.sliceUpper(spec.Values[0]);e.lowerBounds[obj]=e.sliceLower(spec.Values[0]);value=e.sliceValue(spec.Values[0],k,0) } else { value=e.expr(spec.Values[0],0) } }
        e.nextVar++;name:=fmt.Sprintf("l%d",e.nextVar);e.vars[obj]=name
        return map[string]any{"kind":"local","name":name,"type":k,"new":true,"value":value}
    case *ast.AssignStmt:
        if len(n.Lhs)!=1 || len(n.Rhs)!=1 { reject() }
        if target,ok:=n.Lhs[0].(*ast.Ident);ok && n.Tok==token.ASSIGN && e.frozen[e.info.Uses[target]] {
            obj:=e.info.Uses[target];name,ok:=e.vars[obj];if !ok { reject() };t:=kind(obj.Type());if !strings.HasPrefix(t,"struct:") { reject() }
            value:=e.expr(n.Rhs[0],depth+1);if value["type"]!=t { reject() }
            pointer:=map[string]any{"kind":"addressStruct","type":"ptr:"+t,"value":map[string]any{"kind":"variable","type":t,"name":name}}
            return map[string]any{"kind":"structWrite","pointer":pointer,"value":value}
        }
        if deref,ok:=n.Lhs[0].(*ast.StarExpr);ok {
            if n.Tok!=token.ASSIGN { reject() };pointer:=e.expr(deref.X,depth+1);value:=e.expr(n.Rhs[0],depth+1);t:=kind(e.info.TypeOf(deref));if !strings.HasPrefix(t,"struct:") || pointer["type"]!="ptr:"+t || value["type"]!=t { reject() }
            return map[string]any{"kind":"structWrite","pointer":pointer,"value":value}
        }
        if selector,ok:=n.Lhs[0].(*ast.SelectorExpr); ok {
            if selection:=e.info.Selections[selector]; selection!=nil && selection.Kind()==types.FieldVal {
                if len(selection.Index())!=1 { reject() };id,ok:=selector.X.(*ast.Ident);if !ok { reject() };obj:=e.info.Uses[id];if _,ok:=e.vars[obj]; !ok || !(strings.HasPrefix(kind(obj.Type()),"struct:") || strings.HasPrefix(kind(obj.Type()),"ptr:struct:")) { reject() }
                value:=e.expr(n.Rhs[0],0);fieldType:=kind(e.info.TypeOf(selector));if value["type"]!=fieldType { reject() }
                if n.Tok!=token.ASSIGN { ops:=map[token.Token]string{token.ADD_ASSIGN:"add",token.SUB_ASSIGN:"sub",token.MUL_ASSIGN:"mul"};op,ok:=ops[n.Tok];if !ok || (fieldType!="i32" && fieldType!="i64") { reject() };value=map[string]any{"kind":"binary","type":fieldType,"op":op,"left":e.expr(selector,0),"right":value} }
                return map[string]any{"kind":"objectSet","object":e.expr(selector.X,0),"field":selector.Sel.Name,"value":value}
            }
        }
        if index,ok:=n.Lhs[0].(*ast.IndexExpr); ok {
            array,offset:=e.sliceIndex(index,depth+1);value:=e.expr(n.Rhs[0],0);fieldType:=kind(e.info.TypeOf(index))
            if array["type"]!="slice:"+fieldType || value["type"]!=fieldType { reject() }
            if n.Tok!=token.ASSIGN { ops:=map[token.Token]string{token.ADD_ASSIGN:"add",token.SUB_ASSIGN:"sub",token.MUL_ASSIGN:"mul"};op,ok:=ops[n.Tok];if !ok || (fieldType!="i32" && fieldType!="i64") { reject() };value=map[string]any{"kind":"binary","type":fieldType,"op":op,"left":e.expr(index,0),"right":value} }
            return map[string]any{"kind":"arraySet","array":array,"index":offset,"value":value}
        }
        compoundOps:=map[token.Token]string{token.ADD_ASSIGN:"add",token.SUB_ASSIGN:"sub",token.MUL_ASSIGN:"mul",token.QUO_ASSIGN:"div",token.REM_ASSIGN:"rem",token.AND_ASSIGN:"bitAnd",token.OR_ASSIGN:"bitOr",token.XOR_ASSIGN:"bitXor",token.AND_NOT_ASSIGN:"bitAndNot"}
        if op,ok:=compoundOps[n.Tok];ok {
            var obj types.Object
            switch target:=n.Lhs[0].(type) { case *ast.Ident: obj=e.info.Uses[target]; case *ast.SelectorExpr: obj=e.info.Uses[target.Sel]; default: reject() }
            if obj==nil { reject() }; t:=kind(obj.Type()); if t!="i32" && t!="i64" && t!="u8" && t!="u16" && t!="u32" && t!="u64" { reject() }
            left:=e.expr(n.Lhs[0],0);right:=e.expr(n.Rhs[0],0);if right["type"]!=t { reject() }
            value:=map[string]any{"kind":"binary","type":t,"op":op,"left":left,"right":right}
            if name,ok:=e.vars[obj]; ok { return map[string]any{"kind":"local","name":name,"type":t,"new":false,"value":value} }
            if name,ok:=e.globals[obj]; ok { return map[string]any{"kind":"globalSet","name":name,"type":t,"value":value} };reject()
        }
        if n.Tok!=token.DEFINE && n.Tok!=token.ASSIGN { reject() }
        if selector,ok:=n.Lhs[0].(*ast.SelectorExpr); ok {
            if n.Tok!=token.ASSIGN { reject() }; name,ok:=e.globals[e.info.Uses[selector.Sel]]; if !ok { reject() }
            return map[string]any{"kind":"globalSet","name":name,"type":kind(e.info.TypeOf(selector)),"value":e.expr(n.Rhs[0],0)}
        }
        id,ok:=n.Lhs[0].(*ast.Ident); if !ok || id.Name=="_" { reject() }
        var obj types.Object
        if n.Tok==token.DEFINE { obj=e.info.Defs[id]; if obj==nil { reject() }; if strings.HasPrefix(kind(obj.Type()),"slice:") { e.bounds[obj],e.capacities[obj]=e.sliceLimits(n.Rhs[0]);e.upperBounds[obj]=e.sliceUpper(n.Rhs[0]);e.lowerBounds[obj]=e.sliceLower(n.Rhs[0]) };e.nextVar++; e.vars[obj]=fmt.Sprintf("l%d",e.nextVar) } else { obj=e.info.Uses[id];if obj!=nil && strings.HasPrefix(kind(obj.Type()),"slice:") { if global,ok:=e.globals[obj];ok { return map[string]any{"kind":"globalSet","name":global,"type":kind(obj.Type()),"value":e.sliceValue(n.Rhs[0],kind(obj.Type()),0)} };name,ok:=e.vars[obj];if !ok { reject() };value:=e.sliceValue(n.Rhs[0],kind(obj.Type()),0);length,capacity:=e.sliceLimits(n.Rhs[0]);upper:=e.sliceUpper(n.Rhs[0]);lower:=e.sliceLower(n.Rhs[0]);if depth!=2 && (e.loopDepth>0 || e.branchDepth==0) && (e.bounds[obj]!=length || e.capacities[obj]!=capacity || e.upperBounds[obj]!=upper || e.lowerBounds[obj]!=lower) && !(e.loopDepth>0 && e.loopAppendAllowed[obj] && e.selfAppend(obj,n.Rhs[0])>0) { reject() };e.bounds[obj]=length;e.upperBounds[obj]=upper;e.lowerBounds[obj]=lower;e.capacities[obj]=capacity;return map[string]any{"kind":"local","name":name,"type":kind(obj.Type()),"new":false,"value":value} } }
        name,ok:=e.vars[obj]; if !ok { if global,exists:=e.globals[obj]; exists && n.Tok==token.ASSIGN { return map[string]any{"kind":"globalSet","name":global,"type":kind(obj.Type()),"value":e.expr(n.Rhs[0],0)} }; reject() }
        return map[string]any{"kind":"local", "name":name,"type":kind(obj.Type()),"new":n.Tok==token.DEFINE,"value":e.expr(n.Rhs[0],0)}
    case *ast.IncDecStmt:
        if n.Tok!=token.INC && n.Tok!=token.DEC { reject() };op:="add";if n.Tok==token.DEC { op="sub" }
        if selector,ok:=n.X.(*ast.SelectorExpr);ok {
            selection:=e.info.Selections[selector];id,ok:=selector.X.(*ast.Ident);if !ok || selection==nil || selection.Kind()!=types.FieldVal || len(selection.Index())!=1 { reject() };obj:=e.info.Uses[id];if _,ok:=e.vars[obj];!ok || !(strings.HasPrefix(kind(obj.Type()),"struct:") || strings.HasPrefix(kind(obj.Type()),"ptr:struct:")) { reject() }
            t:=kind(e.info.TypeOf(selector));if t!="i32" && t!="i64" { reject() };value:=map[string]any{"kind":"binary","type":t,"op":op,"left":e.expr(selector,0),"right":map[string]any{"kind":"literal","type":t,"value":"1"}}
            return map[string]any{"kind":"objectSet","object":e.expr(selector.X,0),"field":selector.Sel.Name,"value":value}
        }
        if index,ok:=n.X.(*ast.IndexExpr);ok {
            array,offset:=e.sliceIndex(index,depth+1);t:=kind(e.info.TypeOf(index));if t!="i32" && t!="i64" { reject() };value:=map[string]any{"kind":"binary","type":t,"op":op,"left":e.expr(index,0),"right":map[string]any{"kind":"literal","type":t,"value":"1"}}
            return map[string]any{"kind":"arraySet","array":array,"index":offset,"value":value}
        }
        id,ok:=n.X.(*ast.Ident); if !ok || (n.Tok!=token.INC && n.Tok!=token.DEC) { reject() }
        obj:=e.info.Uses[id]; if obj==nil { reject() }; t:=kind(obj.Type()); if t!="i32" && t!="i64" && t!="u8" && t!="u16" && t!="u32" && t!="u64" { reject() }
        value:=map[string]any{"kind":"binary","type":t,"op":op,"left":e.expr(id,0),"right":map[string]any{"kind":"literal","type":t,"value":"1"}}
        if name,ok:=e.vars[obj]; ok { return map[string]any{"kind":"local","name":name,"type":t,"new":false,"value":value} }
        if name,ok:=e.globals[obj]; ok { return map[string]any{"kind":"globalSet","name":name,"type":t,"value":value} }
        reject()
    case *ast.BranchStmt:
        if n.Tok!=token.BREAK && n.Tok!=token.CONTINUE { reject() }
        result:=map[string]any{"kind":"continue"};if n.Tok==token.BREAK { result["kind"]="break" };if n.Label!=nil { result["label"]=n.Label.Name };return result
    case *ast.LabeledStmt:
        switch n.Stmt.(type) { case *ast.ForStmt,*ast.RangeStmt,*ast.SwitchStmt: default: reject() }
        result:=e.stmt(n.Stmt,depth+1);items,ok:=result["items"].([]map[string]any);if !ok || len(items)==0 { reject() }
        loop:=items[len(items)-1];if loop["kind"]!="loop" && loop["kind"]!="switch" { reject() };loop["label"]=n.Label.Name;return result
    case *ast.SwitchStmt:
        // Slice/aggregate flow analysis currently models loops and if branches,
        // not case joins. Reject those values until their bounds can be merged.
        safe:=true;ast.Inspect(n,func(node ast.Node) bool {
            expression,ok:=node.(ast.Expr);if !ok { return true };t:=e.info.TypeOf(expression);if t==nil { return true }
            switch t.Underlying().(type) { case *types.Slice,*types.Array,*types.Map,*types.Pointer,*types.Struct,*types.Interface,*types.Chan: safe=false }
            return safe
        });if !safe { reject() }
        out:=[]map[string]any{};drops:=[]string{}
        if n.Init!=nil { init:=e.stmt(n.Init,depth+1);out=append(out,init);if init["kind"]=="local" && init["new"]==true { drops=append(drops,init["name"].(string)) } }
        tagKind:="bool";tag:=map[string]any{"kind":"literal","type":"bool","value":true}
        if n.Tag!=nil { tagKind=kind(e.info.TypeOf(n.Tag));if tagKind!="bool" && tagKind!="i32" && tagKind!="i64" && tagKind!="bytes" { reject() };tag=e.expr(n.Tag,0) }
        e.nextVar++;name:=fmt.Sprintf("@switch_%d",e.nextVar);drops=append(drops,name)
        out=append(out,map[string]any{"kind":"local","name":name,"type":tagKind,"new":true,"value":tag})
        cases:=[]map[string]any{}
        for caseIndex,entry:=range n.Body.List {
            clause,ok:=entry.(*ast.CaseClause);if !ok { reject() };statements:=clause.Body;falls:=false
            if len(statements)>0 { if branch,ok:=statements[len(statements)-1].(*ast.BranchStmt);ok && branch.Tok==token.FALLTHROUGH { if branch.Label!=nil { reject() };falls=true;statements=statements[:len(statements)-1] } }
            if falls && caseIndex+1==len(n.Body.List) { reject() }
            body:=[]map[string]any{};for _,part:=range statements { body=append(body,e.stmt(part,depth+1)) };if !falls { body=append(body,map[string]any{"kind":"break"}) }
            wrapped:=map[string]any{"kind":"sequence","items":body}
            if clause.List==nil { cases=append(cases,map[string]any{"condition":nil,"body":wrapped});continue }
            for i,test:=range clause.List {
                value:=e.expr(test,0);if value["type"]!=tagKind { reject() }
                cond:=map[string]any{"kind":"binary","type":"bool","op":"eq","left":map[string]any{"kind":"variable","type":tagKind,"name":name},"right":value}
                bodyValue:=wrapped;if i+1<len(clause.List) { bodyValue=map[string]any{"kind":"sequence","items":[]map[string]any{}} }
                cases=append(cases,map[string]any{"condition":cond,"body":bodyValue})
            }
        }
        out=append(out,map[string]any{"kind":"switch","cases":cases,"dropNames":drops});return map[string]any{"kind":"sequence","items":out}
    case *ast.RangeStmt:
        if n.Tok!=token.DEFINE && n.Tok!=token.ASSIGN { reject() };key,ok:=n.Key.(*ast.Ident);if !ok { reject() }
        var value *ast.Ident;if n.Value!=nil { value,ok=n.Value.(*ast.Ident);if !ok { reject() } }
        source,ok:=n.X.(*ast.Ident);if !ok { reject() };sourceObject:=e.info.Uses[source];bound,ok:=e.bounds[sourceObject];sliceType:=kind(sourceObject.Type());if !ok { if _,global:=e.globals[sourceObject];!global || !strings.HasPrefix(sliceType,"slice:u") { reject() };bound=-1;e.lowerBounds[sourceObject]=0;e.upperBounds[sourceObject]=1000000 };if !strings.HasPrefix(sliceType,"slice:") { reject() };element:=strings.TrimPrefix(sliceType,"slice:")
        items:=[]map[string]any{};valueName:="";indexName:=""
        if key.Name!="_" {
            if n.Tok!=token.DEFINE { reject() };obj:=e.info.Defs[key];if obj==nil || !types.Identical(obj.Type(),types.Typ[types.Int]) { reject() };e.nextVar++;indexName=fmt.Sprintf("l%d",e.nextVar);e.vars[obj]=indexName;e.rangeIndexes[obj]=bound;e.rangeUppers[obj]=e.upperBounds[sourceObject];stable:=true;ast.Inspect(n.Body,func(item ast.Node) bool { if assign,ok:=item.(*ast.AssignStmt);ok { for _,target:=range assign.Lhs { if id,ok:=target.(*ast.Ident);ok && e.info.Uses[id]==sourceObject { stable=false } } };return true });if stable { e.rangeSources[obj]=sourceObject };items=append(items,map[string]any{"kind":"local","name":indexName,"type":"i32","new":true,"value":map[string]any{"kind":"literal","type":"i32","value":"0"}})
        }
        if value!=nil && value.Name!="_" {
            var obj types.Object;if n.Tok==token.DEFINE { obj=e.info.Defs[value];if obj==nil { reject() };e.nextVar++;e.vars[obj]=fmt.Sprintf("l%d",e.nextVar);items=append(items,map[string]any{"kind":"local","name":e.vars[obj],"type":element,"new":true,"value":zeroValue(obj.Type())}) } else { obj=e.info.Uses[value];if obj==nil { reject() } }
            valueName,ok=e.vars[obj];if !ok || kind(obj.Type())!=element { reject() }
        }
        if indexName=="" && valueName=="" { reject() }
        e.nextVar++;counter:=fmt.Sprintf("l%d",e.nextVar);zero:=map[string]any{"kind":"literal","type":"i32","value":"0"};one:=map[string]any{"kind":"literal","type":"i32","value":"1"};counterValue:=map[string]any{"kind":"variable","type":"i32","name":counter}
        items=append(items,map[string]any{"kind":"local","name":counter,"type":"i32","new":true,"value":zero})
        e.nextVar++;captured:=fmt.Sprintf("l%d",e.nextVar);items=append(items,map[string]any{"kind":"local","name":captured,"type":sliceType,"new":true,"value":e.expr(source,depth+1)})
        var limit map[string]any;if bound<0 { limit=map[string]any{"kind":"length","type":"i32","value":map[string]any{"kind":"variable","type":sliceType,"name":captured}} } else { limit=map[string]any{"kind":"literal","type":"i32","value":fmt.Sprint(bound)} }
        condition:=map[string]any{"kind":"binary","type":"bool","op":"lt","left":counterValue,"right":limit}
        bodyItems:=[]map[string]any{};if indexName!="" { bodyItems=append(bodyItems,map[string]any{"kind":"local","name":indexName,"type":"i32","new":false,"value":counterValue}) }
        if valueName!="" { array:=map[string]any{"kind":"variable","type":sliceType,"name":captured};load:=map[string]any{"kind":"sliceRangeLoad","type":element,"array":array,"index":counterValue};bodyItems=append(bodyItems,map[string]any{"kind":"local","name":valueName,"type":element,"new":false,"value":load}) }
        iterationsLower:=e.lowerBounds[sourceObject];budgets:=e.rangeAppendBudgets(n.Body,e.upperBounds[sourceObject]);perIteration:=e.rangeAppendBudgets(n.Body,1);straight:=true;ast.Inspect(n.Body,func(item ast.Node) bool { switch item.(type) { case *ast.IfStmt,*ast.BranchStmt,*ast.ReturnStmt,*ast.ForStmt,*ast.RangeStmt: straight=false };return true });beforeLengths:=map[types.Object]int{};beforeUppers:=map[types.Object]int{};beforeLowers:=map[types.Object]int{};beforeCaps:=map[types.Object]int{};for obj:=range budgets { beforeLengths[obj]=e.bounds[obj];beforeUppers[obj]=e.upperBounds[obj];beforeLowers[obj]=e.lowerBounds[obj];beforeCaps[obj]=e.capacities[obj] }
        savedAllowed:=e.loopAppendAllowed;e.loopAppendAllowed=map[types.Object]bool{};if e.loopDepth==0 { for obj:=range budgets { e.loopAppendAllowed[obj]=true } };e.loopDepth++;loopBody:=e.stmt(n.Body,depth+1);e.loopDepth--;e.loopAppendAllowed=savedAllowed
        for obj,extra:=range budgets { upper:=beforeUppers[obj]+extra;lower:=beforeLowers[obj];if straight { lower+=perIteration[obj]*iterationsLower };if lower==upper { e.bounds[obj]=lower } else if extra==0 { e.bounds[obj]=beforeLengths[obj] } else { e.bounds[obj]=-1 };e.upperBounds[obj]=upper;e.lowerBounds[obj]=lower;e.capacities[obj]=beforeCaps[obj] }
        bodyItems=append(bodyItems,loopBody);body:=map[string]any{"kind":"sequence","items":bodyItems}
        post:=map[string]any{"kind":"local","name":counter,"type":"i32","new":false,"value":map[string]any{"kind":"binary","type":"i32","op":"add","left":counterValue,"right":one}}
        items=append(items,map[string]any{"kind":"loop","condition":condition,"body":body,"post":post});return map[string]any{"kind":"sequence","items":items}
    case *ast.ForStmt:
        out:=[]map[string]any{}; if n.Init!=nil { out=append(out,e.stmt(n.Init,depth+1)) }
        condition:=map[string]any{"kind":"literal","type":"bool","value":true}
        if n.Cond!=nil { condition=e.expr(n.Cond,0) }
        e.loopDepth++;body:=e.stmt(n.Body,depth+1);e.loopDepth--;post:=map[string]any{"kind":"sequence","items":[]map[string]any{}}
        if n.Post!=nil { post=e.stmt(n.Post,depth+1) }
        out=append(out,map[string]any{"kind":"loop","condition":condition,"body":body,"post":post})
        return map[string]any{"kind":"sequence","items":out}
    };reject();return nil
}
func main() {
    defer func(){ if recover()!=nil { fmt.Fprintln(os.Stderr,"unsupported Go source");os.Exit(2) } }()
    if len(os.Args)==2 && os.Args[1]=="graph" { extractGraph(); return }
    source,err:=io.ReadAll(io.LimitReader(os.Stdin,33554433));if err!=nil || len(source)>33554432 { reject() }
    type inputFile struct { Path string `json:"path"`; Source string `json:"source"` }; inputs:=[]inputFile{}
    if len(os.Args)==2 && os.Args[1]=="multi" { if json.Unmarshal(source,&inputs)!=nil || len(inputs)<1 || len(inputs)>100 { reject() } } else { if len(os.Args)!=1 || len(source)>1048576 { reject() }; inputs=[]inputFile{{"source.go",string(source)}} }
    fset:=token.NewFileSet(); files:=[]*ast.File{};paths:=map[*ast.File]string{};names:=map[string]bool{}
    for _,input:=range inputs { if input.Path=="" || !plainSourceName(input.Path) || names[input.Path] || len(input.Source)>1048576 { reject() }; names[input.Path]=true; file,err:=parser.ParseFile(fset,input.Path,input.Source,parser.AllErrors|parser.ParseComments);if err!=nil || len(file.Imports)>0 { reject() }; for _,group:=range file.Comments { for _,comment:=range group.List { text:=strings.TrimSpace(comment.Text); if strings.HasPrefix(text,"//go:") || strings.HasPrefix(text,"// +build") || strings.HasPrefix(text,"//export") || strings.HasPrefix(text,"/*go:") { reject() } } };files=append(files,file);paths[file]=input.Path }
    info:=&types.Info{Types:map[ast.Expr]types.TypeAndValue{},Defs:map[*ast.Ident]types.Object{},Uses:map[*ast.Ident]types.Object{},Selections:map[*ast.SelectorExpr]*types.Selection{}}
    conf:=types.Config{};pkg,err:=conf.Check("source",fset,files,info);if err!=nil { reject() }
    e:=extractor{info:info,functions:map[types.Object]string{}}
    for _,file:=range files { for _,decl:=range file.Decls { if gen,ok:=decl.(*ast.GenDecl);ok && gen.Tok==token.TYPE { for _,spec:=range gen.Specs { ts,ok:=spec.(*ast.TypeSpec);if !ok || ts.TypeParams!=nil || ts.Assign.IsValid() { reject() };if _,ok:=ts.Type.(*ast.StructType);!ok { reject() };kind(info.Defs[ts.Name].Type()) };continue };fn,ok:=decl.(*ast.FuncDecl); if !ok || fn.Recv!=nil || fn.Type.TypeParams!=nil || fn.Body==nil { reject() };obj:=info.Defs[fn.Name]; if obj==nil || obj.Pkg()!=pkg { reject() }; e.functions[obj]=fn.Name.Name } }
    result:=[]map[string]any{}
    for _,file:=range files { for _,decl:=range file.Decls { fn,ok:=decl.(*ast.FuncDecl);if !ok { continue }; obj:=info.Defs[fn.Name];sig,ok:=obj.Type().(*types.Signature);if !ok || sig.Variadic() || sig.Results().Len()!=1 || sig.Params().Len()>64 { reject() }
        params:=[]map[string]any{};e.vars=map[types.Object]string{};e.bounds=map[types.Object]int{};e.upperBounds=map[types.Object]int{};e.lowerBounds=map[types.Object]int{};e.capacities=map[types.Object]int{};e.rangeIndexes=map[types.Object]int{};e.rangeUppers=map[types.Object]int{};e.rangeSources=map[types.Object]types.Object{};e.freezeAddressed(fn.Body)
        if (strings.HasPrefix(kind(sig.Results().At(0).Type()),"slice:") || strings.HasPrefix(kind(sig.Results().At(0).Type()),"struct:") || strings.HasPrefix(kind(sig.Results().At(0).Type()),"ptr:")) { reject() }
        for i:=0;i<sig.Params().Len();i++ { p:=sig.Params().At(i);k:=kind(p.Type());if p.Name()=="" || p.Name()=="_" || strings.HasPrefix(k,"slice:") && !strings.HasPrefix(k,"slice:u") || strings.HasPrefix(k,"struct:") || strings.HasPrefix(k,"ptr:") { reject() }; name:=fmt.Sprintf("p%d",i); e.vars[p]=name;if strings.HasPrefix(k,"slice:u") { e.bounds[p]=-1;e.capacities[p]=-1;e.lowerBounds[p]=0;e.upperBounds[p]=1000000 };params=append(params,map[string]any{"name":name,"type":k}) }
        result=append(result,map[string]any{"name":fn.Name.Name,"source":paths[file],"public":ast.IsExported(fn.Name.Name),"params":params,"returns":kind(sig.Results().At(0).Type()),"body":e.stmt(fn.Body,0)})
    } }
    out,err:=json.Marshal(map[string]any{"functions":result});if err!=nil || len(out)>8388608 { reject() };os.Stdout.Write(out)
}
