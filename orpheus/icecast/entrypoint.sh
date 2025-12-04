#!/bin/bash
# Icecast entrypoint script
# Substitutes environment variables in configuration

set -e

# Substitute environment variables in config template
envsubst < /etc/icecast2/icecast.xml.template > /etc/icecast2/icecast.xml

# Start Icecast
exec icecast2 -c /etc/icecast2/icecast.xml
