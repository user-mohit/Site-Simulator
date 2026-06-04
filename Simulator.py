import json
import os
import shutil
import subprocess
import time

import paho.mqtt.client as mqtt

# ==========================================
# Configuration
# ==========================================
MQTT_BROKER = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC = "Operation"

ROOT_PATH = r"C:\WheelMAP"
SOURCE_FOLDER = r"D:\WPS\Simulation\Event_1"

SIMULATOR_EXE = r"D:\Mohit\WPMS_Code\AEI\dist\aei_arrival_simulator.exe"
DUMP_FOLDER = r"D:\Mohit\WPMS_Code\AEI\dump"

WAIT_TIMEOUT_SECONDS = 30

# ==========================================
# MQTT
# ==========================================
client = mqtt.Client()
client.connect(MQTT_BROKER, MQTT_PORT, 60)
client.loop_start()


def send_command(payload):
    message = json.dumps(payload)
    client.publish(MQTT_TOPIC, message)
    print(f"Sent: {message}")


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
    """
    Copy only folders from source_folder
    to timestamp folder.
    """
    for item in os.listdir(source_folder):
        src = os.path.join(source_folder, item)

        if os.path.isdir(src):
            dst = os.path.join(destination_folder, item)

            shutil.copytree(
                src,
                dst,
                dirs_exist_ok=True
            )

            print(f"Copied folder: {item}")


def copy_txt_to_dump(source_folder, dump_folder):
    """
    Copy txt file from source folder
    to dump folder.
    """
    copied_file = None

    for item in os.listdir(source_folder):
        if item.lower().endswith(".txt"):

            src = os.path.join(source_folder, item)
            dst = os.path.join(dump_folder, item)

            shutil.copy2(src, dst)

            copied_file = dst

            print(f"Copied txt file: {dst}")
            break

    return copied_file


# ==========================================
# Record current newest folder
# ==========================================
folder_before_init = get_latest_timestamp_folder(ROOT_PATH)

# ==========================================
# Send INIT
# ==========================================
send_command({
    "Operation": "INIT",
    "Data": {}
})

# ==========================================
# Start Simulator
# ==========================================
print("Starting AEI simulator...")

simulator = subprocess.Popen(
    [SIMULATOR_EXE],
    stdin=subprocess.PIPE,
    text=True
)

# ==========================================
# Wait for new timestamp folder
# ==========================================
print("Waiting for C++ application to create folder...")

new_folder = None
start_time = time.time()

while time.time() - start_time < WAIT_TIMEOUT_SECONDS:

    latest_folder = get_latest_timestamp_folder(ROOT_PATH)

    if latest_folder and latest_folder != folder_before_init:
        new_folder = latest_folder
        break

    time.sleep(1)

if not new_folder:
    raise TimeoutError(
        f"No new folder detected within "
        f"{WAIT_TIMEOUT_SECONDS} seconds."
    )

print(f"Detected new folder: {new_folder}")

# ==========================================
# Copy 4 folders to timestamp folder
# ==========================================
copy_folders_to_timestamp(
    SOURCE_FOLDER,
    new_folder
)

# ==========================================
# Copy txt to dump folder
# ==========================================
copied_txt = copy_txt_to_dump(
    SOURCE_FOLDER,
    DUMP_FOLDER
)

# ==========================================
# Send YES to simulator
# ==========================================
print("Sending YES to simulator...")

if simulator.stdin:
    simulator.stdin.write("yes\n")
    simulator.stdin.flush()
    
    time.sleep(2)

    simulator.stdin.write("exit\n")
    simulator.stdin.flush()

# ==========================================
# Wait 10 seconds
# ==========================================
time.sleep(10)

# ==========================================
# Delete txt from dump
# ==========================================
if copied_txt and os.path.exists(copied_txt):
    os.remove(copied_txt)
    print(f"Deleted: {copied_txt}")

# ==========================================
# Send LOGSTART
# ==========================================
send_command({
    "Operation": "LOGSTART"
})

print("Logging started...")

time.sleep(10)

# ==========================================
# Send LOGSTOP
# ==========================================
send_command({
    "Operation": "LOGSTOP"
})

print("Logging stopped.")

# ==========================================
# Cleanup
# ==========================================
client.loop_stop()
client.disconnect()