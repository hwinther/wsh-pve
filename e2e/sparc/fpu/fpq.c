/*
 * fpq: IEEE 754 corner cases of the SPARC FPU, run in a NetBSD sparc or sparc64 guest by
 * scenarios/fpu.py. Each check compares the bits a result has with the correctly rounded bits
 * (computed with exact rational arithmetic when the test was written), and the exception flags an
 * operation raises with the exact set IEEE 754 asks for.
 *
 *   rounding    1/3 and -1/3 in single, double and quad in the four rounding modes (FSR.RD)
 *   flags       divide by zero, invalid, overflow, underflow, inexact: each operation raises
 *               exactly its own (FSR.cexc/aexc through fetestexcept)
 *   subnormals  exact and inexact subnormal results, the smallest subnormal halved
 *   sqrt        fsqrts and fsqrtd of 2, of -1 (invalid)
 *   quad        faddq, fsubq, fmulq (a tie, rounded to even), fdivq, fsqrtq, fdtoq, fqtod by inline
 *               assembly. No SPARC up to the UltraSPARC II implements them: the CPU traps
 *               (unimplemented FPop) and the kernel's FPU emulator computes them, honouring FSR.RD
 *
 * Prints one line per failed check and "fpq: N checks, M errors"; exits 1 when M > 0.
 * Build: cc -O0 -o fpq fpq.c -lm (no -ffast-math; -O0 keeps every operation at run time).
 *
 * Copyright (c) 2026 Hans Christian Winther-Sorensen
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include <fenv.h>
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#if !defined(__sparc__) && !defined(__sparc)
#error "fpq tests the SPARC FPU"
#endif

static int checks, errors;

static void check_u64(const char *what, uint64_t got, uint64_t want)
{
    checks++;
    if (got != want) {
        errors++;
        printf("FAIL %s: got %016llx, want %016llx\n", what, (unsigned long long)got,
               (unsigned long long)want);
    }
}

static void check_flags(const char *what, int got, int want)
{
    checks++;
    if (got != want) {
        errors++;
        printf("FAIL %s: flags %#x, want %#x\n", what, got, want);
    }
}

static uint64_t dbits(double d)
{
    uint64_t u;
    memcpy(&u, &d, sizeof u);
    return u;
}

static uint32_t fbits(float f)
{
    uint32_t u;
    memcpy(&u, &f, sizeof u);
    return u;
}

static double dfrom(uint64_t u)
{
    double d;
    memcpy(&d, &u, sizeof d);
    return d;
}

#define ALL_EXCEPT (FE_DIVBYZERO | FE_INVALID | FE_OVERFLOW | FE_UNDERFLOW | FE_INEXACT)

/* A quad is two 64-bit words, the high one first (big-endian), 8-aligned for ldd/std. */
typedef struct { uint64_t hi, lo; } quad;

#define QCLOBBER "memory", "f0", "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11"
#define QOP3(name, insn)                                                                     \
    static void name(quad *r, const quad *a, const quad *b)                                  \
    {                                                                                        \
        __asm__ __volatile__("ldd [%1], %%f0\n\tldd [%1+8], %%f2\n\t"                        \
                             "ldd [%2], %%f4\n\tldd [%2+8], %%f6\n\t"                        \
                             insn " %%f0, %%f4, %%f8\n\t"                                    \
                             "std %%f8, [%0]\n\tstd %%f10, [%0+8]"                           \
                             : : "r"(r), "r"(a), "r"(b) : QCLOBBER);                         \
    }
QOP3(qadd, "faddq")
QOP3(qsub, "fsubq")
QOP3(qmul, "fmulq")
QOP3(qdiv, "fdivq")

static void qsqrt(quad *r, const quad *a)
{
    __asm__ __volatile__("ldd [%1], %%f0\n\tldd [%1+8], %%f2\n\t"
                         "fsqrtq %%f0, %%f8\n\t"
                         "std %%f8, [%0]\n\tstd %%f10, [%0+8]"
                         : : "r"(r), "r"(a) : QCLOBBER);
}

static void qfromd(quad *r, const uint64_t *d)
{
    __asm__ __volatile__("ldd [%1], %%f0\n\tfdtoq %%f0, %%f8\n\t"
                         "std %%f8, [%0]\n\tstd %%f10, [%0+8]"
                         : : "r"(r), "r"(d) : QCLOBBER);
}

static void qtod(uint64_t *r, const quad *a)
{
    __asm__ __volatile__("ldd [%1], %%f0\n\tldd [%1+8], %%f2\n\t"
                         "fqtod %%f0, %%f8\n\tstd %%f8, [%0]"
                         : : "r"(r), "r"(a) : QCLOBBER);
}

static void check_q(const char *what, const quad *got, uint64_t hi, uint64_t lo)
{
    checks++;
    if (got->hi != hi || got->lo != lo) {
        errors++;
        printf("FAIL %s: got %016llx%016llx, want %016llx%016llx\n", what,
               (unsigned long long)got->hi, (unsigned long long)got->lo,
               (unsigned long long)hi, (unsigned long long)lo);
    }
}

static const quad Q1 = {0x3fff000000000000ULL, 0}, Q2 = {0x4000000000000000ULL, 0},
                  Q3 = {0x4000800000000000ULL, 0}, QM1 = {0xbfff000000000000ULL, 0},
                  Q2M112 = {0x3f8f000000000000ULL, 0}, Q2M113 = {0x3f8e000000000000ULL, 0},
                  QTHIRD = {0x3ffd555555555555ULL, 0x5555555555555555ULL};

/* The four rounding modes and the correctly rounded results of 1/3, -1/3 and sqrt(2) in each. */
static const struct {
    const char *name;
    int mode;
    uint32_t f3;
    uint64_t d3, dm3, q3lo, qm3lo, qs2lo;
} RM[] = {
    {"nearest", FE_TONEAREST, 0x3eaaaaab, 0x3fd5555555555555ULL, 0xbfd5555555555555ULL,
     0x5555555555555555ULL, 0x5555555555555555ULL, 0xc908b2fb1366ea95ULL},
    {"towardzero", FE_TOWARDZERO, 0x3eaaaaaa, 0x3fd5555555555555ULL, 0xbfd5555555555555ULL,
     0x5555555555555555ULL, 0x5555555555555555ULL, 0xc908b2fb1366ea95ULL},
    {"upward", FE_UPWARD, 0x3eaaaaab, 0x3fd5555555555556ULL, 0xbfd5555555555555ULL,
     0x5555555555555556ULL, 0x5555555555555555ULL, 0xc908b2fb1366ea96ULL},
    {"downward", FE_DOWNWARD, 0x3eaaaaaa, 0x3fd5555555555555ULL, 0xbfd5555555555556ULL,
     0x5555555555555555ULL, 0x5555555555555556ULL, 0xc908b2fb1366ea95ULL},
};

static void rounding(void)
{
    volatile float f1 = 1.0f, f3 = 3.0f;
    volatile double d1 = 1.0, d3 = 3.0;
    char what[64];
    unsigned i;

    for (i = 0; i < sizeof RM / sizeof RM[0]; i++) {
        quad q;
        if (fesetround(RM[i].mode) != 0) {
            checks++;
            errors++;
            printf("FAIL fesetround(%s)\n", RM[i].name);
            continue;
        }
        snprintf(what, sizeof what, "fdivs 1/3 %s", RM[i].name);
        check_u64(what, fbits(f1 / f3), RM[i].f3);
        snprintf(what, sizeof what, "fdivd 1/3 %s", RM[i].name);
        check_u64(what, dbits(d1 / d3), RM[i].d3);
        snprintf(what, sizeof what, "fdivd -1/3 %s", RM[i].name);
        check_u64(what, dbits(-d1 / d3), RM[i].dm3);
        snprintf(what, sizeof what, "fdivq 1/3 %s", RM[i].name);
        qdiv(&q, &Q1, &Q3);
        check_q(what, &q, 0x3ffd555555555555ULL, RM[i].q3lo);
        snprintf(what, sizeof what, "fdivq -1/3 %s", RM[i].name);
        qdiv(&q, &QM1, &Q3);
        check_q(what, &q, 0xbffd555555555555ULL, RM[i].qm3lo);
        snprintf(what, sizeof what, "fsqrtq 2 %s", RM[i].name);
        qsqrt(&q, &Q2);
        check_q(what, &q, 0x3fff6a09e667f3bcULL, RM[i].qs2lo);
    }
    fesetround(FE_TONEAREST);
}

static void flags(void)
{
    volatile double zero = 0.0, one = 1.0, three = 3.0, big = DBL_MAX, small = DBL_MIN, r;

    feclearexcept(ALL_EXCEPT);
    r = one / zero;
    check_flags("1/0", fetestexcept(ALL_EXCEPT), FE_DIVBYZERO);
    check_u64("1/0 = +inf", dbits(r), 0x7ff0000000000000ULL);

    feclearexcept(ALL_EXCEPT);
    r = zero / zero;
    check_flags("0/0", fetestexcept(ALL_EXCEPT), FE_INVALID);
    checks++;
    if (r == r) {
        errors++;
        printf("FAIL 0/0 is not a NaN: %016llx\n", (unsigned long long)dbits(r));
    }

    feclearexcept(ALL_EXCEPT);
    r = big * 2.0;
    check_flags("DBL_MAX*2", fetestexcept(ALL_EXCEPT), FE_OVERFLOW | FE_INEXACT);
    check_u64("DBL_MAX*2 = +inf", dbits(r), 0x7ff0000000000000ULL);

    feclearexcept(ALL_EXCEPT);
    r = small / three;
    check_flags("DBL_MIN/3", fetestexcept(ALL_EXCEPT), FE_UNDERFLOW | FE_INEXACT);
    check_u64("DBL_MIN/3", dbits(r), 0x0005555555555555ULL);

    /* An exact subnormal result is no underflow when underflow isn't trapped (IEEE 754 7.5). */
    feclearexcept(ALL_EXCEPT);
    r = small / 2.0;
    check_flags("DBL_MIN/2 (exact)", fetestexcept(ALL_EXCEPT), 0);
    check_u64("DBL_MIN/2", dbits(r), 0x0008000000000000ULL);

    feclearexcept(ALL_EXCEPT);
    r = one / three;
    check_flags("1/3", fetestexcept(ALL_EXCEPT), FE_INEXACT);

    feclearexcept(ALL_EXCEPT);
    r = three * one;
    check_flags("3*1 (exact)", fetestexcept(ALL_EXCEPT), 0);
    (void)r;
}

static void subnormals(void)
{
    volatile double tiny = dfrom(1), half = 0.5, two = 2.0, r;
    volatile float ftiny, fhalf = 0.5f, fr;
    uint32_t one = 1;

    memcpy((void *)&ftiny, &one, sizeof one);

    feclearexcept(ALL_EXCEPT);
    r = tiny * half; /* 2^-1075: a tie between 0 and 2^-1074, to even: 0 */
    check_u64("2^-1074 * 0.5", dbits(r), 0);
    check_flags("2^-1074 * 0.5 flags", fetestexcept(ALL_EXCEPT), FE_UNDERFLOW | FE_INEXACT);

    r = tiny + tiny;
    check_u64("2^-1074 + 2^-1074", dbits(r), 2);
    r = dfrom(0x0008000000000000ULL) * two;
    check_u64("(DBL_MIN/2) * 2", dbits(r), dbits(DBL_MIN));
    r = dfrom(0x000fffffffffffffULL) + tiny; /* the largest subnormal + the smallest = DBL_MIN */
    check_u64("max subnormal + 2^-1074", dbits(r), 0x0010000000000000ULL);

    fr = ftiny * fhalf;
    check_u64("2^-149 * 0.5 (single)", fbits(fr), 0);
    fr = ftiny * 3.0f;
    check_u64("2^-149 * 3 (single)", fbits(fr), 3);
}

static void roots(void)
{
    volatile float f2 = 2.0f, fr;
    volatile double d2 = 2.0, dm1 = -1.0, dr;

    __asm__ __volatile__("fsqrts %1, %0" : "=f"(fr) : "f"(f2));
    check_u64("fsqrts 2", fbits(fr), 0x3fb504f3);
    __asm__ __volatile__("fsqrtd %1, %0" : "=f"(dr) : "f"(d2));
    check_u64("fsqrtd 2", dbits(dr), 0x3ff6a09e667f3bcdULL);
    feclearexcept(ALL_EXCEPT);
    __asm__ __volatile__("fsqrtd %1, %0" : "=f"(dr) : "f"(dm1));
    check_flags("fsqrtd -1", fetestexcept(ALL_EXCEPT), FE_INVALID);
    checks++;
    if (dr == dr) {
        errors++;
        printf("FAIL fsqrtd -1 is not a NaN: %016llx\n", (unsigned long long)dbits(dr));
    }
}

static void quads(void)
{
    quad r;
    uint64_t d, dthird = 0x3fd5555555555555ULL;

    qadd(&r, &Q1, &Q2M112);
    check_q("faddq 1 + 2^-112", &r, 0x3fff000000000000ULL, 1);
    qsub(&r, &Q1, &Q2M113);
    check_q("fsubq 1 - 2^-113", &r, 0x3ffeffffffffffffULL, 0xffffffffffffffffULL);
    /* 3 * q(1/3) = 1 - 2^-114, halfway between 1 - 2^-113 and 1: rounded to even, 1 */
    qmul(&r, &QTHIRD, &Q3);
    check_q("fmulq 3 * q(1/3) (tie to even)", &r, 0x3fff000000000000ULL, 0);
    qdiv(&r, &Q1, &Q3);
    check_q("fdivq 1/3", &r, 0x3ffd555555555555ULL, 0x5555555555555555ULL);
    qsqrt(&r, &Q2);
    check_q("fsqrtq 2", &r, 0x3fff6a09e667f3bcULL, 0xc908b2fb1366ea95ULL);
    qfromd(&r, &dthird);
    check_q("fdtoq d(1/3)", &r, 0x3ffd555555555555ULL, 0x5000000000000000ULL);
    qtod(&d, &QTHIRD);
    check_u64("fqtod q(1/3)", d, 0x3fd5555555555555ULL);
}

int main(void)
{
    rounding();
    flags();
    subnormals();
    roots();
    quads();
    printf("fpq: %d checks, %d errors\n", checks, errors);
    return errors ? 1 : 0;
}
