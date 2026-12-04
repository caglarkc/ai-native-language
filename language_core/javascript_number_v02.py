"""Numeric helpers for the bounded JavaScript profile."""
import math


def js_number_power(base, exponent):
    """Apply Number exponentiation special cases before host floating power."""
    if math.isnan(exponent): return float('nan')
    if exponent==0: return 1.0
    if math.isnan(base): return float('nan')
    magnitude=abs(base)
    if math.isinf(exponent):
        if magnitude==1: return float('nan')
        return math.inf if (magnitude>1)==(exponent>0) else 0.0
    odd=exponent.is_integer() and abs(exponent)%2==1
    negative=math.copysign(1,base)<0 and odd
    if math.isinf(base):
        result=math.inf if exponent>0 else 0.0
        return -result if negative else result
    if base==0:
        result=0.0 if exponent>0 else math.inf
        return -result if negative else result
    if base<0 and not exponent.is_integer(): return float('nan')
    try: return math.pow(base,exponent)
    except OverflowError: return -math.inf if negative else math.inf
