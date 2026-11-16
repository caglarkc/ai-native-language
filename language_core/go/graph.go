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
    "strconv"
    "strings"
)

type graphFile struct { Path string `json:"path"`; Package string `json:"package"`; Source string `json:"source"` }
type graphImporter struct { fset *token.FileSet; files map[string][]*ast.File; info *types.Info; packages map[string]*types.Package; visiting map[string]bool }
func (g *graphImporter) Import(path string) (*types.Package,error) {
    if p:=g.packages[path];p!=nil { return p,nil }
    files,ok:=g.files[path];if !ok || g.visiting[path] { return nil,fmt.Errorf("unresolved or cyclic package") }
    g.visiting[path]=true
    p,err:=(&types.Config{Importer:g}).Check(path,g.fset,files,g.info)
    delete(g.visiting,path);if err!=nil { return nil,err };g.packages[path]=p;return p,nil
}
func extractGraph() {
    data,err:=io.ReadAll(io.LimitReader(os.Stdin,33554433));if err!=nil || len(data)>33554432 { reject() }
    var inputs []graphFile;if json.Unmarshal(data,&inputs)!=nil || len(inputs)<1 || len(inputs)>100 { reject() }
    fset:=token.NewFileSet();files:=map[string][]*ast.File{};paths:=map[*ast.File]string{};packages:=map[*ast.File]string{};seen:=map[string]bool{};edges:=map[string]map[string]bool{}
    for _,item:=range inputs {
        if item.Path=="" || !plainSourceName(item.Path) || item.Package=="" || seen[item.Path] || len(item.Source)>1048576 { reject() };seen[item.Path]=true
        f,err:=parser.ParseFile(fset,item.Path,item.Source,parser.AllErrors|parser.ParseComments);if err!=nil { reject() }
        for _,group:=range f.Comments { for _,comment:=range group.List { text:=strings.TrimSpace(comment.Text);if strings.HasPrefix(text,"//go:") || strings.HasPrefix(text,"// +build") || strings.HasPrefix(text,"//export") || strings.HasPrefix(text,"/*go:") { reject() } } }
        if edges[item.Package]==nil { edges[item.Package]=map[string]bool{} }
        for _,imp:=range f.Imports { if imp.Name!=nil && (imp.Name.Name==".") { reject() }; name,err:=strconv.Unquote(imp.Path.Value);if err!=nil || name=="" { reject() };edges[item.Package][name]=true }
        files[item.Package]=append(files[item.Package],f);paths[f]=item.Path;packages[f]=item.Package
    }
    info:=&types.Info{Types:map[ast.Expr]types.TypeAndValue{},Defs:map[*ast.Ident]types.Object{},Uses:map[*ast.Ident]types.Object{},Selections:map[*ast.SelectorExpr]*types.Selection{}}
    g:=graphImporter{fset:fset,files:files,info:info,packages:map[string]*types.Package{},visiting:map[string]bool{}}
    for path:=range files { if _,err:=g.Import(path);err!=nil { reject() } }
    e:=extractor{info:info,functions:map[types.Object]string{},globals:map[types.Object]string{}}
    state:=[]map[string]any{}
    for _,fs:=range files { for _,file:=range fs { for _,decl:=range file.Decls {
        gen,ok:=decl.(*ast.GenDecl);if !ok || gen.Tok==token.IMPORT { continue };if gen.Tok==token.TYPE { for _,spec:=range gen.Specs { ts,ok:=spec.(*ast.TypeSpec);if !ok || ts.TypeParams!=nil || ts.Assign.IsValid() { reject() };if _,ok:=ts.Type.(*ast.StructType);!ok { reject() };kind(info.Defs[ts.Name].Type()) };continue };if gen.Tok!=token.VAR { reject() }
        for _,item:=range gen.Specs {
            spec,ok:=item.(*ast.ValueSpec);if !ok || len(spec.Names)!=1 || spec.Names[0].Name=="_" || len(spec.Values)>1 { reject() }
            obj:=info.Defs[spec.Names[0]];if obj==nil { reject() }; k:=kind(obj.Type());if strings.HasPrefix(k,"slice:") && !strings.HasPrefix(k,"slice:u") || strings.HasPrefix(k,"struct:") || strings.HasPrefix(k,"ptr:") { reject() }; name:=packages[file]+"::"+spec.Names[0].Name;e.globals[obj]=name
            if strings.HasPrefix(k,"slice:u") {
                initial:=map[string]any{"kind":"goUnsignedSliceNil"}
                if len(spec.Values)!=0 {
                    switch value:=spec.Values[0].(type) {
                    case *ast.Ident: if _,ok:=info.Uses[value].(*types.Nil);!ok { reject() }
                    case *ast.CompositeLit:
                        if len(value.Elts)>1000000 { reject() };values:=[]string{}
                        for _,item:=range value.Elts { if _,ok:=item.(*ast.KeyValueExpr);ok { reject() };v:=info.Types[item].Value;if v==nil { reject() };n,ok:=constant.Uint64Val(v);if !ok { reject() };values=append(values,fmt.Sprint(n)) }
                        initial=map[string]any{"kind":"goUnsignedSliceLiteral","values":values}
                    default: reject()
                    }
                }
                state=append(state,map[string]any{"name":name,"type":map[string]any{"kind":k},"initial":initial});continue
            }
            var initial any
            if len(spec.Values)==0 { if k=="bool" { initial=false } else if k=="bytes" { initial=[]int{} } else if k=="f64" || k=="f32" { initial="0000000000000000" } else { initial="0" } } else {
                v:=info.Types[spec.Values[0]].Value;if v==nil { reject() }
                if k=="f32" { n,_:=constant.Float32Val(v);if math.IsInf(float64(n),0) || math.IsNaN(float64(n)) { reject() };initial=fmt.Sprintf("%016x",math.Float64bits(float64(n))) } else if k=="f64" { n,_:=constant.Float64Val(v);if math.IsInf(n,0) || math.IsNaN(n) { reject() };initial=fmt.Sprintf("%016x",math.Float64bits(n)) } else if k=="bool" { initial=constant.BoolVal(v) } else if k=="bytes" { bs:=[]int{};for _,b:=range []byte(constant.StringVal(v)) { bs=append(bs,int(b)) };initial=bs } else if strings.HasPrefix(k,"u") { n,ok:=constant.Uint64Val(v);if !ok { reject() };initial=fmt.Sprint(n) } else { n,ok:=constant.Int64Val(v);if !ok { reject() };initial=fmt.Sprint(n) }
            }
            if strings.HasPrefix(k,"u") { state=append(state,map[string]any{"name":name,"type":map[string]any{"kind":"bigint"},"constraint":"unsigned:"+k,"initial":initial}) } else if k=="f32" { state=append(state,map[string]any{"name":name,"type":map[string]any{"kind":"f64"},"constraint":"binary32","initial":initial}) } else { state=append(state,map[string]any{"name":name,"type":map[string]any{"kind":k},"initial":initial}) }
        }
    } } }
    initOrdinals:=map[*ast.FuncDecl]int{}
    for _,fs:=range files { for _,file:=range fs { ordinal:=0;for _,decl:=range file.Decls { if gen,ok:=decl.(*ast.GenDecl); ok && (gen.Tok==token.IMPORT || gen.Tok==token.VAR || gen.Tok==token.TYPE) { continue };fn,ok:=decl.(*ast.FuncDecl);if !ok || fn.Recv!=nil || fn.Type.TypeParams!=nil || fn.Body==nil { reject() };obj:=info.Defs[fn.Name];if obj==nil || obj.Pkg()!=g.packages[packages[file]] { reject() }; name:=fn.Name.Name
        if name=="init" { ordinal++;initOrdinals[fn]=ordinal;name=fmt.Sprintf("@init:%s:%d",paths[file],ordinal) }
        e.functions[obj]=packages[file]+"::"+name
    } } }
    result:=[]map[string]any{}
    for _,fs:=range files { for _,file:=range fs { for _,decl:=range file.Decls { fn,ok:=decl.(*ast.FuncDecl);if !ok { continue };obj:=info.Defs[fn.Name];sig,ok:=obj.Type().(*types.Signature);isInit:=fn.Name.Name=="init";if !ok || sig.Variadic() || (!isInit && sig.Results().Len()!=1) || (isInit && (sig.Results().Len()!=0 || sig.Params().Len()!=0)) || sig.Params().Len()>64 { reject() };params:=[]map[string]any{};e.vars=map[types.Object]string{};e.bounds=map[types.Object]int{};e.upperBounds=map[types.Object]int{};e.lowerBounds=map[types.Object]int{};e.capacities=map[types.Object]int{};e.rangeIndexes=map[types.Object]int{};e.rangeUppers=map[types.Object]int{};e.rangeSources=map[types.Object]types.Object{};e.freezeAddressed(fn.Body);if !isInit && (strings.HasPrefix(kind(sig.Results().At(0).Type()),"slice:") || strings.HasPrefix(kind(sig.Results().At(0).Type()),"struct:") || strings.HasPrefix(kind(sig.Results().At(0).Type()),"ptr:")) { reject() }
        for i:=0;i<sig.Params().Len();i++ { p:=sig.Params().At(i);k:=kind(p.Type());if p.Name()=="" || p.Name()=="_" || strings.HasPrefix(k,"slice:") && !strings.HasPrefix(k,"slice:u") || strings.HasPrefix(k,"struct:") || strings.HasPrefix(k,"ptr:") { reject() };name:=fmt.Sprintf("p%d",i);e.vars[p]=name;if strings.HasPrefix(k,"slice:u") { e.bounds[p]=-1;e.capacities[p]=-1;e.lowerBounds[p]=0;e.upperBounds[p]=1000000 };params=append(params,map[string]any{"name":name,"type":k}) }
        body:=e.stmt(fn.Body,0);returns:="i32";if isInit { body=map[string]any{"kind":"sequence","items":[]map[string]any{body,{"kind":"return","value":map[string]any{"kind":"literal","type":"i32","value":"0"}}}} } else { returns=kind(sig.Results().At(0).Type()) }
        result=append(result,map[string]any{"name":e.functions[obj],"source":paths[file],"public":ast.IsExported(fn.Name.Name),"params":params,"returns":returns,"body":body,"isInit":isInit,"initOrdinal":initOrdinals[fn]})
    } } }
    graph:=map[string][]string{};for path,imports:=range edges { graph[path]=[]string{};for imp:=range imports { graph[path]=append(graph[path],imp) } }
    out,err:=json.Marshal(map[string]any{"functions":result,"imports":graph,"globals":state});if err!=nil || len(out)>8388608 { reject() };os.Stdout.Write(out)
}
