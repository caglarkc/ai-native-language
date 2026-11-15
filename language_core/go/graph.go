package main

import (
    "encoding/json"
    "fmt"
    "go/ast"
    "go/parser"
    "go/token"
    "go/types"
    "io"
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
        if item.Path=="" || item.Package=="" || seen[item.Path] || len(item.Source)>1048576 { reject() };seen[item.Path]=true
        f,err:=parser.ParseFile(fset,item.Path,item.Source,parser.AllErrors|parser.ParseComments);if err!=nil { reject() }
        for _,group:=range f.Comments { for _,comment:=range group.List { text:=strings.TrimSpace(comment.Text);if strings.HasPrefix(text,"//go:") || strings.HasPrefix(text,"// +build") || strings.HasPrefix(text,"//export") || strings.HasPrefix(text,"/*go:") { reject() } } }
        if edges[item.Package]==nil { edges[item.Package]=map[string]bool{} }
        for _,imp:=range f.Imports { if imp.Name!=nil && (imp.Name.Name=="." || imp.Name.Name=="_") { reject() }; name,err:=strconv.Unquote(imp.Path.Value);if err!=nil || name=="" { reject() };edges[item.Package][name]=true }
        files[item.Package]=append(files[item.Package],f);paths[f]=item.Path;packages[f]=item.Package
    }
    info:=&types.Info{Types:map[ast.Expr]types.TypeAndValue{},Defs:map[*ast.Ident]types.Object{},Uses:map[*ast.Ident]types.Object{}}
    g:=graphImporter{fset:fset,files:files,info:info,packages:map[string]*types.Package{},visiting:map[string]bool{}}
    for path:=range files { if _,err:=g.Import(path);err!=nil { reject() } }
    e:=extractor{info:info,functions:map[types.Object]string{}}
    for _,fs:=range files { for _,file:=range fs { for _,decl:=range file.Decls { if gen,ok:=decl.(*ast.GenDecl); ok && gen.Tok==token.IMPORT { continue };fn,ok:=decl.(*ast.FuncDecl);if !ok || fn.Recv!=nil || fn.Type.TypeParams!=nil || fn.Body==nil { reject() };obj:=info.Defs[fn.Name];if obj==nil || obj.Pkg()!=g.packages[packages[file]] { reject() };e.functions[obj]=packages[file]+"::"+fn.Name.Name } } }
    result:=[]map[string]any{}
    for _,fs:=range files { for _,file:=range fs { for _,decl:=range file.Decls { fn,ok:=decl.(*ast.FuncDecl);if !ok { continue };obj:=info.Defs[fn.Name];sig,ok:=obj.Type().(*types.Signature);if !ok || sig.Variadic() || sig.Results().Len()!=1 || sig.Params().Len()>64 { reject() };params:=[]map[string]any{};e.vars=map[types.Object]string{}
        for i:=0;i<sig.Params().Len();i++ { p:=sig.Params().At(i);if p.Name()=="" || p.Name()=="_" { reject() };name:=fmt.Sprintf("p%d",i);e.vars[p]=name;params=append(params,map[string]any{"name":name,"type":kind(p.Type())}) }
        result=append(result,map[string]any{"name":packages[file]+"::"+fn.Name.Name,"source":paths[file],"public":ast.IsExported(fn.Name.Name),"params":params,"returns":kind(sig.Results().At(0).Type()),"body":e.stmt(fn.Body,0)})
    } } }
    graph:=map[string][]string{};for path,imports:=range edges { graph[path]=[]string{};for imp:=range imports { graph[path]=append(graph[path],imp) } }
    out,err:=json.Marshal(map[string]any{"functions":result,"imports":graph});if err!=nil || len(out)>8388608 { reject() };os.Stdout.Write(out)
}
