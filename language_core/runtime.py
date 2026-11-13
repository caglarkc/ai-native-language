"""Explicit Python portable integer bridge for imported source programs."""
class ArithmeticException(Exception): pass

def _operate(a,b,bits,operation):
    lower=-(1<<(bits-1)); upper=1<<(bits-1)
    if type(a) is not int or type(b) is not int or not lower<=a<upper or not lower<=b<upper:
        raise ValueError('operand outside portable integer type')
    if operation=='div':
        if b==0: raise ArithmeticException('division by zero')
        result=(abs(a)//abs(b)) * (-1 if (a<0)!=(b<0) else 1)
    elif operation=='add': result=a+b
    elif operation=='sub': result=a-b
    else: result=a*b
    return (result-lower)%(1<<bits)+lower

def add_i32(a,b): return _operate(a,b,32,'add')
def sub_i32(a,b): return _operate(a,b,32,'sub')
def mul_i32(a,b): return _operate(a,b,32,'mul')
def div_i32(a,b): return _operate(a,b,32,'div')
def add_i64(a,b): return _operate(a,b,64,'add')
def sub_i64(a,b): return _operate(a,b,64,'sub')
def mul_i64(a,b): return _operate(a,b,64,'mul')
def div_i64(a,b): return _operate(a,b,64,'div')
