#!/bin/sh
ID=$4
DIR="$(dirname "$0")"

if [ -z "$ID" ]; then
    echo "Usage: $0 <screen_id>"
    /usr/sbin/eips 10 30 "Error: Missing ID"
    exit 1
fi

echo -n "$ID" > "$DIR/../config/screen_id"

# Confirm and Restart
/usr/sbin/eips 10 30 "Set Screen ID to $ID"
/usr/sbin/eips 10 32 "Restarting Loop..."

# Kill existing loop (if running) and restart it in background
pkill -f "display_loop.sh"
sleep 1
"$DIR/display_loop.sh" &
