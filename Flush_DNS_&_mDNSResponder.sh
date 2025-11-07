#!/bin/bash
sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder
read -p "Press enter to close..."
