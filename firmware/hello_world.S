/*
 * v16: divisor=17 (115200 baud @ 32MHz)
 * 32 MHz 是正常启动模式的时钟频率
 */
.section .vectors, "a"
    .align 10
    .globl __Vectors
__Vectors:
    .long Reset_Handler
    .rept 31
    .long Reset_Handler
    .endr

.section .text
    .align 2
    .globl Reset_Handler
Reset_Handler:
    lrw     r0, 0x1FFF0D88
    mov     r14, r0

    /* IOMUX */
    lrw     r1, 0x40003800
    movi    r2, 0x18
    stw     r2, (r1, 0)
    lrw     r1, 0x4000380C
    movi    r2, 0x60
    stw     r2, (r1, 0)
    lrw     r1, 0x4000381C
    lrw     r2, 0x00050400
    stw     r2, (r1, 0)

    /* UART0: divisor=17 → 117647 baud @ 32MHz ≈ 115200 */
    lrw     r1, 0x40004000
    movi    r0, 0x80
    stb     r0, (r1, 0x0C)      /* LCR: DLAB=1 */
    movi    r0, 17              /* 0x11 */
    stb     r0, (r1, 0x00)      /* DLL = 17 */
    movi    r0, 0
    stb     r0, (r1, 0x04)      /* DLM = 0 */
    movi    r0, 3
    stb     r0, (r1, 0x0C)      /* LCR: 8N1 */
    movi    r0, 0xC1
    stb     r0, (r1, 0x08)      /* FCR */

    /* 等一下让 UART 稳定 */
    movi    r3, 0x2000
1:
    subi    r3, 1
    cmpnei  r3, 0
    bt      1b

    /* stw 写 THR */
    lrw     r1, 0x40004000

    /* "Hello World!\r\n" */
    movi    r2, 0x48     /* H */
    stw     r2, (r1, 0)
    movi    r2, 0x65     /* e */
    stw     r2, (r1, 0)
    movi    r2, 0x6C     /* l */
    stw     r2, (r1, 0)
    movi    r2, 0x6C     /* l */
    stw     r2, (r1, 0)
    movi    r2, 0x6F     /* o */
    stw     r2, (r1, 0)
    movi    r2, 0x20     /* space */
    stw     r2, (r1, 0)
    movi    r2, 0x57     /* W */
    stw     r2, (r1, 0)
    movi    r2, 0x6F     /* o */
    stw     r2, (r1, 0)
    movi    r2, 0x72     /* r */
    stw     r2, (r1, 0)
    movi    r2, 0x6C     /* l */
    stw     r2, (r1, 0)
    movi    r2, 0x64     /* d */
    stw     r2, (r1, 0)
    movi    r2, 0x21     /* ! */
    stw     r2, (r1, 0)
    movi    r2, 0x0D     /* CR */
    stw     r2, (r1, 0)
    movi    r2, 0x0A     /* LF */
    stw     r2, (r1, 0)

    /* 循环 U */
loop:
    movi    r2, 0x55
    stw     r2, (r1, 0)
    movi    r3, 0x8000
delay:
    subi    r3, 1
    cmpnei  r3, 0
    bt      delay
    br      loop
