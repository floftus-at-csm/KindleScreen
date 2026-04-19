# Kindle Art Installation Project

This solution provides a central controller to manage images displayed on multiple Jailbroken Kindle 4th Gen devices.

## Structure

*   `controller/`: The server software (runs on Laptop/Raspberry Pi).
*   `kindle-extension/`: The client software (runs on Kindle).

## Setup

### 1. Controller (Laptop/Pi)

1.  Ensure you have Python 3 installed.
2.  Install requirements (Updated):
    ```bash
    pip install flask requests Pillow
    ```
3.  Run the server:
    ```bash
    python solution/controller/server.py
    ```
4.  Access the web interface at `http://localhost:5000` (or your IP address).

### 2. Kindle Client

1.  Find the IP address of your Controller (Laptop/Pi).
2.  Edit `solution/kindle-extension/bin/display_loop.sh` and update `CONTROLLER_IP`:
    ```bash
    CONTROLLER_IP="192.168.1.XXX"
    ```
3.  Connect your Kindle to your computer via USB.
4.  Copy the `solution/kindle-extension` folder into the `extensions` folder on the Kindle USB drive.
    *   Resulting path: `/mnt/us/extensions/kindle-extension/`
5.  Eject the Kindle.

### 3. Configuring Screens

For the multi-screen image splitting to work, each Kindle needs to know its position (Screen ID).

1.  Open **KUAL** on the Kindle.
2.  Go to **Kindle Art Installation**.
3.  Select **Set Screen ID X** corresponding to the physical position:
    *   Screen ID 0 = Left (Pixels 0-600 of source image)
    *   Screen ID 1 = Middle (Pixels 600-1200)
    *   Screen ID 2 = Right (Pixels 1200-1800)
4.  Select **Start Display Loop**.

### 4. Creating & Uploading Content

#### Static Images
*   Create a large image with width = `600 * Number_Of_Kindles` and height = `800`.
*   Example for 3 Kindles: **1800x800**.
*   Upload this via the Web Interface.
*   Click it to play. The server will split it automatically across the screens.

#### Animations (Folders)
1.  Create a sequence of large images (e.g., `frame001.png`, `frame002.png`...).
2.  In the Web Interface:
    *   Create a "Folder" (e.g., `scene_1`).
    *   Use the `+` button on the folder card to upload your frame images into it.
3.  Click the Folder name to play. You will be asked for a **Frame Duration** (in seconds).
    *   The system will loop through the images in the folder, syncing all Kindles to the same frame.

## Notes

*   **Pillow Library:** The server now uses the `Pillow` library to perform real-time image cropping.
*   **Sync:** Using a folder for animation guarantees all screens switch frames at roughly the same time because the server calculates the frame based on the current timestamp.
