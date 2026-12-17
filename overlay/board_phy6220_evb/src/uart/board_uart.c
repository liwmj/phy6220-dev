/*
 * Copyright (C) 2019-2020 Alibaba Group Holding Limited
 *
 * SPDX-License-Identifier: Apache-2.0
 *
 * PHY6220 board UART init.
 * NOTE: rvm_uart_drv_register(0) 为关键修复——注册 uart0 设备，
 *       否则驱动会被链接器 --gc-sections 回收，printf 静默无输出。
 */
#include <stdlib.h>
#include <stdio.h>

#include <board.h>
#include <devices/devicelist.h>

void board_uart_init(void)
{
    drv_pinmux_config(BOARD_UART0_TX_PIN, FMUX_UART0_TX);
    drv_pinmux_config(BOARD_UART0_RX_PIN, FMUX_UART0_RX);
    rvm_uart_drv_register(0);
}