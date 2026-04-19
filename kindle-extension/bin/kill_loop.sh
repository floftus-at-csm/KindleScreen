#!/bin/sh
pkill -f "display_loop.sh"
/usr/sbin/eips -c
/usr/sbin/eips 10 10 "Display Loop Stopped"
lipc-set-prop com.lab126.powerd preventScreenSaver 0
