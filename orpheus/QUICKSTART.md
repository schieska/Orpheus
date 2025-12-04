# Quick Start Guide

## Prerequisites Checklist

- [ ] Docker and Docker Compose installed
- [ ] ACRCloud account and API credentials
- [ ] Spotify Developer account and app credentials
- [ ] Raspberry Pi with USB audio device (for streaming)

## Step-by-Step Setup

### 1. Configure Environment

```bash
cd orpheus
cp .env.example .env
nano .env  # Edit with your credentials
```

**Required values:**
- `SERVER_HOST`: IP address of your server
- `ICECAST_SOURCE_PASSWORD`: Secure password for streaming
- `ICECAST_ADMIN_PASSWORD`: Admin password for Icecast
- `ACR_KEY` and `ACR_SECRET`: From ACRCloud dashboard
- `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `SPOTIFY_REFRESH_TOKEN`: From Spotify Developer dashboard

### 2. Get Spotify Refresh Token

**Option A: Using Python script**

```python
import spotipy
from spotipy.oauth2 import SpotifyOAuth

sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
    client_id="YOUR_CLIENT_ID",
    client_secret="YOUR_CLIENT_SECRET",
    redirect_uri="http://localhost:8080/callback",
    scope="user-read-private"
))

# This will open browser for authentication
# After auth, refresh token will be in ~/.cache/.spotify_cache
```

**Option B: Manual OAuth flow**

1. Visit: `https://accounts.spotify.com/authorize?client_id=YOUR_CLIENT_ID&response_type=code&redirect_uri=http://localhost:8080/callback&scope=user-read-private`
2. Authorize and copy the `code` from redirect URL
3. Exchange code for refresh token using Spotify API

### 3. Start Server Services

```bash
# Start Icecast, Database, Recognizer, and Spotify Fingerprinter
docker-compose up -d icecast database recognizer spotify-fingerprinter

# Check logs
docker logs -f orpheus-recognizer
```

### 4. Configure Raspberry Pi Audio

On your Raspberry Pi:

```bash
# List audio devices
aplay -l

# Note the device (e.g., hw:1,0)
# Update AUDIO_DEVICE in .env file
```

### 5. Start RPi Client

On Raspberry Pi:

```bash
# Copy .env file to RPi
# Update SERVER_HOST to point to your server

docker-compose up -d rpi-client

# Check logs
docker logs -f orpheus-rpi-client
```

### 6. Verify Stream

- **Stream URL**: `http://SERVER_HOST:8000/lp.ogg`
- **Test in browser**: Open the URL in VLC or Music Assistant
- **Check metadata**: Should update automatically when tracks are recognized

## Testing Recognition

1. Play a vinyl record
2. Check recognizer logs: `docker logs -f orpheus-recognizer`
3. First recognition will use ACRCloud
4. Subsequent plays of the same track should match locally
5. Album will be queued for fingerprinting automatically

## Troubleshooting

### RPi Client won't start
- Check audio device: `aplay -l`
- Verify SERVER_HOST is reachable: `ping SERVER_HOST`
- Check Icecast is running: `curl http://SERVER_HOST:8000`

### No recognition happening
- Check ACRCloud credentials
- Verify stream is active: `curl http://SERVER_HOST:8000/lp.ogg`
- Check recognizer logs for errors

### Spotify fingerprinting not working
- Verify Spotify credentials
- Check refresh token is valid
- Some tracks don't have preview URLs (will be skipped)

## Next Steps

- Monitor logs to see recognition in action
- Check database: `docker exec -it orpheus-database psql -U orpheus -d orpheus`
- View fingerprint jobs: `SELECT * FROM fingerprint_jobs;`
- View recognized tracks: `SELECT * FROM tracks LIMIT 10;`
