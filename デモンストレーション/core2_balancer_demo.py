# M5Stack Core2 + M5GO Bottom2 + Roller485 Lite x2
# UIFlow2 MicroPython: simple PD balancing demo
# Based on main_backup_261127.py; position hold and CSV removed.
import M5, time, math, gc
from machine import I2C, Pin
from unit import Roller485Unit

KP = 50.0
KD = 1.7
TAU = 0.5
PERIOD_US = 10000                 # 100 Hz
MAX_CURRENT = 200                 # same as source program
START_MIN, START_MAX = 4.5, 8.0
RELEASE_ANGLE = 4.5
STOP_ANGLE = 8.0
SAFETY_ANGLE = 10.0
RISE_LIMIT_MS = 1000
STILL_MS, STILL_GYRO, STILL_SPAN = 400, 2.0, 0.5
CYAN, YELLOW, GREEN, BLUE, RED, WHITE = (0x00FFFF, 0xFFFF00, 0x00FF00, 0x0000FF, 0xFF0000, 0xFFFFFF)
motor1 = None
motor2 = None

def display(color):
    M5.Lcd.fillScreen(color)

def stop_motors():
    for m in (motor1, motor2):
        if m is not None:
            try:
                m.set_motor_max_current(0)
            except Exception as e:
                print('Current stop:', repr(e))
    for m in (motor1, motor2):
        if m is not None:
            try:
                m.set_motor_output_state(0)
            except Exception as e:
                print('Output stop:', repr(e))

def initialize_motors():
    global motor1, motor2
    i2c = I2C(0, scl=Pin(33), sda=Pin(32), freq=100000)
    devices = i2c.scan()
    print('I2C:', devices)
    if 0x64 not in devices or 0x65 not in devices:
        raise RuntimeError('Motor not found: 0x64 / 0x65')
    motor1 = Roller485Unit(i2c, address=0x64, mode=Roller485Unit.I2C_MODE)
    motor2 = Roller485Unit(i2c, address=0x65, mode=Roller485Unit.I2C_MODE)
    for m in (motor1, motor2):
        m.set_motor_output_state(0)
        m.set_motor_mode(3)
        m.set_motor_max_current(0)

def wait_a_press():
    # Wait for a new press and release, preventing the same press from re-triggering.
    while True:
        M5.update()
        if M5.BtnA.wasPressed():
            break
        time.sleep_ms(20)
    while True:
        M5.update()
        if not M5.BtnA.isPressed():
            break
        time.sleep_ms(10)
    time.sleep_ms(120)
    M5.update()

def calibrate():
    display(YELLOW)
    total_angle = 0.0
    total_gyro = 0.0
    for _ in range(200):
        ax, ay, az = M5.Imu.getAccel()
        gx, gy, gz = M5.Imu.getGyro()
        total_angle += math.degrees(math.atan2(ay, az))
        total_gyro += gx
        time.sleep_ms(10)
    offsets = (total_angle / 200.0, total_gyro / 200.0)
    print('Offsets:', offsets)
    return offsets

def check_bumper(angle_offset, gyro_bias):
    angles = []
    max_gyro = 0.0
    start = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), start) < STILL_MS:
        ax, ay, az = M5.Imu.getAccel()
        gx, gy, gz = M5.Imu.getGyro()
        angles.append(math.degrees(math.atan2(ay, az)) - angle_offset)
        max_gyro = max(max_gyro, abs(gx - gyro_bias))
        time.sleep_ms(10)
    theta = sum(angles) / len(angles)
    still = max_gyro <= STILL_GYRO and (max(angles) - min(angles)) <= STILL_SPAN
    print('Bumper angle:', round(theta, 2), 'still:', still)
    return still and START_MIN <= abs(theta) <= START_MAX

def clip(value, limit):
    return max(-limit, min(limit, value))

def balance(angle_offset, gyro_bias):
    # A press to stop; angle and timing safety stops retained from source.
    ax, ay, az = M5.Imu.getAccel()
    angle = math.degrees(math.atan2(ay, az))
    released = False
    reason = 'Unknown'
    gc.collect()
    gc.disable()
    try:
        motor1.set_motor_max_current(0)
        motor2.set_motor_max_current(0)
        motor1.set_motor_output_state(1)
        motor2.set_motor_output_state(1)
        display(GREEN)
        start_us = time.ticks_us()
        last_us = start_us
        next_us = time.ticks_add(start_us, PERIOD_US)
        while True:
            while time.ticks_diff(next_us, time.ticks_us()) > 0:
                pass
            now = time.ticks_us()
            dt_us = time.ticks_diff(now, last_us)
            last_us = now
            if dt_us <= 0 or dt_us > 20000:
                reason = 'Cycle timeout'
                break
            M5.update()
            if M5.BtnA.wasPressed():
                reason = 'Button A stop'
                break
            ax, ay, az = M5.Imu.getAccel()
            gx, gy, gz = M5.Imu.getGyro()
            gx -= gyro_bias
            dt = dt_us / 1000000.0
            accel_angle = math.degrees(math.atan2(ay, az))
            alpha = TAU / (TAU + dt)
            angle = alpha * (angle + gx * dt) + (1 - alpha) * accel_angle
            theta = angle - angle_offset
            elapsed_us = time.ticks_diff(now, start_us)
            if abs(theta) >= SAFETY_ANGLE:
                reason = 'Angle safety limit'
                break
            if not released and abs(theta) <= RELEASE_ANGLE:
                released = True
            if released and abs(theta) >= STOP_ANGLE:
                reason = 'Fall'
                break
            if not released and elapsed_us >= RISE_LIMIT_MS * 1000:
                reason = 'Rise failure'
                break
            # Original motor directions and PD law; no position feedback.
            u = -KP * theta - KD * gx
            current = int(clip(u, MAX_CURRENT))
            motor1.set_motor_max_current(current)
            motor2.set_motor_max_current(-current)
            next_us = time.ticks_add(next_us, PERIOD_US)
    finally:
        stop_motors()
        gc.enable()
    return reason

def run():
    M5.begin()
    display(CYAN)
    
    # Roller485 Lite‚Ì‹N“®‚ð‘Ò‚Â
    time.sleep_ms(2000)
    
    initialize_motors()
    print('Keep Core2 horizontal. Press A to calibrate.')
    wait_a_press()
    angle_offset, gyro_bias = calibrate()
    print('Calibration complete. Place on bumper (5-8 deg).')
    while True:
        stop_motors()
        display(BLUE)
        print('READY: bumper posture, then press A to START')
        wait_a_press()
        if not check_bumper(angle_offset, gyro_bias):
            display(YELLOW)
            print('Start rejected: place stationary at 5-8 deg.')
            time.sleep_ms(700)
            continue
        reason = balance(angle_offset, gyro_bias)
        print('STOP:', reason)
        display(WHITE if reason == 'Button A stop' else RED)
        # Require a fresh A press before another start; never auto-restart.
        time.sleep_ms(400)

try:
    run()
except BaseException as e:
    print('Stopped:', repr(e))
    try:
        display(RED)
    except Exception:
        pass
finally:
    stop_motors()
    gc.enable()
