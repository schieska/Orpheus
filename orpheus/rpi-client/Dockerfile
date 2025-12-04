# Raspberry Pi Audio Streamer
# ARM-compatible image for streaming USB audio to Icecast

FROM arm32v7/debian:bullseye-slim

RUN apt-get update && apt-get install -y \
    ffmpeg \
    alsa-utils \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY stream.sh entrypoint.sh ./
RUN chmod +x stream.sh entrypoint.sh

ENTRYPOINT ["./entrypoint.sh"]
