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

