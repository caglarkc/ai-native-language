"""Conservative CFG normal-exit reachability for target lowerings."""


def cfg_terminates(op, terminal):
    blocks={block['id']:block for block in op['blocks']}
    pending=[op['entry']];seen=set()
    while pending:
        key=pending.pop()
        if key in seen: continue
        seen.add(key);block=blocks[key];scan=[block['body']]
        while scan:
            item=scan.pop()
            if isinstance(item,dict):
                if item.get('op')=='cfgJump' and item.get('target') in blocks: pending.append(item['target'])
                # An abrupt cleanup replaces every completion from its body and
                # handlers, including jumps to outer CFG blocks. Those earlier
                # jumps cannot make the enclosing function fall through.
                if item.get('op') in ('try','jsTry') and terminal(item['finally']): scan.append(item['finally'])
                else: scan.extend(item.values())
            elif isinstance(item,list): scan.extend(item)
        if terminal(block['body']): continue
        term=block['term']
        if term['kind']=='yieldUnit': return False
        if term['kind']=='jump': pending.append(term['target'])
        elif term['kind']=='branch': pending.extend((term['trueTarget'],term['falseTarget']))
    return True
