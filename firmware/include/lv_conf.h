#pragma once
#define LV_CONF_H
#define LV_COLOR_DEPTH 16
#define LV_MEM_SIZE (96 * 1024U)
#define LV_MEM_POOL_INCLUDE "veyra_lv_memory.h"
#define LV_MEM_POOL_ALLOC(size) veyra_lvgl_pool()
#define LV_FONT_MONTSERRAT_18 1
#define LV_FONT_MONTSERRAT_22 1
#define LV_FONT_MONTSERRAT_28 1
#define LV_FONT_MONTSERRAT_36 1
#define LV_FONT_MONTSERRAT_48 1
#define LV_FONT_DEFAULT &lv_font_montserrat_18

#define LV_USE_QRCODE 1
