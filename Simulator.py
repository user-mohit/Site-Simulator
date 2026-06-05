import json
import os
import shutil
import subprocess
import time
import logging
from logging.handlers import RotatingFileHandler

import paho.mqtt.client as mqtt

# ==========================================
# Configuration
# ==========================================
MQTT_BROKER = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC = "Operation"

ROOT_PATH = r"C:\WheelMAP"

EVENTS_ROOT = r"D:\WPS\Simulation"
EVENT_INTERVAL_SECONDS = 45 * 60  # 45 minutes

SIMULATOR_EXE = r"D:\Mohit\WPMS_Code\AEI\dist\aei_arrival_simulator.exe"
DUMP_FOLDER = r"D:\Mohit\WPMS_Code\AEI\dump"

WAIT_TIMEOUT_SECONDS = 30

LOG_FILE = r"stress_test.log"


# ==========================================
# Logging Setup
# ==========================================
logger = logging.getLogger("StressTest")
logger.setLevel(logging.INFO)

formatter = logging.Formatter(
    "%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

file_handler = RotatingFileHandler(
    LOG_FILE,
    maxBytes=10 * 1024 * 1024,
    backupCount=5
)
file_handler.setFormatter(formatter)

console_handler = logging.StreamHandler()
console_handler.setFormatter(formatter)

logger.addHandler(file_handler)
logger.addHandler(console_handler)


# ==========================================
# MQTT
# ==========================================
client = mqtt.Client()
client.connect(MQTT_BROKER, MQTT_PORT, 60)
client.loop_start()


def send_command(payload):
    message = json.dumps(payload)
    client.publish(MQTT_TOPIC, message)
    logger.info(f"Sent MQTT: {message}")


# ==========================================
# Folder utilities
# ==========================================
def get_latest_timestamp_folder(root_path):
    candidates = []

    for year in os.listdir(root_path):
        year_path = os.path.join(root_path, year)

        if not os.path.isdir(year_path):
            continue

        for month in os.listdir(year_path):
            month_path = os.path.join(year_path, month)

            if not os.path.isdir(month_path):
                continue

            for day in os.listdir(month_path):
                day_path = os.path.join(month_path, day)

                if not os.path.isdir(day_path):
                    continue

                for timestamp in os.listdir(day_path):
                    timestamp_path = os.path.join(day_path, timestamp)

                    if os.path.isdir(timestamp_path):
                        candidates.append(timestamp_path)

    if not candidates:
        return None

    return max(candidates, key=os.path.getctime)


def copy_folders_to_timestamp(source_folder, destination_folder):
    for item in os.listdir(source_folder):
        src = os.path.join(source_folder, item)

        if os.path.isdir(src):
            dst = os.path.join(destination_folder, item)

            shutil.copytree(dst=dst, src=src, dirs_exist_ok=True)
            logger.info(f"Copied folder: {item}")


def copy_txt_to_dump(source_folder, dump_folder):
    copied_file = None

    for item in os.listdir(source_folder):
        if item.lower().endswith(".txt"):

            src = os.path.join(source_folder, item)
            dst = os.path.join(dump_folder, item)

            shutil.copy2(src, dst)
            copied_file = dst

            logger.info(f"Copied TXT: {dst}")
            break

    return copied_file


def get_event_folders(events_root):
    folders = []

    for item in sorted(os.listdir(events_root)):
        path = os.path.join(events_root, item)

        if os.path.isdir(path):
            folders.append(path)

    return folders


# ==========================================
# Core Event Execution
# ==========================================
def run_event(source_folder):

    logger.info("=" * 80)
    logger.info(f"Starting Event: {source_folder}")
    logger.info("=" * 80)

    folder_before_init = get_latest_timestamp_folder(ROOT_PATH)

    # INIT
    send_command({
        "Operation": "INIT",
        "Data": {}
    })

    logger.info("Starting simulator...")

    simulator = subprocess.Popen(
        [SIMULATOR_EXE],
        stdin=subprocess.PIPE,
        text=True
    )

    # Wait for folder creation
    logger.info("Waiting for folder creation...")

    new_folder = None
    start_time = time.time()

    while time.time() - start_time < WAIT_TIMEOUT_SECONDS:

        latest = get_latest_timestamp_folder(ROOT_PATH)

        if latest and latest != folder_before_init:
            new_folder = latest
            break

        time.sleep(1)

    if not new_folder:
        raise TimeoutError("No new timestamp folder detected")

    logger.info(f"Detected folder: {new_folder}")

    # Copy event data
    copy_folders_to_timestamp(source_folder, new_folder)
    copied_txt = copy_txt_to_dump(source_folder, DUMP_FOLDER)

    # Simulator interaction
    logger.info("Sending YES to simulator...")

    if simulator.stdin:
        simulator.stdin.write("yes\n")
        simulator.stdin.flush()

        time.sleep(2)

        simulator.stdin.write("exit\n")
        simulator.stdin.flush()

    time.sleep(10)

    if copied_txt and os.path.exists(copied_txt):
        os.remove(copied_txt)
        logger.info(f"Deleted: {copied_txt}")

    # Logging
    send_command({"Operation": "LOGSTART"})
    logger.info("LOGSTART sent")

    time.sleep(10)

    send_command({"Operation": "LOGSTOP"})
    logger.info("LOGSTOP sent")

    try:
        simulator.wait(timeout=30)
    except subprocess.TimeoutExpired:
        logger.warning("Simulator timeout, killing process")
        simulator.kill()

    logger.info(f"Completed Event: {source_folder}")


# ==========================================
# Main Loop
# ==========================================
try:
    logger.info("========================================")
    logger.info("STRESS TEST STARTED")
    logger.info("========================================")
    logger.info(f"Event interval: {EVENT_INTERVAL_SECONDS/60:.0f} minutes")

    while True:

        event_folders = get_event_folders(EVENTS_ROOT)

        if not event_folders:
            logger.warning("No event folders found")
            time.sleep(60)
            continue
        for idx, event_folder in enumerate(event_folders, start=1):

            try:
                run_event(event_folder)

            except Exception as e:
                logger.error(f"Event failed: {event_folder}")
                logger.exception(e)

            # Event 4 gets 25 min, all others get 45 min
            wait_time = 25 * 60 if idx == 4 else 45 * 60

            logger.info(
                f"Waiting {wait_time / 60:.0f} minutes..."
            )

            time.sleep(wait_time)

        logger.info("Completed full cycle, restarting...")

except KeyboardInterrupt:
    logger.info("Stopped by user (KeyboardInterrupt)")

finally:
    client.loop_stop()
    client.disconnect()
    logger.info("MQTT disconnected")