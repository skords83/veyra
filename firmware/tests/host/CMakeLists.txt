cmake_minimum_required(VERSION 3.16)
project(veyra_display_test C CXX)
set(CMAKE_CXX_STANDARD 17)
get_filename_component(FIRMWARE "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(LV_BUILD_CONF_PATH "${FIRMWARE}/include/lv_conf.h" CACHE PATH "" FORCE)
set(CONFIG_LV_BUILD_DEMOS OFF CACHE BOOL "" FORCE)
set(CONFIG_LV_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(CONFIG_LV_USE_THORVG_INTERNAL OFF CACHE BOOL "" FORCE)
add_subdirectory("${FIRMWARE}/.pio/libdeps/waveshare_lcd7_demo/lvgl" lvgl)
file(GLOB PANEL_FONTS "${FIRMWARE}/src/geometry/*.c")
add_executable(display_test display_test.cpp "${FIRMWARE}/src/ui.cpp" ${PANEL_FONTS}
    "${FIRMWARE}/src/fonts/veyra_latin_18.c"
    "${FIRMWARE}/src/fonts/veyra_latin_22.c"
    "${FIRMWARE}/src/fonts/veyra_latin_28.c")
target_include_directories(display_test PRIVATE "${FIRMWARE}/src" "${FIRMWARE}/include")
target_compile_definitions(display_test PRIVATE VEYRA_DEMO)
target_link_libraries(display_test PRIVATE lvgl::lvgl)
enable_testing()
add_test(NAME display_geometry COMMAND display_test)
