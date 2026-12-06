
# M5StickC Plus 1.1 + Unit ToF
# UIFlow2 MicroPython
# Non-contact distance meter

import M5
from M5 import Widgets
from machine import I2C, Pin
import time
import unit

# -----------------------------------
# Initialization
# -----------------------------------
M5.begin()

i2c = I2C(
    0,
    sda=Pin(32),
    scl=Pin(33),
    freq=100000
)

print("I2C:", [hex(x) for x in i2c.scan()])

# UIFlow2 ToF driver
TOFUnit = getattr(unit, "TOFUnit", None)
if TOFUnit is None:
    TOFUnit = getattr(unit, "ToFUnit", None)

if TOFUnit is None:
    raise RuntimeError("ToF driver not found")

tof = TOFUnit(i2c, 0x29)

# -----------------------------------
# Display
# -----------------------------------
Widgets.fillScreen(0x000000)

title = Widgets.Label(
    "ToF Distance",
    10, 15, 1.0,
    0xFFFFFF, 0x000000,
    Widgets.FONTS.DejaVu18
)

value = Widgets.Label(
    "--- mm",
    20, 65, 1.0,
    0x00FF00, 0x000000,
    Widgets.FONTS.DejaVu24
)

# -----------------------------------
# Measurement
# -----------------------------------
while True:
    M5.update()

    try:
        distance = tof.get_distance

        if callable(distance):
            distance = distance()

        # cm‚©‚çmm‚ÉŠ·ŽZ
        distance = distance * 10

        value.setText(
            "{:.0f} mm".format(distance)
        )

        print("Distance:", distance, "mm")

    except Exception as e:
        print("Measurement error:", e)
        value.setText("ERROR")

    time.sleep_ms(200)

