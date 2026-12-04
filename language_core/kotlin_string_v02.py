"""Decode non-interpolated Kotlin quoted strings into UTF-16 code units."""
import re
from .codec import fail


def kotlin_quoted_string(value):
    if not isinstance(value,str) or len(value)<2 or value[0]!='"' or value[-1]!='"' or value.startswith('"""'): fail('UNSUPPORTED_FEATURE','Kotlin quoted string')
    body=value[1:-1];units=[];i=0;escapes={'t':9,'b':8,'n':10,'r':13,"'":39,'"':34,'\\':92,'$':36}
    while i<len(body):
        ch=body[i];i+=1
        if ch=='\\':
            if i>=len(body): fail('UNSUPPORTED_FEATURE','Kotlin trailing escape')
            escape=body[i];i+=1
            if escape=='u':
                digits=body[i:i+4]
                if not re.fullmatch(r'[0-9a-fA-F]{4}',digits): fail('UNSUPPORTED_FEATURE','Kotlin Unicode escape')
                units.append(int(digits,16));i+=4
            elif escape in escapes: units.append(escapes[escape])
            else: fail('UNSUPPORTED_FEATURE','Kotlin string escape')
        else:
            if ch in ('"','$','\n','\r'): fail('UNSUPPORTED_FEATURE','Kotlin string interpolation or newline')
            raw=ch.encode('utf-16-le','surrogatepass');units.extend(raw[j]|raw[j+1]<<8 for j in range(0,len(raw),2))
        if len(units)>1000000: fail('RESOURCE_LIMIT','Kotlin string size')
    return units
