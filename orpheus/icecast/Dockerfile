# Icecast Streaming Server
# HTTP streaming server for audio distribution

FROM debian:bullseye-slim

RUN apt-get update && apt-get install -y \
    icecast2 \
    gettext-base \
    && rm -rf /var/lib/apt/lists/*

# Create directories
RUN mkdir -p /var/log/icecast2 /var/run/icecast2

# Copy configuration template and startup script
COPY icecast.xml.template /etc/icecast2/icecast.xml.template
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Expose Icecast port
EXPOSE 8000

# Run Icecast with environment variable substitution
ENTRYPOINT ["/entrypoint.sh"]
