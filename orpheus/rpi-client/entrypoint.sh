#!/bin/bash
# Entrypoint script for RPi client container
# Checks audio device availability before starting stream

set -e

AUDIO_DEVICE="${AUDIO_DEVICE:-hw:1,0}"

echo "Checking audio device: ${AUDIO_DEVICE}"

# Wait for audio device to be available
MAX_WAIT=30
WAIT_COUNT=0

while [ ! -e "/dev/snd/$(echo ${AUDIO_DEVICE} | cut -d: -f1)" ] && [ ${WAIT_COUNT} -lt ${MAX_WAIT} ]; do
    echo "Waiting for audio device... (${WAIT_COUNT}/${MAX_WAIT})"
    sleep 1
    WAIT_COUNT=$((WAIT_COUNT + 1))
done

if [ ! -e "/dev/snd/$(echo ${AUDIO_DEVICE} | cut -d: -f1)" ]; then
    echo "ERROR: Audio device ${AUDIO_DEVICE} not found!"
    echo "Available audio devices:"
    aplay -l || true
    exit 1
fi

echo "Audio device found. Starting stream..."
exec ./stream.sh
