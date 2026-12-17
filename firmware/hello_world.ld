MEMORY { SRAM (rwx) : ORIGIN = 0x1FFF2000, LENGTH = 0x8000 }
ENTRY(Reset_Handler)
SECTIONS {
    .vectors 0x1FFF2000 : { KEEP(*(.vectors)) } > SRAM
    .text : { *(.text) *(.text.*) } > SRAM
    .rodata : { *(.rodata) *(.rodata.*) } > SRAM
}
