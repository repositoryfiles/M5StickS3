# M5GO / UIFlow2.0 Ver.2.5.5-4MB
from machine import I2C, Pin
import time
import math
import M5

# =====================================
# 設定
# =====================================

ADDR = 0x57
SAMPLE_RATE = 100

BUFFER_SIZE = 500

DRAW_INTERVAL_MS = 500
R_INTERVAL_MS = 3000

MIN_INTERVAL = 400
MAX_INTERVAL = 1500
NO_BEAT_TIMEOUT = 2500

# フィルタ周波数
HP_FREQ = 0.7
LP_FREQ = 3.0

# 未校正の実験用近似式
SPO2_A = 110.0
SPO2_B = 25.0

# =====================================
# フィルタ係数
# =====================================

dt = 1.0 / SAMPLE_RATE

rc_hp = 1.0 / (2 * math.pi * HP_FREQ)
rc_lp = 1.0 / (2 * math.pi * LP_FREQ)

hp_alpha = rc_hp / (rc_hp + dt)
lp_alpha = dt / (rc_lp + dt)

# =====================================
# M5Stack初期化
# =====================================

M5.begin()
LCD = M5.Lcd

BLACK = 0x000000
WHITE = 0xFFFFFF
GREEN = 0x00FF00
CYAN = 0x00FFFF
YELLOW = 0xFFFF00

# =====================================
# I2C初期化
# =====================================

i2c = I2C(
    0,
    sda=Pin(21),
    scl=Pin(22),
    freq=100000
)

def write_reg(reg, value):
    i2c.writeto_mem(
        ADDR, reg, bytes([value])
    )

def read_reg(reg):
    return i2c.readfrom_mem(
        ADDR, reg, 1
    )[0]

print("I2C:", [hex(x) for x in i2c.scan()])

if ADDR not in i2c.scan():
    raise RuntimeError("MAX30100 not found")

# =====================================
# MAX30100初期化
# =====================================

write_reg(0x06, 0x40)
time.sleep_ms(100)

# シャットダウン
write_reg(0x06, 0x80)

# FIFO初期化
write_reg(0x02, 0)
write_reg(0x03, 0)
write_reg(0x04, 0)

# SpO2測定条件の設定
# 高分解能、100Hz、LEDパルス幅1600us
write_reg(0x07, 0x47)

# RED・IRとも約14.2mA（公称値）
write_reg(0x09, 0x44)

# =====================================
# データ用変数
# =====================================

wave = []
ir_raw = []
red_raw = []

ir_filtered = []
red_filtered = []

# ハイパス用
ir_prev = None
red_prev = None

ir_hp = 0.0
red_hp = 0.0

# ローパス用
ir_lp = 0.0
red_lp = 0.0

last_ir = 0
last_red = 0

# 心拍数
armed = False
last_beat_time = None
intervals = []
bpm = 0

threshold_high = 0
threshold_low = 0

# RとSpO2
dc_ir = 0
dc_red = 0
ac_ir = 0
ac_red = 0

ratio_r = None
spo2_est = None

# 診断
sample_index = 0
sample_count = 0

sps = 0
overflow_max = 0

last_second = time.ticks_ms()
last_draw = time.ticks_ms()
last_ratio = time.ticks_ms()

# =====================================
# 補助関数
# =====================================

def median(values):
    v = sorted(values)
    return v[len(v) // 2]

# =====================================
# 心拍検出
# =====================================

def detect_beat(value, sample_time):
    global armed, last_beat_time
    global bpm, intervals

    if value < threshold_low:
        armed = True

    if armed and value > threshold_high:
        armed = False

        if last_beat_time is None:
            last_beat_time = sample_time
            return

        interval = sample_time - last_beat_time

        if interval < MIN_INTERVAL:
            return

        if interval <= MAX_INTERVAL:
            intervals.append(interval)

            if len(intervals) > 5:
                intervals.pop(0)

            bpm = int(
                60000 / median(intervals)
            )
        else:
            intervals = []
            bpm = 0

        last_beat_time = sample_time

# =====================================
# バンドパスフィルタ
# =====================================

def filter_sample(ir, red):
    global ir_prev, red_prev
    global ir_hp, red_hp
    global ir_lp, red_lp

    if ir_prev is None:
        ir_prev = ir
        red_prev = red
        return 0.0, 0.0

    # ハイパス
    ir_hp = hp_alpha * (
        ir_hp + ir - ir_prev
    )

    red_hp = hp_alpha * (
        red_hp + red - red_prev
    )

    ir_prev = ir
    red_prev = red

    # ローパス
    ir_lp += lp_alpha * (
        ir_hp - ir_lp
    )

    red_lp += lp_alpha * (
        red_hp - red_lp
    )

    return ir_lp, red_lp

# =====================================
# FIFO読み出し
# =====================================

def read_fifo():
    global last_ir, last_red
    global sample_index, sample_count
    global overflow_max

    wr = read_reg(0x02) & 0x0F
    rd = read_reg(0x04) & 0x0F

    count = (wr - rd) & 0x0F

    ovf = read_reg(0x03) & 0x0F

    if ovf > overflow_max:
        overflow_max = ovf

    if count == 0:
        return

    data = i2c.readfrom_mem(
        ADDR, 0x05, count * 4
    )

    for n in range(count):
        p = n * 4

        ir = (
            (data[p] << 8)
            | data[p + 1]
        )

        red = (
            (data[p + 2] << 8)
            | data[p + 3]
        )

        last_ir = ir
        last_red = red

        # RED・IRのフィルタ処理
        fi, fr = filter_sample(ir, red)

        wave.append(fi)

        ir_filtered.append(fi)
        red_filtered.append(fr)

        ir_raw.append(ir)
        red_raw.append(red)

        if len(wave) > BUFFER_SIZE:
            wave.pop(0)
            ir_filtered.pop(0)
            red_filtered.pop(0)
            ir_raw.pop(0)
            red_raw.pop(0)

        sample_time = (
            sample_index * 1000
            / SAMPLE_RATE
        )

        if len(wave) >= 200:
            detect_beat(fi, sample_time)

        sample_index += 1
        sample_count += 1

# =====================================
# RとSpO2参考推定値
# =====================================

def calculate_ratio():
    global dc_ir, dc_red
    global ac_ir, ac_red
    global ratio_r, spo2_est

    if len(ir_filtered) < BUFFER_SIZE:
        return

    n = len(ir_filtered)

    # DC成分
    dc_ir = sum(ir_raw) / n
    dc_red = sum(red_raw) / n

    # フィルタ後のAC成分
    mean_ir = sum(ir_filtered) / n
    mean_red = sum(red_filtered) / n

    var_ir = 0
    var_red = 0

    for i in range(n):
        di = ir_filtered[i] - mean_ir
        dr = red_filtered[i] - mean_red

        var_ir += di * di
        var_red += dr * dr

    ac_ir = math.sqrt(var_ir / n)
    ac_red = math.sqrt(var_red / n)

    if (
        dc_ir > 0
        and dc_red > 0
        and ac_ir > 1
        and ac_red > 1
    ):
        ratio_r = (
            (ac_red / dc_red)
            / (ac_ir / dc_ir)
        )

        # 未校正の参考値
        spo2_est = (
            SPO2_A - SPO2_B * ratio_r
        )

    else:
        ratio_r = None
        spo2_est = None

# =====================================
# 画面描画
# =====================================

def draw_screen():
    LCD.fillScreen(BLACK)

    LCD.setTextColor(CYAN)
    LCD.setTextSize(2)
    LCD.setCursor(8, 5)
    LCD.print("HEART / SpO2 TEST")

    LCD.setTextColor(WHITE)
    LCD.setTextSize(2)
    LCD.setCursor(8, 35)

    if bpm > 0:
        LCD.print("BPM: {}".format(bpm))
    else:
        LCD.print("BPM: --")

    LCD.setTextSize(1)
    LCD.setCursor(8, 65)
    LCD.print(
        "SPS:{} OVF:{}".format(
            sps, overflow_max
        )
    )

    LCD.setCursor(8, 82)
    LCD.print(
        "IR:{} RED:{}".format(
            last_ir, last_red
        )
    )

    LCD.setTextColor(YELLOW)
    LCD.setTextSize(2)
    LCD.setCursor(8, 102)

    if spo2_est is None:
        LCD.print("SpO2*: --")
    else:
        LCD.print(
            "SpO2*: {:.1f}%".format(
                spo2_est
            )
        )

    LCD.setTextColor(WHITE)
    LCD.setTextSize(1)
    LCD.setCursor(8, 128)

    if ratio_r is None:
        LCD.print("R: --")
    else:
        LCD.print(
            "R:{:.3f} IR:{:.1f} RED:{:.1f}".format(
                ratio_r, ac_ir, ac_red
            )
        )

    if len(wave) < 2:
        return

    # 波形描画
    x0 = 10
    y0 = 150

    width = 300
    height = 75

    vmin = min(wave)
    vmax = max(wave)

    if vmax == vmin:
        vmax += 1

    for x in range(150):
        i1 = x * (len(wave) - 1) // 150
        i2 = (x + 1) * (len(wave) - 1) // 150

        y1 = int(
            y0 + height
            - (wave[i1] - vmin)
            / (vmax - vmin) * height
        )

        y2 = int(
            y0 + height
            - (wave[i2] - vmin)
            / (vmax - vmin) * height
        )

        LCD.drawLine(
            x0 + x * 2, y1,
            x0 + (x + 1) * 2, y2,
            GREEN
        )

# =====================================
# 測定開始
# =====================================

write_reg(0x06, 0x03)

print("Place finger on sensor")
print("Measuring...")

try:
    while True:
        M5.update()

        # FIFO読み出しを優先
        read_fifo()

        now = time.ticks_ms()

        # 1秒ごとの診断
        if time.ticks_diff(
            now, last_second
        ) >= 1000:

            elapsed = time.ticks_diff(
                now, last_second
            )

            sps = int(
                sample_count * 1000 / elapsed
            )

            sample_count = 0
            last_second = now

            if len(wave) >= 200:
                recent = wave[-200:]

                vmin = min(recent)
                vmax = max(recent)

                amp = vmax - vmin
                center = (vmax + vmin) / 2

                threshold_high = (
                    center + amp * 0.15
                )

                threshold_low = (
                    center - amp * 0.15
                )

        # R計算：3秒ごと
        if time.ticks_diff(
            now, last_ratio
        ) >= R_INTERVAL_MS:

            read_fifo()
            calculate_ratio()
            read_fifo()

            last_ratio = now

        # 心拍検出タイムアウト
        current_sample_time = (
            sample_index * 1000
            / SAMPLE_RATE
        )

        if last_beat_time is not None:
            if (
                current_sample_time
                - last_beat_time
                > NO_BEAT_TIMEOUT
            ):
                bpm = 0
                intervals = []
                last_beat_time = None

        # 画面更新
        if time.ticks_diff(
            now, last_draw
        ) >= DRAW_INTERVAL_MS:

            read_fifo()
            draw_screen()
            read_fifo()

            last_draw = now

        time.sleep_ms(5)

except KeyboardInterrupt:
    print("Stopped")

finally:
    write_reg(0x06, 0x80)
    print("Sensor stopped")
