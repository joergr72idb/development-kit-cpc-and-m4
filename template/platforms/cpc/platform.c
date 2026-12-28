/* The CPC's machine layer: the rp_ calls of retro_platform.h, through the firmware (the kit's
 * lib/cpc). The firmware's text output scrolls by itself. */
#include "cpc.h"
#include "retro_platform.h"

static unsigned char read_char(void) __naked    /* KM READ CHAR: a key, or 0 - no waiting */
{
    __asm
        call    0xBB09              ; carry set: a character in A
        jr      c, 00001$
        xor     a, a
00001$:
        ld      l, a                ; for both SDCC calling conventions
        ret
    __endasm;
}

unsigned char rp_init(void)
{
    cpc_print("\x04\x01\x0c");          /* mode 1 (40 columns), clear the screen */
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; fujinet-network-cpc adds them */
}

void rp_exit(void)
{
    /* A binary started with RUN"NAME" restarts the CPC when it returns (the firmware was reset
       for it): wait for a key first, so that the last screen stays readable. */
    cpc_print("\r\n(A KEY RESTARTS THE CPC)");
    cpc_getkey();
}

void rp_clear(void)
{
    cpc_print("\x0c");
}

void rp_print(const char *s)
{
    cpc_print(s);                       /* TXT OUTPUT; '\n' becomes CR LF */
}

/* the firmware's codes -> the codes of retro_platform.h. From the normal key translation table
   in the 6128 OS ROM (at &1EEF in the ROM file): cursor up &F0, down &F1, left &F2, right &F3,
   DEL &7F, ESC &FC. Joystick 0 types &0B/&0A/&08/&09 (up, down, left, right): 0 here, so that a
   waiting program never takes a stick move for a key. Its fire buttons type X and Z, the same as
   the letter keys. */
static unsigned char key_code(unsigned char c)
{
    switch (c) {
    case 0xF0: return RP_KEY_UP;        /* the cursor keys */
    case 0xF1: return RP_KEY_DOWN;
    case 0xF2: return RP_KEY_LEFT;
    case 0xF3: return RP_KEY_RIGHT;
    case 0x7F: return RP_KEY_DEL;
    case 0xFC: return RP_KEY_ESC;
    case 0x08: case 0x09: case 0x0A: case 0x0B: return RP_KEY_NONE;
    }
    if (c >= 'a' && c <= 'z')
        return c - 'a' + 'A';
    return c;                           /* RETURN is 13 already */
}

unsigned char rp_key(void)
{
    unsigned char c = read_char();
    return c ? key_code(c) : RP_KEY_NONE;
}

unsigned char rp_wait_key(void)
{
    unsigned char k;

    do
        k = key_code(cpc_getkey());
    while (k == RP_KEY_NONE);
    return k;
}

static unsigned int cursor;             /* H = column, L = row, both from 1 */

static void get_cursor(void) __naked
{
    __asm
        call    0xBB78              ; TXT GET CURSOR
        ld      (_cursor), hl
        ret
    __endasm;
}

static void set_cursor(void) __naked
{
    __asm
        ld      hl, (_cursor)
        jp      0xBB75              ; TXT SET CURSOR
    __endasm;
}

void rp_text(unsigned char row, unsigned char col, const char *s, unsigned char width)
{
    unsigned int was;

    if (row >= RP_ROWS || col >= RP_COLS)
        return;
    if (width > RP_COLS - col)
        width = RP_COLS - col;
    get_cursor();
    was = cursor;
    cursor = ((unsigned int)(col + 1) << 8) | (row + 1);
    set_cursor();
    for (; width; --width)
        putchar(*s ? *s++ : ' ');       /* the firmware scrolls only before the next character */
    cursor = was;
    set_cursor();
}

static unsigned long ticks;             /* 300 a second */

static void get_time(void) __naked
{
    __asm
        call    0xBD0D              ; KL TIME PLEASE: DE = high word, HL = low word
        ld      (_ticks), hl
        ld      (_ticks + 2), de
        ret
    __endasm;
}

unsigned int rp_clock(void)
{
    get_time();
    return (unsigned int)(ticks / 6);
}

static unsigned char joystick(void) __naked     /* KM GET JOYSTICK: H = joystick 0 */
{
    __asm
        call    0xBB24
        ld      l, h                ; for both SDCC calling conventions
        ld      a, h
        ret
    __endasm;
}

unsigned char rp_stick(void)
{
    unsigned char j = joystick();

    if (j & 1) return RP_KEY_UP;
    if (j & 2) return RP_KEY_DOWN;
    if (j & 4) return RP_KEY_LEFT;
    if (j & 8) return RP_KEY_RIGHT;
    return 0;
}

unsigned char rp_fire(void)
{
    return (joystick() & 0x30) != 0;    /* both fire buttons */
}
