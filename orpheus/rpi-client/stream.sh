#!/bin/bash
# Stream audio from USB device to Icecast using ffmpeg
# Auto-reconnects on failure

set -e

AUDIO_DEVICE="${AUDIO_DEVICE:-hw:1,0}"
AUDIO_SAMPLE_RATE="${AUDIO_SAMPLE_RATE:-44100}"
AUDIO_CHANNELS="${AUDIO_CHANNELS:-2}"
SERVER_HOST="${SERVER_HOST:-localhost}"
ICECAST_PORT="${ICECAST_PORT:-8000}"
ICECAST_MOUNT="${ICECAST_MOUNT:-/lp.ogg}"
ICECAST_SOURCE_PASSWORD="${ICECAST_SOURCE_PASSWORD}"

ICECAST_URL="icecast://source:${ICECAST_SOURCE_PASSWORD}@${SERVER_HOST}:${ICECAST_PORT}${ICECAST_MOUNT}"

echo "Starting audio stream..."
echo "Device: ${AUDIO_DEVICE}"
echo "Target: ${ICECAST_URL}"

# Function to stream with auto-reconnect
stream_audio() {
    ffmpeg -f alsa \
        -i "${AUDIO_DEVICE}" \
        -ar "${AUDIO_SAMPLE_RATE}" \
        -ac "${AUDIO_CHANNELS}" \
        -f ogg \
        -acodec libopus \
        -b:a 128k \
        -content_type application/ogg \
        "${ICECAST_URL}" \
        -reconnect 1 \
        -reconnect_at_eof 1 \
        -reconnect_streamed 1 \
        -reconnect_delay_max 2 \
        -loglevel info
}

# Retry loop with exponential backoff
RETRY_DELAY=5
MAX_RETRY_DELAY=60

while true; do
    echo "[$(date)] Starting stream attempt..."
    
    if stream_audio; then
        echo "[$(date)] Stream ended normally"
    else
        EXIT_CODE=$?
        echo "[$(date)] Stream failed with exit code ${EXIT_CODE}"
    fi
    
    echo "[$(date)] Waiting ${RETRY_DELAY} seconds before retry..."
    sleep "${RETRY_DELAY}"
    
    # Exponential backoff with max limit
    RETRY_DELAY=$((RETRY_DELAY * 2))
    if [ "${RETRY_DELAY}" -gt "${MAX_RETRY_DELAY}" ]; then
        RETRY_DELAY=${MAX_RETRY_DELAY}
    fi
done
