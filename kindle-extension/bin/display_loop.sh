#!/bin/sh

# CONFIGURATION
# ----------------------
# CHANGE THIS TO YOUR CONTROLLER IP
CONTROLLER_IP="192.168.0.233"
CONTROLLER_PORT="5005"

# Files
DIR="$(cd "$(dirname "$0")" && pwd)"
ID_FILE="$DIR/../config/screen_id"
IMAGE_PATH="/tmp/current_image.png"
LAST_HASH=""

# Helper: Wait for network reachability
wait_for_controller() {
    # Print to screen so we know we are waiting
    /usr/sbin/eips 0 0
    /usr/sbin/eips 2 2 "Connecting to..."
    /usr/sbin/eips 2 3 "$CONTROLLER_IP:$CONTROLLER_PORT"
    
    # Loop continuously until success
    while true; do
        # Try to fetch status
        # We capture the exit code ($?) of curl to diagnose issues
        curl -s --connect-timeout 2 "http://$CONTROLLER_IP:$CONTROLLER_PORT/api/status?id=$SCREEN_ID" > /dev/null
        ERR=$?
        
        if [ $ERR -eq 0 ]; then
            /usr/sbin/eips 2 4 "Connected!          "
            /usr/sbin/eips 2 5 "                    "
            break
        else
            /usr/sbin/eips 2 4 "Error Code: $ERR      "
            if [ $ERR -eq 7 ]; then
                /usr/sbin/eips 2 5 "Refused (Check Port)"
            elif [ $ERR -eq 28 ]; then
                /usr/sbin/eips 2 5 "Timeout (Firewall?) "
            elif [ $ERR -eq 6 ]; then
                 /usr/sbin/eips 2 5 "Bad Hostname/DNS    "
            else
                 /usr/sbin/eips 2 5 "Check IP / Wifi     "
            fi
        fi
        sleep 2
    done
}

# 1. Get Screen ID
if [ -f "$ID_FILE" ]; then
    SCREEN_ID=$(cat "$ID_FILE" | tr -d '[:space:]')
else
    # Default to 0 if not set
    SCREEN_ID="0"
fi

# 2. Prevent sleep (Keep screen active)
lipc-set-prop com.lab126.powerd preventScreenSaver 1

# 3. Startup Check
/usr/sbin/eips 0 0
/usr/sbin/eips 10 10 "Screen ID: $SCREEN_ID"
wait_for_controller

# 4. Main Loop
while true; do
    # Check Status (returns JSON with hash)
    # Timeout 3s to avoid hanging
    STATUS_JSON=$(curl -s --connect-timeout 3 "http://$CONTROLLER_IP:$CONTROLLER_PORT/api/status?id=$SCREEN_ID")
    CURL_EXIT=$?
    
    if [ $CURL_EXIT -ne 0 ]; then
         # Connection lost? Go back to wait loop
         wait_for_controller
         continue
    fi
    
    if [ -n "$STATUS_JSON" ]; then
        # Check if hash changed
        CURRENT_HASH=$(echo "$STATUS_JSON" | grep -o '"hash":[[:space:]]*"[^"]*"' | awk -F'"' '{print $4}')
        
        if [ "$CURRENT_HASH" != "$LAST_HASH" ] && [ -n "$CURRENT_HASH" ]; then
            
            # Download Image
            curl -s -o "$IMAGE_PATH" "http://$CONTROLLER_IP:$CONTROLLER_PORT/api/render?id=$SCREEN_ID"
            
            # Verify download success (size > 0)
            if [ -s "$IMAGE_PATH" ]; then
                # Display (-f full refresh, -g graphic)
                /usr/sbin/eips -f -g "$IMAGE_PATH"
                LAST_HASH="$CURRENT_HASH"
            fi
        fi
    fi
    
    sleep 2
done
