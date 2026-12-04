"""Experimental AMD64 SysV assembly via the C region lowering and clang.

Uses an explicit freestanding x86_64 Linux ABI prelude, not host headers. The
result calls libc allocation/memory routines and retains the C backend's ABI,
limitations and ownership rules. It is not an independently verified lowering.
"""
import shutil
import subprocess
from .codec import fail
from .emit_c_v02 import emit_c

_PRELUDE = '''
typedef _Bool bool;
typedef signed int int32_t;
typedef unsigned short uint16_t;
typedef unsigned int uint32_t;
typedef signed long int64_t;
typedef unsigned long uint64_t;
typedef unsigned long size_t;
typedef long double max_align_t;
#define true 1
#define false 0
#define NULL ((void *)0)
#define INT32_MIN (-2147483647-1)
#define INT32_MAX 2147483647
#define INT64_MIN (-9223372036854775807L-1)
#define INT64_C(x) x##L
#define UINT64_C(x) x##UL
#define UINT64_MAX 18446744073709551615UL
#define SIZE_MAX ((size_t)-1)
#define FLT_RADIX __FLT_RADIX__
#define FLT_MANT_DIG __FLT_MANT_DIG__
#define FLT_MAX_EXP __FLT_MAX_EXP__
#define DBL_MANT_DIG __DBL_MANT_DIG__
#define DBL_MAX_EXP __DBL_MAX_EXP__
extern void *malloc(size_t);
extern void *calloc(size_t,size_t);
extern void *realloc(void *,size_t);
extern void free(void *);
extern void qsort(void *,size_t,size_t,int (*)(const void *,const void *));
extern void *memcpy(void *,const void *,size_t);
extern int memcmp(const void *,const void *,size_t);
extern void *memset(void *,int,size_t);
extern int strcmp(const char *,const char *);
extern int strncmp(const char *,const char *,size_t);
extern char *strchr(const char *,int);
extern char *strstr(const char *,const char *);
extern char *strcpy(char *,const char *);
extern size_t strlen(const char *);
extern void abort(void);
'''
_GMP_PRELUDE = """
typedef struct { int _mp_alloc; int _mp_size; unsigned long *_mp_d; } __mpz_struct;
typedef __mpz_struct mpz_t[1];
extern void __gmpz_init(__mpz_struct *);
extern void __gmpz_clear(__mpz_struct *);
extern void __gmpz_set(__mpz_struct *,const __mpz_struct *);
extern int __gmpz_set_str(__mpz_struct *,const char *,int);
extern void __gmpz_set_si(__mpz_struct *,long);
extern void __gmpz_set_d(__mpz_struct *,double);
extern unsigned long __gmpz_fdiv_q_ui(__mpz_struct *,const __mpz_struct *,unsigned long);
extern void __gmpz_mul_ui(__mpz_struct *,const __mpz_struct *,unsigned long);
extern void __gmpz_sub_ui(__mpz_struct *,const __mpz_struct *,unsigned long);
extern void __gmpz_mul_2exp(__mpz_struct *,const __mpz_struct *,unsigned long);
extern void __gmpz_ui_pow_ui(__mpz_struct *,unsigned long,unsigned long);
extern void __gmpz_add_ui(__mpz_struct *,const __mpz_struct *,unsigned long);
extern int __gmpz_tstbit(const __mpz_struct *,unsigned long);
extern long __gmpz_get_si(const __mpz_struct *);
extern int __gmpz_cmp(const __mpz_struct *,const __mpz_struct *);
extern int __gmpz_cmp_si(const __mpz_struct *,long);
extern int __gmpz_cmp_d(const __mpz_struct *,double);
extern void __gmpz_neg(__mpz_struct *,const __mpz_struct *);
extern void __gmpz_add(__mpz_struct *,const __mpz_struct *,const __mpz_struct *);
extern void __gmpz_sub(__mpz_struct *,const __mpz_struct *,const __mpz_struct *);
extern void __gmpz_mul(__mpz_struct *,const __mpz_struct *,const __mpz_struct *);
extern void __gmpz_fdiv_qr(__mpz_struct *,__mpz_struct *,const __mpz_struct *,const __mpz_struct *);
extern size_t __gmpz_sizeinbase(const __mpz_struct *,int);
extern char *__gmpz_get_str(char *,int,const __mpz_struct *);
#define mpz_init __gmpz_init
#define mpz_clear __gmpz_clear
#define mpz_set __gmpz_set
#define mpz_set_str __gmpz_set_str
#define mpz_set_si __gmpz_set_si
#define mpz_set_d __gmpz_set_d
#define mpz_fdiv_q_ui __gmpz_fdiv_q_ui
#define mpz_mul_ui __gmpz_mul_ui
#define mpz_sub_ui __gmpz_sub_ui
#define mpz_mul_2exp __gmpz_mul_2exp
#define mpz_ui_pow_ui __gmpz_ui_pow_ui
#define mpz_add_ui __gmpz_add_ui
#define mpz_tstbit __gmpz_tstbit
#define mpz_get_si __gmpz_get_si
#define mpz_cmp __gmpz_cmp
#define mpz_cmp_si __gmpz_cmp_si
#define mpz_cmp_d __gmpz_cmp_d
#define mpz_neg __gmpz_neg
#define mpz_add __gmpz_add
#define mpz_sub __gmpz_sub
#define mpz_mul __gmpz_mul
#define mpz_fdiv_qr __gmpz_fdiv_qr
#define mpz_sizeinbase __gmpz_sizeinbase
#define mpz_get_str __gmpz_get_str
#define mpz_sgn(x) ((x)->_mp_size)
"""
_INCLUDES = ('#include <stdbool.h>','#include <stdint.h>','#include <limits.h>',
             '#include <stdlib.h>','#include <string.h>','#include <stddef.h>')


def emit_amd64(program, *, compiler=None, effect_manifest=None, global_manifest=None):
    source=emit_c(program,effect_manifest=effect_manifest,global_manifest=global_manifest)
    return compile_amd64(source,compiler=compiler)


def compile_amd64(source,*,compiler=None):
    if '#include <float.h>' in source: source=source.replace('#include <float.h>','',1)
    for line in _INCLUDES:
        if line not in source: fail('INVALID_PROGRAM','unexpected C lowering prelude')
        source=source.replace(line,'',1)
    gmp=''
    if '#include <gmp.h>' in source:
        source=source.replace('#include <gmp.h>','',1);gmp=_GMP_PRELUDE
    if '#define _P_JS_STRTOD_LOCALE 1' in source:
        for header in ('#include <locale.h>','#include <xlocale.h>','#include <fenv.h>'):
            source=source.replace(header,'',1)
        source=source.replace('#ifdef __APPLE__\n\n#endif','',1)
        source=source.replace('#define _P_JS_STRTOD_LOCALE 1','',1)
        gmp += '\ntypedef void *locale_t;\n#define LC_NUMERIC_MASK (1<<1)\n#define FE_TONEAREST 0\nextern int fegetround(void);\nextern locale_t newlocale(int,const char *,locale_t);\nextern void freelocale(locale_t);\nextern double strtod_l(const char *,char **,locale_t);\n'
    compiler=compiler or shutil.which('clang')
    if not compiler: fail('UNSUPPORTED_FEATURE','clang unavailable')
    try:
        result=subprocess.run([compiler,'--target=x86_64-unknown-linux-gnu','-ffreestanding','-std=c11','-S','-O0','-x','c','-o','-','-'],
                              input=(_PRELUDE+gmp+source).encode('utf-8'),stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,timeout=30,check=False)
    except (OSError,subprocess.TimeoutExpired): fail('UNSUPPORTED_FEATURE','clang invocation failed')
    if result.returncode: fail('UNSUPPORTED_FEATURE','clang assembly lowering failed')
    if len(result.stdout)>128*1024*1024: fail('RESOURCE_LIMIT','assembly output')
    try: return result.stdout.decode('utf-8')
    except UnicodeError: fail('INVALID_FORMAT','assembly output encoding')
