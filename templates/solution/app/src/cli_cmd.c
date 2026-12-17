/*
 * SPDX-License-Identifier: Apache-2.0
 *
 * 示例 CLI 命令：sysver + AT+REBOOT
 * AT+REBOOT 用于"软入口"烧录：APP 收到后软复位，配合 TM 高进入下载模式。
 */
#include <aos/kernel.h>
#include <aos/cli.h>
#include "app_main.h"

static void version_cmd(char *buf, int32_t len, int32_t argc, char **argv)
{
    aos_cli_printf("kernel version : %s\r\n", aos_kernel_version_get());
}

static void at_reboot_cmd(char *buf, int32_t len, int32_t argc, char **argv)
{
    aos_cli_printf("OK\r\n");
    volatile int dly = 200000;
    while (dly--) {}
    aos_reboot();
}

static int cli_reg_cmd_kernel(void)
{
    static const struct cli_command cmd_info = {
        "sysver", "sysver", version_cmd,
    };
    aos_cli_register_command(&cmd_info);

    static const struct cli_command cmd_reboot = {
        "AT+REBOOT", "AT+REBOOT : software reset and reboot", at_reboot_cmd,
    };
    aos_cli_register_command(&cmd_reboot);
    return 0;
}

void board_cli_init(void)
{
    aos_cli_init();
    cli_reg_cmd_kernel();
}