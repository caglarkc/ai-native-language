"""Decode a closed, non-interpolated PHP quoted string to bytes."""
from .codec import fail


def php_quoted_string(value):
    if not isinstance(value,str) or len(value)<2 or value[0] not in ('"',"'") or value[-1]!=value[0]: fail('UNSUPPORTED_FEATURE','PHP quoted string')
    quote=value[0];body=value[1:-1];out=bytearray();i=0
    escapes={'n':10,'r':13,'t':9,'v':11,'e':27,'f':12,'\\':92,'$':36,'"':34}
    while i<len(body):
        ch=body[i];i+=1
        if ch!='\\':
            if ch==quote or quote=='"' and ch=='$': fail('UNSUPPORTED_FEATURE','PHP string interpolation')
            out.extend(ch.encode('utf-8'));continue
        if i>=len(body): fail('UNSUPPORTED_FEATURE','PHP trailing escape')
        ch=body[i];i+=1
        if quote=="'":
            if ch in ("'",'\\'): out.extend(ch.encode('ascii'))
            else: out.extend(b'\\');out.extend(ch.encode('utf-8'))
        elif ch in escapes: out.append(escapes[ch])
        elif ch in '01234567':
            digits=ch
            while i<len(body) and len(digits)<3 and body[i] in '01234567': digits+=body[i];i+=1
            number=int(digits,8)
            if number>255: fail('UNSUPPORTED_FEATURE','PHP octal byte escape')
            out.append(number)
        elif ch=='x':
            start=i
            while i<len(body) and i-start<2 and body[i] in '0123456789abcdefABCDEF': i+=1
            if i==start: fail('UNSUPPORTED_FEATURE','PHP hex escape')
            out.append(int(body[start:i],16))
        elif ch=='u':
            if i>=len(body) or body[i]!='{': fail('UNSUPPORTED_FEATURE','PHP Unicode escape')
            end=body.find('}',i+1);digits=body[i+1:end] if end!=-1 else ''
            if not digits or len(digits)>6 or any(c not in '0123456789abcdefABCDEF' for c in digits): fail('UNSUPPORTED_FEATURE','PHP Unicode escape')
            code=int(digits,16)
            if code>0x10ffff or 0xd800<=code<=0xdfff: fail('UNSUPPORTED_FEATURE','PHP Unicode escape')
            out.extend(chr(code).encode('utf-8'));i=end+1
        else: out.extend(b'\\');out.extend(ch.encode('utf-8'))
        if len(out)>1000000: fail('RESOURCE_LIMIT','PHP string size')
    if len(out)>1000000: fail('RESOURCE_LIMIT','PHP string size')
    return bytes(out)
