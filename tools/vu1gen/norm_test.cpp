// build (x64 Native Tools prompt): cl /nologo /O2 /EHsc norm_test.cpp; exit code 0 = no mismatch (2026-12-07).
// Checks the 6-operation vuNormalize4 (in use since 2026-12-07) against the 9-operation one it replaced on all 2^32 bit patterns,
// and the magnitude range test against the exponent test it replaces.
#include <cstdint>
#include <cstdio>
#include <smmintrin.h>

static inline __m128 normOld(__m128 v)
{
    const __m128i value = _mm_castps_si128(v);
    const __m128i expMask = _mm_set1_epi32(0x7F800000);
    const __m128i exponent = _mm_and_si128(value, expMask);
    const __m128i zeroExponent = _mm_cmpeq_epi32(exponent, _mm_setzero_si128());
    const __m128i maxExponent = _mm_cmpeq_epi32(exponent, expMask);
    __m128i result = _mm_andnot_si128(_mm_and_si128(zeroExponent, _mm_set1_epi32(0x7FFFFFFF)), value);
    result = _mm_or_si128(result, _mm_and_si128(maxExponent, _mm_set1_epi32(0x007FFFFF)));
    result = _mm_andnot_si128(_mm_and_si128(maxExponent, _mm_set1_epi32(0x00800000)), result);
    return _mm_castsi128_ps(result);
}

static inline __m128 normNew(__m128 v)
{
    const __m128i value = _mm_castps_si128(v);
    const __m128i mag = _mm_and_si128(value, _mm_set1_epi32(0x7FFFFFFF));
    const __m128i clamped = _mm_min_epi32(mag, _mm_set1_epi32(0x7F7FFFFF));
    const __m128i kept = _mm_and_si128(clamped, _mm_cmpgt_epi32(mag, _mm_set1_epi32(0x007FFFFF)));
    return _mm_castsi128_ps(_mm_or_si128(_mm_xor_si128(value, mag), kept));
}

static inline __m128i inRange(__m128i absBits, uint32_t lo, uint32_t hi)
{
    const __m128i moved = _mm_add_epi32(absBits, _mm_set1_epi32(static_cast<int32_t>(0x80000000u - lo)));
    return _mm_cmplt_epi32(moved, _mm_set1_epi32(static_cast<int32_t>(0x80000000u + (hi - lo))));
}

int main()
{
    uint64_t bad = 0, badRange = 0, badRange2 = 0;
    for (uint64_t base = 0; base < (1ull << 32); base += 4)
    {
        const __m128i v = _mm_add_epi32(_mm_set1_epi32(static_cast<int32_t>(base)), _mm_set_epi32(3, 2, 1, 0));
        const __m128i a = _mm_castps_si128(normOld(_mm_castsi128_ps(v)));
        const __m128i b = _mm_castps_si128(normNew(_mm_castsi128_ps(v)));
        if (_mm_movemask_epi8(_mm_cmpeq_epi32(a, b)) != 0xFFFF)
            ++bad;
        // range test on |x|: exponent in [2, 253] (old test) and in [2, 233]
        const __m128i absBits = _mm_and_si128(v, _mm_set1_epi32(0x7FFFFFFF));
        const __m128i er = _mm_and_si128(_mm_srli_epi32(v, 23), _mm_set1_epi32(0xFF));
        const __m128i old253 = _mm_and_si128(_mm_cmpgt_epi32(er, _mm_set1_epi32(1)), _mm_cmplt_epi32(er, _mm_set1_epi32(254)));
        const __m128i old233 = _mm_and_si128(_mm_cmpgt_epi32(er, _mm_set1_epi32(1)), _mm_cmplt_epi32(er, _mm_set1_epi32(234)));
        if (_mm_movemask_epi8(_mm_cmpeq_epi32(old253, inRange(absBits, 0x01000000u, 0x7F000000u))) != 0xFFFF)
            ++badRange;
        if (_mm_movemask_epi8(_mm_cmpeq_epi32(old233, inRange(absBits, 0x01000000u, 0x75000000u))) != 0xFFFF)
            ++badRange2;
    }
    std::printf("normalize mismatches: %llu, range [2,253] mismatches: %llu, range [2,233] mismatches: %llu\n",
                static_cast<unsigned long long>(bad), static_cast<unsigned long long>(badRange),
                static_cast<unsigned long long>(badRange2));
    return bad || badRange || badRange2 ? 1 : 0;
}
