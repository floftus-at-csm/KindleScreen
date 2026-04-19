# Pro Mode Guide (No KUAL required)

Since your Kindles are having certificate issues with KUAL, we will use the **Search Bar** to activate SSH, and then configure the script to run automatically on boot.

## 1. Prepare the Script
1.  Open `solution/kindle-extension/bin/display_loop.sh` on your computer.
2.  **CRITICAL:** Update `CONTROLLER_IP` to your computer's IP address.
3.  Also ensure you have set the Screen ID file locally if you want to copy it over pre-configured:
    *   Create a file `solution/kindle-extension/config/screen_id` with just the number `0`, `1`, or `2` inside it.

## 2. Activate USBNet (SSH)
Since KUAL is broken, use the Search Bar command shortcut (Kindle 4 Non-Touch):
1.  Disconnect USB.
2.  Press the **Keyboard** buttom to open the search bar.
3.  Type `;debugOn` and press Enter. (Nothing visible happens)
4.  Open search again.
5.  Type `;un` and press Enter. (USB Network mode toggled)
6.  Connect USB cable.

Result: The Kindle will NOT show up as a drive. It will show up as a new Network Interface on your computer (Look in System Preferences > Network).

## 3. SSH Connection
1.  Configure your computer's new Network Interface (USB Ethernet / RNDIS):
    *   IP Address: `192.168.15.201`
    *   Subnet Mask: `255.255.255.0`
    *   Router: `192.168.15.244`
2.  Open Terminal and connect:
    ```bash
    ssh root@192.168.15.244
    ```
    *   *If asked for a password try: (empty), `mario`, `fiona`*

## 4. Install & Test
1.  **Copy Files (using SCP):**
    Open a new terminal window on your computer (keep the SSH one open):
    ```bash
    # Run this from your project root
    scp -O -r solution/kindle-extension root@192.168.15.244:/mnt/us/extensions/
    ```
2.  **Test Run:**
    Back in your SSH window:
    ```bash
    /mnt/us/extensions/kindle-extension/bin/display_loop.sh
    ```
    *   You should see "Waiting for Controller..." on the Kindle screen.
    *   *Ctrl+C to stop.*

## 5. Enable Auto-Start
To make this run whenever the Kindle turns on (bypassing KUAL forever):

1.  **Unlock the filesystem (Make it writable):**
    ```bash
    mntroot rw
    ```

2.  **Create a startup script in init.d:**
    Paste these commands into your SSH terminal:
    ```bash
    # Create the service script
    echo '#!/bin/sh' > /etc/init.d/kindle_art
    echo '/mnt/us/extensions/kindle-extension/bin/display_loop.sh &' >> /etc/init.d/kindle_art
    
    # Make it executable
    chmod +x /etc/init.d/kindle_art
    
    # Link it to Start on Boot (Runlevel 5 is standard for Kindle GUI)
    ln -s /etc/init.d/kindle_art /etc/rc5.d/S99kindle_art
    ```

3.  **Lock filesystem and Reboot:**
    ```bash
    mntroot ro
    reboot
    ```

## 6. Operation (Finalizing)
**Crucial Step:** Once the script is installed, you must turn OFF USB Network so the Kindle uses WiFi normally again.

1.  **Toggle USB Network OFF:**
    *   Disconnect USB cable.
    *   Open Search Bar, type `;un`, press Enter.
    *   Test: Connect USB cable. It should mount as a **Disk Drive** now.
2.  **Use It:**
    *   Reboot the Kindle.
    *   Ensure WiFi is connected in the settings.
    *   The script (running in background) will detect the network and switch the screen to your image automatically.

## Troubleshooting
*   **To disable:** SSH in again (use `;un` trick if needed) and remove the line from `/etc/rc.local`.
*   **Id Change:** To change ID, SSH in and run: `echo "1" > /mnt/us/extensions/kindle-extension/config/screen_id`
