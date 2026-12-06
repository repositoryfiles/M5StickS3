
import M5
from M5 import Widgets
from machine import I2C, Pin
from unit import NCIR2Unit
import time

# M5StickC Plus2‚Ì‰Šú‰»
M5.begin()

# NCIR2‚Ì‰Šú‰»
i2c = I2C(0, sda=Pin(32), scl=Pin(33), freq=100000)
ncir2 = NCIR2Unit(i2c, 0x5A)

# ‰æ–Êİ’è
Widgets.fillScreen(0x000000)

title = Widgets.Label(
    "NCIR2 Temperature",
    10, 15, 1.0,
    0xFFFFFF, 0x000000,
    Widgets.FONTS.DejaVu18
)

value = Widgets.Label(
    "--.- C",
    20, 65, 1.0,
    0x00FF00, 0x000000,
    Widgets.FONTS.DejaVu24
)

while True:
    M5.update()

    temp = ncir2.get_temperature_value

    value.setText("{:.1f} C".format(temp))

    time.sleep(0.5)
