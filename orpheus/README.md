# Orpheus – Vinyl Streaming + Self-Learning Music Recognition System

A multi-service system that streams vinyl audio from a Raspberry Pi, recognizes tracks using local fingerprint matching with ACRCloud fallback, and automatically fingerprints entire Spotify albums for offline recognition.

## System Architecture

```
Raspberry Pi → Icecast → Recognizer → Local DB / ACRCloud
                              ↓
                    Spotify Fingerprinter
                              ↓
                    Album Fingerprinting Queue
```

## Services

1. **rpi-client**: Raspberry Pi audio streamer (ARM-compatible)
2. **icecast**: HTTP streaming server
3. **recognizer**: Listens to stream, generates fingerprints, matches locally or via ACRCloud
4. **spotify-fingerprinter**: Processes albums from queue, fingerprints tracks
5. **database**: PostgreSQL database for fingerprints and jobs

## Prerequisites

- Docker and Docker Compose
- Raspberry Pi with USB audio device (for rpi-client)
- ACRCloud API credentials
- Spotify API credentials (Client ID, Secret, Refresh Token)

## Setup

### 1. Clone and Configure

```bash
cd orpheus
cp .env.example .env
```

### 2. Edit `.env` File

Update the following variables:

```env
# Server Configuration
SERVER_HOST=192.168.1.20  # Your server IP address

# Icecast Configuration
ICECAST_PORT=8000
ICECAST_MOUNT=/lp.ogg
ICECAST_SOURCE_PASSWORD=your_secure_password
ICECAST_ADMIN_PASSWORD=your_admin_password

# ACRCloud Configuration
ACR_KEY=your_acr_key
ACR_SECRET=your_acr_secret
ACR_ENDPOINT=https://identify-eu-west-1.acrcloud.com/v1/identify

# Spotify Configuration
SPOTIFY_CLIENT_ID=your_client_id
SPOTIFY_CLIENT_SECRET=your_client_secret
SPOTIFY_REFRESH_TOKEN=your_refresh_token

# Raspberry Pi Audio Configuration
AUDIO_DEVICE=hw:1,0  # Check with `aplay -l` on RPi
AUDIO_SAMPLE_RATE=44100
AUDIO_CHANNELS=2
```

### 3. Get Spotify Refresh Token

1. Create a Spotify app at https://developer.spotify.com/dashboard
2. Set redirect URI to `http://localhost:8080/callback`
3. Use the Spotify OAuth flow to get a refresh token
4. Or use a tool like `spotipy` to generate one

### 4. Build and Start Services

**On the server (where Icecast, Recognizer, and Fingerprinter run):**

```bash
docker-compose up -d icecast database recognizer spotify-fingerprinter
```

**On the Raspberry Pi:**

```bash
docker-compose up -d rpi-client
```

### 5. Verify Services

- **Icecast**: `http://SERVER_HOST:8000/lp.ogg` (should stream audio)
- **Recognizer**: Check logs with `docker logs orpheus-recognizer`
- **Spotify Fingerprinter**: Check logs with `docker logs orpheus-spotify-fingerprinter`

## How It Works

### Recognition Flow

1. **RPi streams audio** → Icecast server
2. **Recognizer listens** to Icecast stream
3. **Buffers 12 seconds** of audio
4. **Generates Chromaprint fingerprint**
5. **Checks local database** for match
6. **If no match**: Calls ACRCloud API
7. **Saves fingerprint** to local database
8. **Queues album** for fingerprinting (if Spotify album found)
9. **Updates Icecast metadata** with "Artist - Title"

### Album Fingerprinting Flow

1. **Spotify Fingerprinter** polls for pending jobs
2. **Fetches album metadata** from Spotify
3. **Downloads preview** for each track (30 seconds)
4. **Generates fingerprint** for each preview
5. **Saves to database**
6. **Marks job as done**

## Integration with Music Assistant

The Icecast stream is accessible at:
```
http://SERVER_HOST:8000/lp.ogg
```

Add this as a custom stream in Music Assistant. The metadata updates automatically via Icecast's metadata API.

## Database Schema

- **tracks**: Stores fingerprints and track metadata
- **albums**: Stores album metadata
- **fingerprint_jobs**: Queue for album fingerprinting

## Monitoring

View logs for each service:

```bash
docker logs -f orpheus-recognizer
docker logs -f orpheus-spotify-fingerprinter
docker logs -f orpheus-icecast
docker logs -f orpheus-rpi-client
```

## Troubleshooting

### RPi Client Issues

- **No audio device**: Check `aplay -l` and update `AUDIO_DEVICE` in `.env`
- **Connection failed**: Verify `SERVER_HOST` is correct and Icecast is running

### Recognition Issues

- **ACRCloud not working**: Check API credentials and endpoint
- **No local matches**: Database may be empty initially; tracks will be added over time
- **Metadata not updating**: Check Icecast admin password

### Spotify Fingerprinting Issues

- **No preview URLs**: Some tracks don't have previews; they'll be skipped
- **Authentication errors**: Verify Spotify credentials and refresh token

## Development

### Local Development (without Docker)

1. Install dependencies:
   ```bash
   pip install -r recognizer/requirements.txt
   pip install -r spotify-fingerprinter/requirements.txt
   ```

2. Install system dependencies:
   ```bash
   sudo apt-get install ffmpeg libchromaprint1 libchromaprint-tools
   ```

3. Run services individually:
   ```bash
   python recognizer/recognizer.py
   python spotify-fingerprinter/job_worker.py
   ```

## Notes

- The system learns over time: as more albums are fingerprinted, ACRCloud calls decrease
- Fingerprint matching uses a simplified algorithm; production systems should use proper fingerprint matching libraries
- Preview URLs are 30 seconds; full track fingerprinting would require Spotify Premium API access
- The RPi client requires privileged mode to access audio devices

## License

MIT
