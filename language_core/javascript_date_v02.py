"""Strict, deterministic UTC Date text subset."""
import re
from .codec import fail

def locked_date_iso_millis(text):
    """Accept the unambiguous, fully specified UTC ISO literal subset."""
    if not isinstance(text,str): fail('INVALID_PROGRAM','Date ISO text')
    match=re.fullmatch(r'(?P<year>[0-9]{4}|[+-][0-9]{6})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})T(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2}):(?P<second>[0-9]{2})\.(?P<ms>[0-9]{3})Z',text)
    if match is None or match['year']=='-000000': fail('UNSUPPORTED_FEATURE','Date ISO literal form')
    year,month,day,hour,minute,second,ms=(int(match[name]) for name in ('year','month','day','hour','minute','second','ms'))
    leap=year%4==0 and (year%100!=0 or year%400==0)
    if not 1<=month<=12 or not 1<=day<=(31,29 if leap else 28,31,30,31,30,31,31,30,31,30,31)[month-1] or hour>23 or minute>59 or second>59: fail('UNSUPPORTED_FEATURE','Date ISO literal range')
    y=year-(month<=2);era=y//400;yoe=y-era*400;mp=month+(-3 if month>2 else 9)
    days=era*146097+yoe*365+yoe//4-yoe//100+(153*mp+2)//5+day-1-719468
    value=((days*24+hour)*60+minute)*60000+second*1000+ms
    if abs(value)>8640000000000000: fail('UNSUPPORTED_FEATURE','Date ISO literal outside TimeClip')
    return value


UTC_SETTERS = {'setTime':1,'setUTCFullYear':3,'setUTCMonth':2,'setUTCDate':1,'setUTCHours':4,'setUTCMinutes':3,'setUTCSeconds':2,'setUTCMilliseconds':1}

def utc_set_timestamp(timestamp, method, arguments, fields, *, clip=True):
    """Apply numeric UTC setters after their arguments have been converted."""
    import math
    if not isinstance(method,str) or method not in UTC_SETTERS or len(arguments)>UTC_SETTERS[method]: fail('INVALID_PROGRAM','Date UTC setter')
    if not arguments or any(not math.isfinite(x) for x in arguments): return None
    values=[math.trunc(x) for x in arguments]
    if method=='setTime':
        value=values[0]
    else:
        if timestamp is None:
            if method!='setUTCFullYear': return None
            timestamp=0
        year,month,day,_,hour,minute,second,ms=fields(timestamp)
        parts=[year,month-1,day,hour,minute,second,ms]
        start={'setUTCFullYear':0,'setUTCMonth':1,'setUTCDate':2,'setUTCHours':3,'setUTCMinutes':4,'setUTCSeconds':5,'setUTCMilliseconds':6}[method]
        parts[start:start+len(values)]=values
        year,month,day,hour,minute,second,ms=parts
        year+=month//12;month=month%12+1
        y=year-(month<=2);era=y//400;yoe=y-era*400;mp=month+(-3 if month>2 else 9)
        days=era*146097+yoe*365+yoe//4-yoe//100+(153*mp+2)//5+day-1-719468
        value=((days*24+hour)*60+minute)*60000+second*1000+ms
    return value if not clip or abs(value)<=8640000000000000 else None


def utc_components_timestamp(arguments, *, clip=True):
    """Apply Date.UTC defaults and normalize its already-converted numeric arguments."""
    import math
    if not arguments or any(not math.isfinite(x) for x in arguments): return None
    parts=[math.trunc(x) for x in arguments[:7]]
    parts += [0,0,1,0,0,0,0][len(parts):]
    year,month,day,hour,minute,second,ms=parts
    if 0<=year<=99: year+=1900
    year+=month//12;month=month%12+1
    y=year-(month<=2);era=y//400;yoe=y-era*400;mp=month+(-3 if month>2 else 9)
    days=era*146097+yoe*365+yoe//4-yoe//100+(153*mp+2)//5+day-1-719468
    value=((days*24+hour)*60+minute)*60000+second*1000+ms
    return value if not clip or abs(value)<=8640000000000000 else None

def extended_date_iso_millis(text, *, local_to_utc=None):
    """Parse a deterministic UTC/offset ISO subset; reject ambiguous forms."""
    if not isinstance(text,str): fail('INVALID_PROGRAM','Date ISO text')
    m=re.fullmatch(r'(?P<year>[0-9]{4}|[+-][0-9]{6})(?:-(?P<month>[0-9]{2})(?:-(?P<day>[0-9]{2}))?)?(?:[Tt](?P<hour>[0-9]{2}):(?P<minute>[0-9]{2})(?::(?P<second>[0-9]{2})(?:\.(?P<ms>[0-9]+))?)?(?P<zone>[Zz]|[+-][0-9]{2}:[0-9]{2})?)?',text)
    if m is None or m['hour'] is not None and m['day'] is None: fail('UNSUPPORTED_FEATURE','Date ISO form')
    # Engines may apply legacy parsing to date-only negative-zero years; do not
    # claim that fallback here. Full timestamps and the bare year are invalid.
    if m['year']=='-000000':
        fail('UNSUPPORTED_FEATURE','Date ISO year' if m['hour'] is not None or m['month'] is None else 'Date ISO form')
    year=int(m['year']);month=int(m['month'] or '1');day=int(m['day'] or '1');hour=int(m['hour'] or '0');minute=int(m['minute'] or '0');second=int(m['second'] or '0');ms=int(((m['ms'] or '')+'000')[:3])
    # The date-time string grammar permits days 01–31 independently of the
    # month. MakeDay below normalizes overflow into the following month.
    if not 1<=month<=12 or not 1<=day<=31 or hour>24 or minute>59 or second>59 or hour==24 and (minute or second or any(c!='0' for c in (m['ms'] or ''))): fail('UNSUPPORTED_FEATURE','Date ISO range')
    zone=m['zone'];offset=0
    if zone and zone not in ('Z','z'):
        zh=int(zone[1:3]);zm=int(zone[4:6])
        if zh>23 or zm>59: fail('UNSUPPORTED_FEATURE','Date ISO offset')
        offset=(zh*60+zm)*(1 if zone[0]=='+' else -1)
    y=year-(month<=2);era=y//400;yoe=y-era*400;mp=month+(-3 if month>2 else 9)
    days=era*146097+yoe*365+yoe//4-yoe//100+(153*mp+2)//5+day-1-719468
    result=((days*24+hour)*60+minute-offset)*60000+second*1000+ms
    if m['hour'] is not None and zone is None:
        if local_to_utc is None: fail('UNSUPPORTED_FEATURE','Date local ISO requires an authorized timezone adapter')
        if not -(1<<63)<=result<(1<<63): fail('UNSUPPORTED_FEATURE','Date local ISO outside adapter range')
        result=local_to_utc(result)
    if abs(result)>8640000000000000: fail('UNSUPPORTED_FEATURE','Date ISO TimeClip')
    return result
