"""Decode non-interpolated C# regular string literals as UTF-16 units."""
import re
from .codec import fail


def csharp_quoted_string(value):
    if not isinstance(value,str) or len(value)<2 or value[0]!='"' or value[-1]!='"': fail('UNSUPPORTED_FEATURE','C# regular string')
    body=value[1:-1];units=[];i=0;escapes={'0':0,'a':7,'b':8,'f':12,'n':10,'r':13,'t':9,'v':11,"'":39,'"':34,'\\':92}
    while i<len(body):
        ch=body[i];i+=1
        if ch=='\\':
            if i>=len(body): fail('UNSUPPORTED_FEATURE','C# trailing escape')
            code=body[i];i+=1
            if code in escapes: units.append(escapes[code])
            elif code in ('u','U','x'):
                count=4 if code=='u' else 8 if code=='U' else None;start=i
                while i<len(body) and (count is None and i-start<4 or count is not None and i-start<count) and body[i] in '0123456789abcdefABCDEF': i+=1
                digits=body[start:i]
                if not digits or count is not None and len(digits)!=count: fail('UNSUPPORTED_FEATURE','C# Unicode escape')
                number=int(digits,16)
                if code=='U':
                    if number>0x10ffff or 0xd800<=number<=0xdfff: fail('UNSUPPORTED_FEATURE','C# Unicode scalar')
                    raw=chr(number).encode('utf-16-le');units.extend(raw[j]|raw[j+1]<<8 for j in range(0,len(raw),2))
                else: units.append(number)
            else: fail('UNSUPPORTED_FEATURE','C# string escape')
        else:
            if ch in ('"','\n','\r'): fail('UNSUPPORTED_FEATURE','C# string character')
            raw=ch.encode('utf-16-le','surrogatepass');units.extend(raw[j]|raw[j+1]<<8 for j in range(0,len(raw),2))
        if len(units)>1000000: fail('RESOURCE_LIMIT','C# string size')
    return units
