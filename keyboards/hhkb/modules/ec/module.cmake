target_sources(${TARGET_NAME} PRIVATE
    "${DMK_ROOT}/dmk_core/features/ec_curve.c"
    "${CMAKE_CURRENT_LIST_DIR}/classic_matrix.c"
    "${CMAKE_CURRENT_LIST_DIR}/ec_settings.c"
    "${CMAKE_CURRENT_LIST_DIR}/matrix.c"
    "${CMAKE_CURRENT_LIST_DIR}/rapid_trigger.c"
)
# One data section per file lets GCC address all of ec_settings.c's statics from one anchor
# instead of a literal-pool entry per variable: about 270 bytes less flash on the 64 KiB Bank 2.
# Every static in the file is used, so --gc-sections has nothing to drop there anyway.
set_source_files_properties("${CMAKE_CURRENT_LIST_DIR}/ec_settings.c" PROPERTIES COMPILE_OPTIONS "-fno-data-sections")
# Link-time optimization for cold configuration and storage code only, as upstream does
# (aroum/dmk fd851b2, 5da676c), to keep Hybrid builds within Bank 2. The scan, the matrix task,
# interrupts and the FreeRTOS port keep their code generation. Every weak function in vial.c
# that HHKB overrides is overridden from one of these files, so LTO sees both definitions.
set_property(SOURCE
    "${DMK_ROOT}/dmk_core/features/vial.c"
    "${CMAKE_CURRENT_LIST_DIR}/ec_settings.c"
    "${CMAKE_CURRENT_LIST_DIR}/../via_settings/hhkb_keymap_storage.c"
    "${CMAKE_CURRENT_LIST_DIR}/../via_settings/hhkb_via_controls.c"
    APPEND PROPERTY COMPILE_OPTIONS -flto)
target_link_options(${TARGET_NAME} PRIVATE -flto)
# VIA dispatch and keymap storage: smallest code (upstream does the same).
set_property(SOURCE "${DMK_ROOT}/dmk_core/features/vial.c"
    "${CMAKE_CURRENT_LIST_DIR}/../via_settings/hhkb_keymap_storage.c"
    APPEND PROPERTY COMPILE_OPTIONS -Oz)
