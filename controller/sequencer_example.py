import requests
import time
import sys

# Configuration
CONTROLLER_URL = "http://localhost:5000"
SEQUENCE = [
    {"image": "image1.png", "duration": 5},
    {"image": "image2.png", "duration": 5},
    {"image": "image3.png", "duration": 5},
]

def play_sequence():
    print("Starting sequence...")
    while True:
        for item in SEQUENCE:
            image = item["image"]
            duration = item["duration"]
            
            print(f"Switching to {image}")
            try:
                requests.post(f"{CONTROLLER_URL}/api/set", json={"image": image})
            except requests.exceptions.ConnectionError:
                print("Could not connect to controller. Is it running?")
            
            time.sleep(duration)

if __name__ == "__main__":
    play_sequence()
