/*
 * Copyright (C) 2017-2024 Alibaba Group Holding Limited
 *
 * SPDX-License-Identifier: Apache-2.0
 */
#include <aos/kernel.h>
#include <ulog/ulog.h>
#include "app_main.h"

#define TAG "app"

int main(int argc, char *argv[])
{
    board_yoc_init();
    LOGI(TAG, "app start........\n");
    while (1) {
        LOGI(TAG, "hello world");
        aos_msleep(3000);
    };
}