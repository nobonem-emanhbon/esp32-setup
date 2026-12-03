// =========================================================================
// TFT_eSPI User_Setup.h — Configured for ESP32-2432S028R (CYD 2.8" 2-USB)
// Original file backed up to User_Setup.h.bak
// =========================================================================
#define USER_SETUP_INFO "ESP32-2432S028R_CYD_2USB"

// --- Display Driver ---
// Most 2-USB (Micro-USB + Type-C) CYD boards use ST7789.
// If colors or screen look wrong on first test, comment ST7789_DRIVER
// and uncomment ILI9341_2_DRIVER below.
#define ST7789_DRIVER
// #define ILI9341_2_DRIVER

#define TFT_WIDTH  240
#define TFT_HEIGHT 320

#define TFT_RGB_ORDER TFT_BGR
#define TFT_INVERSION_ON
// #define TFT_INVERSION_OFF

// --- Backlight ---
#define TFT_BL   21
#define TFT_BACKLIGHT_ON HIGH

// --- SPI Pins (CYD uses HSPI for TFT) ---
#define USE_HSPI_PORT
#define TFT_MISO 12
#define TFT_MOSI 13
#define TFT_SCLK 14
#define TFT_CS   15
#define TFT_DC    2
#define TFT_RST  -1

// Note: XPT2046 Touch uses a separate SPI bus on CYD
// (CLK=25, MOSI=32, MISO=39, CS=33, IRQ=36) handled via XPT2046_Touchscreen.

// --- Fonts ---
#define LOAD_GLCD
#define LOAD_FONT2
#define LOAD_FONT4
#define LOAD_FONT6
#define LOAD_FONT7
#define LOAD_FONT8
#define LOAD_GFXFF
#define SMOOTH_FONT

// --- SPI Frequencies ---
#define SPI_FREQUENCY        40000000
#define SPI_READ_FREQUENCY   20000000
#define SPI_TOUCH_FREQUENCY   2500000
