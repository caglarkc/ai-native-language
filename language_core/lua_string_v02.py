"""Decode a closed Lua short-string literal into its exact source bytes."""
from .codec import fail


def lua_short_string(value):
    if not isinstance(value,str) or len(value)<2 or value[0] not in ('"',"'") or value[-1]!=value[0]: fail('UNSUPPORTED_FEATURE','Lua short string')
    data=value[1:-1];out=bytearray();i=0
    escapes={'a':7,'b':8,'f':12,'n':10,'r':13,'t':9,'v':11,'\\':92,'"':34,"'":39}
    while i<len(data):
        ch=data[i];i+=1
        if ch!='\\':
            if ch in ('\n','\r',value[0]) or ord(ch)<32 and ch!='\t': fail('UNSUPPORTED_FEATURE','Lua short string character')
            out.extend(ch.encode('utf-8'));continue
        if i>=len(data): fail('UNSUPPORTED_FEATURE','Lua trailing escape')
        ch=data[i];i+=1
        if ch in escapes: out.append(escapes[ch])
        elif ch in ('\n','\r'):
            if i<len(data) and data[i] in ('\n','\r') and data[i]!=ch: i+=1
            out.append(10)
        elif ch=='z':
            while i<len(data) and data[i] in ' \t\n\r\v\f': i+=1
        elif ch in '0123456789':
            digits=ch
            while i<len(data) and len(digits)<3 and data[i] in '0123456789': digits+=data[i];i+=1
            number=int(digits)
            if number>255: fail('UNSUPPORTED_FEATURE','Lua decimal byte escape')
            out.append(number)
        elif ch=='x':
            digits=data[i:i+2]
            if len(digits)!=2 or any(c not in '0123456789abcdefABCDEF' for c in digits): fail('UNSUPPORTED_FEATURE','Lua hex byte escape')
            out.append(int(digits,16));i+=2
        elif ch=='u':
            if i>=len(data) or data[i]!='{': fail('UNSUPPORTED_FEATURE','Lua Unicode escape')
            end=data.find('}',i+1);digits=data[i+1:end] if end!=-1 else ''
            if not digits or len(digits)>6 or any(c not in '0123456789abcdefABCDEF' for c in digits): fail('UNSUPPORTED_FEATURE','Lua Unicode escape')
            number=int(digits,16)
            if number>0x10ffff or 0xd800<=number<=0xdfff: fail('UNSUPPORTED_FEATURE','Lua extended Unicode escape')
            out.extend(chr(number).encode('utf-8'));i=end+1
        else: fail('UNSUPPORTED_FEATURE','Lua escape sequence')
        if len(out)>1000000: fail('RESOURCE_LIMIT','Lua string size')
    if len(out)>1000000: fail('RESOURCE_LIMIT','Lua string size')
    return bytes(out)
