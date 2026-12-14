/* Type metadata and public scalar fixtures only; no secret-key object is made. */
#include <stdint.h>
#include <limits.h>
#include <float.h>
#include <stdio.h>
#include <string.h>

#include "poly.h"

#define INTEGER_FIELDS(X) X(f) X(g) X(F) X(G)
#define FLOAT_FIELDS(X) \
    X(b10) X(b11) X(b20) X(b21) \
    X(GSO_b10) X(GSO_b11) X(GSO_b20) X(GSO_b21) \
    X(beta10) X(beta11) X(beta20) X(beta21) X(sigma1) X(sigma2)

#define CHECK_INTEGER(member) \
    _Static_assert(_Generic(&((secret_key *)0)->member, \
                           int8_t (*)[ANTRAG_D]: 1, default: 0), \
                   #member " must be an embedded int8_t array");
#define CHECK_FLOAT(member) \
    _Static_assert(_Generic(&((secret_key *)0)->member, \
                           poly *: 1, default: 0), \
                   #member " must be an embedded poly");

INTEGER_FIELDS(CHECK_INTEGER)
FLOAT_FIELDS(CHECK_FLOAT)
_Static_assert(_Generic(&((poly *)0)->coeffs,
                       fpr (*)[ANTRAG_D]: 1, default: 0),
               "poly.coeffs must be an embedded fpr array");
_Static_assert(_Generic(((fpr *)0)->v, double: 1, default: 0),
               "fpr.v must have type double");

#define COUNT_FIELD(member) + 1
#define MEMBER_SIZE(member) + sizeof(((secret_key *)0)->member)
#define INTEGER_BYTES (0 INTEGER_FIELDS(MEMBER_SIZE))
#define FLOAT_BYTES (0 FLOAT_FIELDS(MEMBER_SIZE))
#define ARRAY_COUNT(expression) (sizeof(expression) / sizeof((expression)[0]))

_Static_assert(sizeof(secret_key) >= INTEGER_BYTES + FLOAT_BYTES,
               "member sizes must fit in secret_key");

static void print_type(const char *name, size_t size, size_t alignment,
                       int last)
{
    printf("    \"%s\": {\"size_bytes\": %zu, \"alignment_bytes\": %zu}%s\n",
           name, size, alignment, last ? "" : ",");
}

static void print_hex(const unsigned char *bytes, size_t length)
{
    for (size_t i = 0; i < length; ++i) {
        printf("%02x", (unsigned int)bytes[i]);
    }
}

static const char *integer_byte_order(void)
{
    const uint32_t marker = UINT32_C(0x01020304);
    const unsigned char little[] = {4, 3, 2, 1};
    const unsigned char big[] = {1, 2, 3, 4};
    unsigned char bytes[sizeof marker];

    memcpy(bytes, &marker, sizeof marker);
    if (sizeof marker == sizeof little &&
        memcmp(bytes, little, sizeof little) == 0) {
        return "little";
    }
    if (sizeof marker == sizeof big &&
        memcmp(bytes, big, sizeof big) == 0) {
        return "big";
    }
    return "other";
}

static void print_integer_fixtures(void)
{
    const int8_t values[] = {INT8_MIN, -1, 0, 1, INT8_MAX};

    puts("    \"integer_fixtures\": [");
    for (size_t i = 0; i < ARRAY_COUNT(values); ++i) {
        unsigned char bytes[sizeof values[i]];

        memcpy(bytes, &values[i], sizeof values[i]);
        printf("      {\"label\": \"%d\", \"value\": %d, \"hex\": \"",
               (int)values[i], (int)values[i]);
        print_hex(bytes, sizeof bytes);
        printf("\"}%s\n", i + 1 == ARRAY_COUNT(values) ? "" : ",");
    }
    puts("    ],");
}

static void print_double_fixtures(void)
{
    const struct {
        const char *label;
        double value;
    } fixtures[] = {
        {"positive_zero", 0.0},
        {"negative_zero", -0.0},
        {"one", 1.0},
        {"minus_one", -1.0},
        {"half", 0.5}
    };

    puts("    \"double_fixtures\": [");
    for (size_t i = 0; i < ARRAY_COUNT(fixtures); ++i) {
        unsigned char bytes[sizeof fixtures[i].value];

        memcpy(bytes, &fixtures[i].value, sizeof fixtures[i].value);
        printf("      {\"label\": \"%s\", \"hex\": \"", fixtures[i].label);
        print_hex(bytes, sizeof bytes);
        printf("\"}%s\n", i + 1 == ARRAY_COUNT(fixtures) ? "" : ",");
    }
    puts("    ]");
}

int main(void)
{
    const size_t integer_bytes = INTEGER_BYTES;
    const size_t float_bytes = FLOAT_BYTES;

    puts("{");
    puts("  \"schema_version\": 1,");
    printf("  \"parameters\": {\"n\": %d, \"q\": %d},\n", ANTRAG_D, ANTRAG_Q);
    puts("  \"types\": {");
    print_type("int8_t", sizeof(int8_t), _Alignof(int8_t), 0);
    print_type("double", sizeof(double), _Alignof(double), 0);
    print_type("fpr", sizeof(fpr), _Alignof(fpr), 0);
    print_type("poly", sizeof(poly), _Alignof(poly), 0);
    print_type("secret_key", sizeof(secret_key), _Alignof(secret_key), 1);
    puts("  },");
    puts("  \"numeric_profile\": {");
    printf("    \"char_bit\": %d, \"int8_min\": %d, \"int8_max\": %d,\n",
           CHAR_BIT, (int)INT8_MIN, (int)INT8_MAX);
    printf("    \"flt_radix\": %d, \"dbl_mant_dig\": %d,\n", FLT_RADIX, DBL_MANT_DIG);
    printf("    \"dbl_min_exp\": %d, \"dbl_max_exp\": %d,\n", DBL_MIN_EXP, DBL_MAX_EXP);
#ifdef __STDC_IEC_559__
    puts("    \"iec_559_macro\": true,");
#else
    puts("    \"iec_559_macro\": false,");
#endif
#ifdef __STDC_VERSION__
    printf("    \"stdc_version\": %ld\n", (long)__STDC_VERSION__);
#else
    puts("    \"stdc_version\": 0");
#endif
    puts("  },");
    puts("  \"array_lengths\": {");
    printf("    \"f\": %zu, \"g\": %zu, \"F\": %zu, \"G\": %zu,\n",
           ARRAY_COUNT(((secret_key *)0)->f), ARRAY_COUNT(((secret_key *)0)->g),
           ARRAY_COUNT(((secret_key *)0)->F), ARRAY_COUNT(((secret_key *)0)->G));
    printf("    \"poly_coeffs\": %zu\n", ARRAY_COUNT(((poly *)0)->coeffs));
    puts("  },");
    puts("  \"structure\": {");
    printf("    \"integer_field_count\": %d, \"float_field_count\": %d,\n",
           0 INTEGER_FIELDS(COUNT_FIELD), 0 FLOAT_FIELDS(COUNT_FIELD));
    printf("    \"integer_members_bytes\": %zu, \"float_members_bytes\": %zu,\n",
           integer_bytes, float_bytes);
    printf("    \"member_bytes_sum\": %zu, \"object_bytes\": %zu,\n",
           integer_bytes + float_bytes, sizeof(secret_key));
    printf("    \"total_padding_bytes\": %zu,\n",
           sizeof(secret_key) - integer_bytes - float_bytes);
    printf("    \"double_wrapping_padding_bytes\": %zu,\n", sizeof(fpr) - sizeof(double));
    printf("    \"poly_array_padding_bytes\": %zu,\n", sizeof(poly) - sizeof(fpr[ANTRAG_D]));
    puts("    \"member_type_checks_passed\": true");
    puts("  },");
    puts("  \"encoding\": {");
    printf("    \"integer_byte_order\": \"%s\",\n", integer_byte_order());
    print_integer_fixtures();
    print_double_fixtures();
    puts("  }");
    puts("}");
    return 0;
}
