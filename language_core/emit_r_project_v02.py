"""Experimental R/GMP multi-entry source with a shared project heap."""
import hashlib
import copy
from .codec import fail, canonical
from .multi_project_v02 import shared_class_declarations
from .multi_project_v02 import validate_collection,validate_shared_classes
from .shared_project_v02 import decode_initial_state
from .emit_r_v02 import emit_r
from .schema_v02 import materialize
from .values_v02 import Type


def emit_r_project(collection):
    validate_collection(collection,allow_initializers=True);validate_shared_classes(collection)
    if 'state' not in collection: fail('UNRESOLVED_BINDING','project state contract')
    shared_classes=shared_class_declarations(collection)
    internal_entries={m['name']+'::'+e['name'] for m in collection['modules'] for e in m['exports'] if e.get('sourceManifest',{}).get('profile')=='javascript-script-var-initializer'}
    guard_lifecycle=all(step['module']+'::'+step['name'] in internal_entries for step in collection.get('initializers',[]))
    manifest,initial=decode_initial_state(collection['state']);unsigned_slice=any(d.get('constraint','').startswith('unsigned-slice:') for d in manifest['globals']);parts=[];names={};input_types={}
    for module in collection['modules']:
        for entry in module['exports']:
            key=module['name']+'\0'+entry['name'];suffix=hashlib.sha256(key.encode('utf-8')).hexdigest()[:24];public='run_'+suffix
            if public in names.values(): fail('CONFLICT','public entry name collision')
            program=copy.deepcopy(entry['program']);program['classes']=copy.deepcopy(shared_classes)
            source_manifest=entry.get('sourceManifest',{})
            owned=source_manifest.get('language') in ('c','cpp') and source_manifest.get('cProjectAggregateOwnership') is True
            original=entry['program']; graph=hashlib.sha256(canonical({'classes':original['classes'],'functions':sorted((x for x in original['instructions'] if x.get('op')=='function'),key=lambda x:x['id'])})).hexdigest()
            _,ops=materialize(program);input_types[module['name']+'::'+entry['name']]=[op['type'].kind for op in ops if op['op']=='input'];parts.append('  .entry_'+suffix+' <- '+emit_r(program,global_manifest=manifest,_owned_aggregate=owned,_callback_graph=graph,_project_dynamic=True,_unsigned_slice_project=unsigned_slice));names[module['name']+'::'+entry['name']]=public
    values=[];keys=[]
    for declaration in manifest['globals']:
        name=declaration['name'];value=initial[name];kind=declaration['type']['kind'];keys.append('rawToChar(as.raw(c('+', '.join(str(x) for x in name.encode('utf-8'))+')))')
        if kind=='bool': expression='TRUE' if value else 'FALSE'
        elif kind=='bytes': expression='c('+', '.join(str(x)+'L' for x in value.units)+')' if value.units else 'integer(0)'
        elif kind=='unicode': expression='c('+', '.join(str(x)+'L' for x in value.points)+')' if value.points else 'integer(0)'
        elif kind=='f64': expression='as.raw(c('+', '.join(str(x)+'L' for x in value.bits.to_bytes(8,'big'))+'))'
        elif kind=='dynamic' and value.type.kind in ('jsnull','jsundefined'): expression='list(tag="'+repr(Type(value.type.kind))+'",value=NULL)'
        elif kind in ('i32','i64','bigint'): expression='gmp::as.bigz("'+str(value)+'")'
        elif kind=='ref' and declaration.get('constraint','').startswith('unsigned-slice:') and isinstance(value,dict) and value.get('kind') in ('goUnsignedSliceNil','goUnsignedSliceLiteral'): expression='list(kind="'+value['kind']+'",values='+('c('+', '.join('"'+x+'"' for x in value.get('values',[]))+')' if value.get('values') else 'character(0)')+')'
        else: fail('UNSUPPORTED_FEATURE','R project global initializer')
        values.append(expression)
    if unsigned_slice:
        if collection.get('initializers') or internal_entries or any(k not in ('bool','i32','i64','bigint') for types in input_types.values() for k in types): fail('UNSUPPORTED_FEATURE','R sealed slice project requires scalar inputs and no initializers')
        stack=[collection['modules']]
        while stack:
            node=stack.pop()
            if isinstance(node,dict):
                op=node.get('op')
                if isinstance(op,str) and (op.startswith('js') or op=='effectCall'): fail('UNSUPPORTED_FEATURE','R sealed slice project does not expose effects or JavaScript')
                stack.extend(node.values())
            elif isinstance(node,list): stack.extend(node)
        first=next(iter(names.values()));entry='.entry_'+first.removeprefix('run_')
        api=['  .sealed_records <- list()', '  .sealed_state <- function(token) { for(r in .sealed_records) if(identical(r$token,token)) return(r$state); stop("invalid or closed project") }',
          '  .sealed_new <- function() { p <- '+entry+'$newProject(setNames(list('+', '.join(values)+'),c('+', '.join(keys)+'))); token <- new.env(parent=emptyenv()); .sealed_records[[length(.sealed_records)+1L]] <<- list(token=token,state=p); token }',
          '  .sealed_close <- function(token) { found <- which(vapply(.sealed_records,function(r) identical(r$token,token),logical(1))); if(length(found)!=1L) stop("invalid or closed project"); .sealed_records <<- .sealed_records[-found]; invisible(NULL) }',
          '  .sealed_access <- function(token,name,index) { p <- .sealed_state(token); o <- p$read_internal(name); if(!is.environment(o) || !is.numeric(index) || length(index)!=1L || is.na(index) || index<0 || index!=floor(index) || index>=as.numeric(o$fields$length)) stop("invalid slice access"); list(state=p,object=o,index=as.integer(o$fields$offset)+as.integer(index)+1L) }',
          '  .sealed_read <- function(token,name,index) { x <- .sealed_access(token,name,index); as.character(x$object$fields$data$values[[x$index]]) }',
          '  .sealed_write <- function(token,name,index,value) { x <- .sealed_access(token,name,index); if(!is.character(value) || length(value)!=1L || is.na(value) || nchar(value,type="bytes")>20L || !grepl("^[0-9]+$",value)) stop("invalid slice element"); v <- gmp::as.bigz(value); a <- x$object$fields$data; h <- x$state$heap; ranges <- h$unsigned_ranges[[as.character(a$id)]]; for(r in ranges) if(x$index-1L>=r[[1L]] && x$index-1L<r[[2L]] && (v<0 || v>=gmp::as.bigz(2)^r[[3L]])) stop("invalid slice element"); if(length(h$events)>=100000L) stop("RESOURCE_LIMIT"); h$events[[length(h$events)+1L]] <- list("array_store",a$id,x$index-1L); a$values[x$index] <- list(v); invisible(NULL) }',
          '  .sealed_replace <- function(token,name,values,nil_slice=FALSE) { p <- .sealed_state(token); if(!is.character(values) || anyNA(values) || length(values)>1000000L || !is.logical(nil_slice) || length(nil_slice)!=1L || is.na(nil_slice) || nil_slice && length(values)!=0L) stop("invalid slice"); p$write_internal(name,list(kind=if(nil_slice) "goUnsignedSliceNil" else "goUnsignedSliceLiteral",values=values)); invisible(NULL) }',
          '  .sealed_public <- function(value) { if(inherits(value,"bigz") && length(value)==1L) return(as.character(value)); if(is.null(value) || is.logical(value) && length(value)==1L && !is.na(value) || is.numeric(value) && length(value)==1L && !is.na(value) || is.character(value) && length(value)==1L && !is.na(value)) return(value); stop("UNSUPPORTED_FEATURE: sealed return") }']
        fields=['newInitializedProject=.sealed_new','closeProject=.sealed_close','unsignedSliceRead=.sealed_read','unsignedSliceWrite=.sealed_write','unsignedSliceReplace=.sealed_replace']
        for key,public in names.items():
            count=len(input_types[key]);entry='.entry_'+public.removeprefix('run_');local='.sealed_run_'+public.removeprefix('run_')
            converts='; '.join('if(!is.character(args[['+str(i+1)+'L]]) || length(args[['+str(i+1)+'L]])!=1L) stop("invalid numeric input"); args[['+str(i+1)+'L]] <- gmp::as.bigz(args[['+str(i+1)+'L]])' for i,k in enumerate(input_types[key]) if k in ('i32','i64','bigint'))
            api.append('  '+local+' <- function(...) { args <- list(...); if(length(args)!='+str(count+1)+'L) stop("invalid input count"); args[['+str(count+1)+'L]] <- .sealed_state(args[['+str(count+1)+'L]]); '+converts+(';' if converts else '')+' result <- tryCatch(do.call('+entry+'$run,args),error=function(e) stop("PROJECT_EXECUTION_ERROR")); list(kind=result$kind,value=.sealed_public(result$value)) }')
            fields.append(public+'='+local)
        return {'source':'local({\n'+'\n'.join(parts)+'\n'+'\n'.join(api)+'\n  list('+', '.join(fields)+')\n})\n','public':names,'status':'unverified'}
    def r(value): return 'rawToChar(as.raw(c('+', '.join(str(x) for x in value.encode('utf-8'))+')))'
    classes={};class_mro={}
    for module in collection['modules']:
        for entry in module['exports']:
            own,_=materialize(entry['program']);classes.update(own);class_mro.update(own.mro)
    kinds=('bool','i32','i64','bigint','f64','unicode');tagkeys=', '.join(r(repr(Type(k))) for k in kinds);tagvalues=', '.join(r(k) for k in kinds)
    api=['  .project_value <- function(kind,value) { if(kind=="dynamic") { tags <- setNames(c('+tagvalues+'),c('+tagkeys+')); if(!is.list(value) || is.null(value$tag) || is.null(tags[[value$tag]])) stop("invalid dynamic"); return(list(tag=value$tag,value=.project_value(tags[[value$tag]],value$value))) }; if(kind=="bool") { if(!is.logical(value) || length(value)!=1L || is.na(value)) stop("invalid value") } else if(kind=="i32" || kind=="i64" || kind=="bigint") { if(!inherits(value,"bigz") || length(value)!=1L) stop("invalid value"); if(kind=="bigint" && nchar(as.character(abs(value)),type="bytes")>4096L) stop("RESOURCE_LIMIT"); if(kind!="bigint") { bits <- if(kind=="i32") 32L else 64L; if(value < -(gmp::as.bigz(2)^(bits-1L)) || value >= gmp::as.bigz(2)^(bits-1L)) stop("invalid value") } } else if(kind=="f64") { if(!is.raw(value) || length(value)!=8L) stop("invalid value") } else if(kind=="unicode") { if(!is.integer(value) || length(value)>1000000L || anyNA(value) || any(value<0L | value>1114111L)) stop("invalid value") } else stop("unsupported value kind"); value }',
      '  dynamicValue <- function(kind,value) { tags <- setNames(c('+tagkeys+'),c('+tagvalues+')); if(is.null(tags[[kind]])) stop("invalid dynamic kind"); list(tag=tags[[kind]],value=.project_value(kind,value)) }',
      '  .project_log <- function(h,event) { if(length(h$events)>=100000L) stop("RESOURCE_LIMIT"); h$events[[length(h$events)+1L]] <- event }',
      '  .project_alloc <- function(h,kind,fields) { if(h$sequence>=10000L) stop("RESOURCE_LIMIT"); h$sequence <- h$sequence+1L; o <- new.env(parent=emptyenv()); o$id <- h$sequence; o$kind <- kind; o$fields <- new.env(parent=emptyenv()); for(k in names(fields)) assign(k,fields[[k]],envir=o$fields); h$objects[[as.character(o$id)]] <- o; .project_log(h,list("allocate",o$id,kind)); list(owner=h,value=o) }',
      '  newObject <- function(state,kind,fields) { if(!is.environment(state) || !is.list(fields)) stop("invalid object")']
    ref_cases=[]
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        for nullable in (False,True): ref_cases.append('if(identical(value$tag,'+r(repr(Type('ref',cid,nullable)))+')) { o <- value$value; if(!is.environment(o) || !identical(state$heap$objects[[as.character(o$id)]],o) || !(o$kind %in% c('+', '.join(r(child) for child in allowed)+'))) stop("invalid dynamic ref"); return(list(tag=value$tag,value=o)) }')
    direct_cases=[]
    for cid in sorted(classes):
        allowed=[child for child in classes if cid in class_mro[child]]
        direct_cases.append('if(identical(kind,'+r(repr(Type('ref',cid)))+')) { o <- if(is.list(value) && identical(value$owner,state$heap)) value$value else value; if(!is.environment(o) || !identical(state$heap$objects[[as.character(o$id)]],o) || !(o$kind %in% c('+', '.join(r(child) for child in allowed)+'))) stop("invalid object ref"); return(o) }')
    collection_entries=[(container,kind,nullable) for container,kinds in (('array',('bool','i32','i64','bigint','f64','dynamic')),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'))) for kind in kinds for nullable in (False,True)]
    collection_keys=', '.join(r(repr(Type(container,nullable=nullable,element=Type(kind)))) for container,kind,nullable in collection_entries)
    collection_values=', '.join('list('+r(container)+','+r(kind)+','+str(nullable).upper()+')' for container,kind,nullable in collection_entries)
    api.insert(1,'  .project_collection_spec <- function(tag) { if(!is.character(tag) || length(tag)!=1L || is.na(tag)) return(NULL); specs <- setNames(list('+collection_values+'),c('+collection_keys+')); specs[[tag]] }')
    api.insert(2,'  .project_owned_collection <- function(state,d) { if(!is.environment(state) || !is.list(d)) stop("invalid collection"); spec <- .project_collection_spec(d$tag); if(is.null(spec)) stop("invalid collection tag"); v <- d$value; if(is.null(v)) { if(!spec[[3L]]) stop("invalid collection"); return(list(tag=d$tag,value=NULL)) }; if(!is.environment(v) || is.null(v$id) || !identical(v$kind,spec[[2L]])) stop("invalid collection"); h <- state$heap; registry <- if(spec[[1L]]=="array") h$arrays else h$dictionaries; if(!identical(registry[[as.character(v$id)]],v)) stop("foreign collection"); list(tag=d$tag,value=v) }')
    api.insert(3,'  .project_collection_resolve <- function(state,token) { h <- state$heap; if(!is.environment(token) || is.null(token$id) || is.null(h$js_host_handles) || token$id<1L || token$id>length(h$js_host_handles)) stop("invalid collection token"); record <- h$js_host_handles[[token$id]]; if(!identical(record$token,token)) stop("foreign collection token"); .project_owned_collection(state,record$value) }')
    api.insert(4,'  .project_collection_store <- function(state,value) { value <- .project_owned_collection(state,value); h <- state$heap; if(is.null(h$js_host_handles)) { h$js_host_handles <- list(); h$js_host_serial <- 0L }; if(h$js_host_serial>=1000000L) stop("RESOURCE_LIMIT"); h$js_host_serial <- h$js_host_serial+1L; token <- new.env(parent=emptyenv()); token$id <- h$js_host_serial; h$js_host_handles[[token$id]] <- list(token=token,value=value); token }')
    api.insert(5,'  .owned_project_value <- function(state,kind,value) { '+ (' '.join(direct_cases)+'; ' if direct_cases else '')+'if(kind=="dynamic" && is.environment(value)) value <- .project_collection_resolve(state,value); if(kind=="dynamic" && is.list(value) && !is.null(.project_collection_spec(value$tag))) return(.project_owned_collection(state,value)); if(kind=="dynamic" && is.list(value)) { '+ ' '.join(ref_cases)+' }; .project_value(kind,value) }')
    nominal_keys=', '.join(r(cid) for cid in classes);nominal_values=', '.join(r(repr(Type('ref',cid))) for cid in classes)
    api.insert(2,'  referenceKind <- function(nominal) { tags <- setNames(c('+nominal_values+'),c('+nominal_keys+')); if(is.null(tags[[nominal]])) stop("unknown nominal"); tags[[nominal]] }')
    api.insert(2,'  dynamicObject <- function(state,handle,nominal) { tags <- setNames(c('+nominal_values+'),c('+nominal_keys+')); if(!is.list(handle) || !identical(handle$owner,state$heap) || !is.environment(handle$value) || !identical(state$heap$objects[[as.character(handle$value$id)]],handle$value) || is.null(tags[[nominal]])) stop("invalid object handle"); .owned_project_value(state,"dynamic",list(tag=tags[[nominal]],value=handle$value)) }')
    for cid,fields in sorted(classes.items()):
        if any(t.kind not in (*kinds,'ref') or t.nullable for t in fields.values()): continue
        keys=', '.join(r(name) for name in fields);checks='; '.join('out[['+r(name)+']] <- '+('.owned_project_value(state,'+r(repr(Type('ref',t.nominal)))+',fields[['+r(name)+']])' if t.kind=='ref' else '.project_value('+r(t.kind)+',fields[['+r(name)+']])') for name,t in fields.items())
        api.append('    if(identical(kind,'+r(cid)+')) { if(length(fields)!='+str(len(fields))+'L || !setequal(names(fields),c('+keys+'))) stop("invalid fields"); out <- list(); '+(checks+'; ' if checks else '')+'return(.project_alloc(state$heap,kind,out)) }')
    api.extend(['    stop("unsupported object class")','  }', '  objectFields <- function(state,handle) { h <- state$heap; if(!is.list(handle) || !identical(handle$owner,h) || !is.environment(handle$value) || !identical(h$objects[[as.character(handle$value$id)]],handle$value)) stop("invalid handle"); key <- as.character(handle$value$id); if(!is.null(h$owned_roots[[key]]) && isTRUE(h$address_dead[[key]])) .address_throw("c.UndefinedBehavior"); out <- as.list(handle$value$fields,all.names=TRUE); lapply(out,function(v) if(is.environment(v) && !is.null(v$id) && identical(h$objects[[as.character(v$id)]],v)) list(owner=h,value=v) else v) }', '  .list_kind <- function(kind) {'])
    for cid,fields in sorted(classes.items()):
        data=fields.get('data');length=fields.get('length')
        if set(fields)!={'data','length'} or data.kind!='array' or data.nullable or data.element.nullable or data.element.kind not in ('bool','i32','i64','bigint','f64','dynamic') or length!=Type('i32'): continue
        api.append('    if(identical(kind,'+r(cid)+')) return('+r(data.element.kind)+')')
    api.extend(['    stop("unsupported list class")','  }',
      '  newList <- function(state,kind,items) { element <- .list_kind(kind); if(!is.list(items)) stop("invalid list"); checked <- lapply(items,function(v) .owned_project_value(state,element,v)); h <- state$heap; n <- length(checked); if(h$sequence+2L>10000L || h$elements+n>1000000L || length(h$events)+n+2L>100000L) stop("RESOURCE_LIMIT"); h$sequence <- h$sequence+1L; a <- new.env(parent=emptyenv()); a$id <- h$sequence; a$kind <- element; h$arrays[[as.character(a$id)]] <- a; a$values <- checked; h$elements <- h$elements+n; .project_log(h,list("array_new",a$id,n)); for(i in seq_along(checked)) .project_log(h,list("array_store",a$id,i-1L)); .project_alloc(h,kind,list(data=a,length=gmp::as.bigz(n))) }',
      '  listItems <- function(state,handle) { h <- state$heap; if(!is.list(handle) || !identical(handle$owner,h) || !is.environment(handle$value) || !identical(h$objects[[as.character(handle$value$id)]],handle$value)) stop("invalid handle"); o <- handle$value; .list_kind(o$kind); data <- get("data",o$fields); n <- get("length",o$fields); if(!is.environment(data) || n!=length(data$values)) stop("invalid list"); data$values }',
      '  newDictionary <- function(state,kind,entries) { if(!(kind %in% c("bool","i32","i64","bigint","f64","unicode","dynamic"'+''.join(', '+r(repr(Type('ref',cid))) for cid in classes)+')) || !is.list(entries)) stop("invalid dictionary"); checked <- lapply(entries,function(pair) { if(!is.list(pair) || length(pair)!=2L) stop("invalid entry"); list(.project_value("unicode",pair[[1L]]),.owned_project_value(state,kind,pair[[2L]])) }); units <- sum(vapply(checked,function(pair) length(pair[[1L]]),integer(1))); h <- state$heap; n <- length(checked); if(h$sequence+1L>10000L || h$elements+n>1000000L || h$key_units+units>1000000L || length(h$events)+n+1L>100000L) stop("RESOURCE_LIMIT"); h$sequence <- h$sequence+1L; d <- new.env(parent=emptyenv()); d$id <- h$sequence; d$kind <- kind; d$values <- new.env(parent=emptyenv()); d$order <- character(0); d$n <- 0L; h$dictionaries[[as.character(d$id)]] <- d; .project_log(h,list("dict_new",d$id)); for(pair in checked) { key <- paste0("k",paste(pair[[1L]],collapse=",")); fresh <- !exists(key,d$values,inherits=FALSE); .project_log(h,list("dict_set",d$id,pair[[1L]])); assign(key,pair[[2L]],d$values); if(fresh) { d$order <- c(d$order,key); d$n <- d$n+1L; h$elements <- h$elements+1L; h$key_units <- h$key_units+length(pair[[1L]]) } }; list(owner=h,value=d) }',
      '  dictionaryItems <- function(state,handle) { h <- state$heap; if(!is.list(handle) || !identical(handle$owner,h) || !is.environment(handle$value) || !identical(h$dictionaries[[as.character(handle$value$id)]],handle$value)) stop("invalid handle"); d <- handle$value; lapply(d$order,function(key) { raw <- substring(key,2L); points <- if(nzchar(raw)) as.integer(strsplit(raw,",",fixed=TRUE)[[1L]]) else integer(0); value <- .owned_project_value(state,d$kind,get(key,d$values,inherits=FALSE)); if(d$kind=="dynamic" && is.list(value) && !is.null(.project_collection_spec(value$tag))) value <- .project_collection_store(state,value); list(points,if(is.environment(value) && d$kind!="dynamic") list(owner=h,value=value) else value) }) }'])
    api.extend(['  newArray <- function(state,kind,items) { if(!(kind %in% c("bool","i32","i64","bigint","f64","dynamic")) || !is.list(items)) stop("invalid array"); checked <- lapply(items,function(v) .owned_project_value(state,kind,v)); h <- state$heap; n <- length(checked); if(h$sequence+1L>10000L || h$elements+n>1000000L || length(h$events)+n+1L>100000L) stop("RESOURCE_LIMIT"); h$sequence <- h$sequence+1L; a <- new.env(parent=emptyenv()); a$id <- h$sequence; a$kind <- kind; a$values <- checked; h$arrays[[as.character(a$id)]] <- a; h$elements <- h$elements+n; .project_log(h,list("array_new",a$id,n)); for(i in seq_along(checked)) .project_log(h,list("array_store",a$id,i-1L)); list(owner=h,value=a) }',
      '  arrayItems <- function(state,handle) { h <- state$heap; if(!is.list(handle) || !identical(handle$owner,h) || !is.environment(handle$value) || !identical(h$arrays[[as.character(handle$value$id)]],handle$value)) stop("invalid array handle"); lapply(handle$value$values,function(v) { v <- .owned_project_value(state,handle$value$kind,v); if(handle$value$kind=="dynamic" && is.list(v) && !is.null(.project_collection_spec(v$tag))) .project_collection_store(state,v) else v }) }'])
    api.extend(['  .address_throw <- function(kind) stop(structure(list(message=kind,kind=kind),class=c("pthrow","error","condition")))',
      '  .address_init <- function(h) { if(is.null(h$address_records)) { h$address_records <- list(); h$address_epoch <- list(); h$address_dead <- list() } }',
      '  .address_mint <- function(h,base,field,offset,kind) { .address_init(h); key <- as.character(base$id); if(isTRUE(h$address_dead[[key]])) .address_throw("c.UndefinedBehavior"); if(length(h$address_records)>=10000L) stop("RESOURCE_LIMIT"); p <- new.env(parent=emptyenv()); p$id <- length(h$address_records)+1L; h$address_records[[p$id]] <- list(handle=p,base=base,field=field,offset=offset,kind=kind,epoch=if(is.null(h$address_epoch[[key]])) 0L else h$address_epoch[[key]]); list(owner=h,value=p) }',
      '  .address_record <- function(state,handle,kind) { h <- state$heap; .address_init(h); if(!is.list(handle) || !identical(handle$owner,h) || !is.environment(handle$value) || is.null(handle$value$id) || handle$value$id<1L || handle$value$id>length(h$address_records)) stop("invalid address handle"); a <- h$address_records[[handle$value$id]]; if(!identical(a$handle,handle$value) || !identical(a$kind,kind)) stop("invalid address handle"); key <- as.character(a$base$id); epoch <- if(is.null(h$address_epoch[[key]])) 0L else h$address_epoch[[key]]; if(isTRUE(h$address_dead[[key]]) || epoch!=a$epoch) .address_throw("c.UndefinedBehavior"); n <- if(is.null(a$field)) length(a$base$values) else 1L; if(a$offset<0 || a$offset>n) .address_throw("c.UndefinedBehavior"); list(a=a,n=n) }',
      '  arrayAddress <- function(state,handle,kind,offset) { h <- state$heap; if(!(kind %in% c("bool","i32","i64")) || !is.list(handle) || !identical(handle$owner,h) || !is.environment(handle$value) || !identical(h$arrays[[as.character(handle$value$id)]],handle$value) || !identical(handle$value$kind,kind)) stop("invalid address input"); offset <- .project_value("i64",offset); if(offset<0 || offset>length(handle$value$values)) .address_throw("c.UndefinedBehavior"); .address_mint(h,handle$value,NULL,as.integer(offset),kind) }',
      '  fieldAddress <- function(state,handle,field) { h <- state$heap; if(!is.list(handle) || !identical(handle$owner,h) || !is.environment(handle$value) || !identical(h$objects[[as.character(handle$value$id)]],handle$value) || !is.character(field) || length(field)!=1L) stop("invalid object handle"); o <- handle$value; kind <- NULL; '+''.join('if(identical(o$kind,'+r(cid)+') && identical(field,'+r(name)+')) kind <- '+r(t.kind)+'; ' for cid,fields in classes.items() for name,t in fields.items() if t.kind in ('bool','i32','i64'))+'if(is.null(kind)) stop("unsupported address field"); .address_mint(h,o,field,0L,kind) }',
      '  addressRead <- function(state,handle,kind) { x <- .address_record(state,handle,kind); if(x$a$offset==x$n) .address_throw("c.UndefinedBehavior"); h <- state$heap; a <- x$a; if(is.null(a$field)) { .project_log(h,list("array_load",a$base$id,a$offset)); value <- a$base$values[[a$offset+1L]] } else { .project_log(h,list("load",a$base$id,a$field)); value <- get(a$field,envir=a$base$fields,inherits=FALSE) }; .project_value(kind,value) }',
      '  addressWrite <- function(state,handle,kind,value) { x <- .address_record(state,handle,kind); if(x$a$offset==x$n) .address_throw("c.UndefinedBehavior"); h <- state$heap; a <- x$a; value <- .project_value(kind,value); if(is.null(a$field)) { .project_log(h,list("array_store",a$base$id,a$offset)); a$base$values[a$offset+1L] <- list(value) } else { .project_log(h,list("store",a$base$id,a$field)); assign(a$field,value,envir=a$base$fields) }; invisible(NULL) }',
      '  addressAdvance <- function(state,handle,kind,delta) { x <- .address_record(state,handle,kind); delta <- .project_value("i64",delta); if(delta < -x$a$offset || delta > x$n-x$a$offset) .address_throw("c.UndefinedBehavior"); .address_mint(state$heap,x$a$base,x$a$field,x$a$offset+as.integer(delta),kind) }',
      '  invalidateAddress <- function(state,handle,kind) { x <- .address_record(state,handle,kind); h <- state$heap; key <- as.character(x$a$base$id); owner <- h$owned_roots[[key]]; if(!is.null(owner)) { if(!identical(owner,key)) stop("cannot invalidate owned subobject"); for(id in h$owned_graphs[[key]]) h$address_dead[[id]] <- TRUE } else h$address_dead[[key]] <- TRUE; invisible(NULL) }'])
    for container,element_kinds in (('array',('bool','i32','i64','bigint','f64','dynamic')),('dict',('bool','i32','i64','bigint','f64','unicode','dynamic'))):
        label='Array' if container=='array' else 'Dictionary';registry='arrays' if container=='array' else 'dictionaries'
        kindkeys=', '.join(r(kind) for kind in element_kinds)
        nonnull=', '.join(r(repr(Type(container,element=Type(kind)))) for kind in element_kinds)
        nullable_tags=', '.join(r(repr(Type(container,nullable=True,element=Type(kind)))) for kind in element_kinds)
        api.append('  dynamic'+label+' <- function(state,handle,kind,nullable=FALSE) { if(!is.environment(state) || !is.character(kind) || length(kind)!=1L || !identical(nullable,TRUE) && !identical(nullable,FALSE)) stop("invalid collection"); tags <- if(nullable) setNames(c('+nullable_tags+'),c('+kindkeys+')) else setNames(c('+nonnull+'),c('+kindkeys+')); tag <- tags[[kind]]; if(is.null(tag) || is.null(handle) && !nullable) stop("invalid collection"); value <- NULL; if(!is.null(handle)) { value <- handle$value; if(!is.list(handle) || !identical(handle$owner,state$heap) || !is.environment(value) || !identical(state$heap$'+registry+'[[as.character(value$id)]],value) || !identical(value$kind,kind)) stop("invalid collection") }; .project_collection_store(state,list(tag=unname(tag),value=value)) }')
        api.append('  dynamic'+label+'Handle <- function(state,token,kind) { d <- .project_collection_resolve(state,token); spec <- .project_collection_spec(d$tag); if(!identical(spec[[1L]],'+r(container)+') || !identical(spec[[2L]],kind)) stop("invalid collection tag"); if(is.null(d$value)) return(NULL); list(owner=state$heap,value=d$value) }')
    startup=[]
    for step in collection.get('initializers',[]):
        entry=names[step['module']+'::'+step['name']].removeprefix('run_')
        startup.append('r <- .entry_'+entry+'$run(p); if(r$kind!="return") { if(is.list(r$value)) stop(structure(list(message=r$value$type,kind=r$value$type,payload=r$value),class=c("pthrow","error","condition"))) else stop(structure(list(message=r$value,kind=r$value),class=c("pthrow","error","condition"))) }')
    first=next(iter(names.values())).removeprefix('run_');fields=['newInitializedProject=function(realmSetup=NULL) { p <- .entry_'+first+'$newProject(setNames(list('+', '.join(values)+'),c('+', '.join(keys)+'))); if(!is.null(realmSetup)) { if(!is.function(realmSetup)) stop("invalid realm setup"); realmSetup(p) }; '+ ('; '.join(startup)+'; ' if startup else '')+'p }','newArray=newArray','arrayItems=arrayItems','arrayAddress=arrayAddress','fieldAddress=fieldAddress','addressRead=addressRead','addressWrite=addressWrite','addressAdvance=addressAdvance','invalidateAddress=invalidateAddress','newObject=newObject','objectFields=objectFields','newList=newList','listItems=listItems','dynamicValue=dynamicValue','dynamicObject=dynamicObject','referenceKind=referenceKind','newDictionary=newDictionary','dictionaryItems=dictionaryItems']
    host='.entry_'+first+'$host'
    fields.extend([
      'newJSSymbol=function(p,description=NULL) '+host+'(p,"symbol",list(description))',
      'jsIteratorSymbol=function(p) '+host+'(p,"iteratorSymbol")',
      'newJSObject=function(p) '+host+'(p,"object")',
      'configureJSGlobalThis=function(p,value) '+host+'(p,"configureGlobalThis",list(value))',
      'bootstrapJSGlobalThis=function(p) '+host+'(p,"bootstrapGlobalThis")',
      'jsBool=function(p,value) '+host+'(p,"bool",list(value))',
      'jsText=function(p,value) '+host+'(p,"text",list(value))',
      'jsGetProperty=function(p,object,key) '+host+'(p,"get",list(object,key))',
      'jsHasProperty=function(p,object,key,own=FALSE) '+host+'(p,"has",list(object,key,own))',
      'jsSetProperty=function(p,object,key,value,define=FALSE) '+host+'(p,"set",list(object,key,value,define))',
      'jsDeleteProperty=function(p,object,key) '+host+'(p,"delete",list(object,key))',
      'jsReadBool=function(p,value) '+host+'(p,"readBool",list(value))',
      'jsReadGlobal=function(p,name) '+host+'(p,"readGlobal",list(name))',
      'jsWriteGlobal=function(p,name,value) '+host+'(p,"writeGlobal",list(name,value))'])
    fields.extend(['dynamicArray=dynamicArray','dynamicArrayHandle=dynamicArrayHandle','dynamicDictionary=dynamicDictionary','dynamicDictionaryHandle=dynamicDictionaryHandle'])
    private_globals=[d['name'] for d in manifest['globals'] if internal_entries and d['name'].startswith(('script::lexical::','script::lexical-init::'))]
    fields[0]=fields[0].replace('; if(!is.null(realmSetup))', '; p$restrict_globals(c('+', '.join(r(name) for name in private_globals)+')); if(!is.null(realmSetup))',1)
    if guard_lifecycle:
        fields[0]=fields[0].replace('; if(!is.null(realmSetup))', '; p$initialization_state <- 1L; tryCatch({ if(!is.null(realmSetup))',1).replace('p }', 'p$initialization_state <- 0L; p },error=function(e) { p$initialization_state <- 2L; stop(e) }) }',1)
    for key,public in names.items():
        if key not in internal_entries:
            target='.entry_'+public.removeprefix('run_')+'$run'
            fields.append(public+'=function(...) { a <- list(...); p <- if(!is.null(names(a)) && ".project" %in% names(a)) a[[".project"]] else a[[length(a)]]; if(!is.environment(p) || !identical(p$initialization_state,0L)) stop("CONFLICT: project initialization unavailable"); '+target+'(...) }' if guard_lifecycle else public+'='+target)
    return {'source':'local({\n'+'\n'.join(parts)+'\n'+'\n'.join(api)+'\n  list('+', '.join(fields)+')\n})\n','public':{k:v for k,v in names.items() if k not in internal_entries},'status':'unverified'}
