"""
Main recognizer service
Listens to Icecast stream, generates fingerprints, matches locally or via ACRCloud
"""

import os
import sys
import logging
import time
import io
import requests
from typing import Optional
from dotenv import load_dotenv
from pydub import AudioSegment
import spotipy
from spotipy.oauth2 import SpotifyOAuth

from db import Database
from fp_matcher import FingerprintMatcher
from acr_client import ACRCloudClient
from metadata_updater import MetadataUpdater
from activity_detector import ActivityDetector, ActivityState

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class RecognizerService:
    """Main recognition service"""
    
    def __init__(self):
        """Initialize recognizer service"""
        # Configuration
        self.server_host = os.getenv('SERVER_HOST', 'localhost')
        self.icecast_port = int(os.getenv('ICECAST_PORT', '8000'))
        self.icecast_mount = os.getenv('ICECAST_MOUNT', '/lp.ogg')
        self.icecast_admin_password = os.getenv('ICECAST_ADMIN_PASSWORD', 'adminpass')
        self.sample_seconds = int(os.getenv('FINGERPRINT_SAMPLE_SECONDS', '12'))
        
        # Activity detection configuration
        self.activity_threshold = float(os.getenv('ACTIVITY_THRESHOLD', '0.05'))
        self.activity_loud_windows = int(os.getenv('ACTIVITY_LOUD_WINDOWS', '3'))
        self.activity_quiet_windows = int(os.getenv('ACTIVITY_QUIET_WINDOWS', '5'))
        self.activity_window_ms = int(os.getenv('ACTIVITY_WINDOW_MS', '250'))
        
        # Recognition throttling configuration
        self.recognition_cooldown = int(os.getenv('RECOGNITION_COOLDOWN_SECONDS', '30'))
        self.min_confidence = float(os.getenv('MIN_RECOGNITION_CONFIDENCE', '0.0'))
        
        # Initialize components
        database_url = os.getenv('DATABASE_URL', 'sqlite:///data/fp.db')
        self.db = Database(database_url)
        self.fp_matcher = FingerprintMatcher()
        self.metadata_updater = MetadataUpdater(
            self.server_host,
            self.icecast_port,
            self.icecast_mount,
            self.icecast_admin_password
        )
        
        # ACRCloud client
        acr_key = os.getenv('ACR_KEY')
        acr_secret = os.getenv('ACR_SECRET')
        acr_endpoint = os.getenv('ACR_ENDPOINT', 'https://identify-eu-west-1.acrcloud.com/v1/identify')
        acr_timeout = int(os.getenv('ACR_TIMEOUT', '10'))
        
        if acr_key and acr_secret:
            self.acr_client = ACRCloudClient(acr_key, acr_secret, acr_endpoint, acr_timeout)
        else:
            logger.warning("ACRCloud credentials not configured")
            self.acr_client = None
        
        # Spotify client for album lookup
        spotify_client_id = os.getenv('SPOTIFY_CLIENT_ID')
        spotify_client_secret = os.getenv('SPOTIFY_CLIENT_SECRET')
        spotify_refresh_token = os.getenv('SPOTIFY_REFRESH_TOKEN')
        
        if spotify_client_id and spotify_client_secret:
            try:
                self.spotify = spotipy.Spotify(auth_manager=SpotifyOAuth(
                    client_id=spotify_client_id,
                    client_secret=spotify_client_secret,
                    redirect_uri='http://localhost:8080/callback',
                    scope='user-read-private',
                    cache_path='/tmp/.spotify_cache'
                ))
                # Use refresh token if provided
                if spotify_refresh_token:
                    # Note: This is simplified - in production, properly handle refresh tokens
                    logger.info("Spotify client initialized")
            except Exception as e:
                logger.warning(f"Failed to initialize Spotify client: {e}")
                self.spotify = None
        else:
            self.spotify = None
        
        self.stream_url = f"http://{self.server_host}:{self.icecast_port}{self.icecast_mount}"
        self.current_track = None
        self.last_recognition_time = 0
        self.last_recognized_track_key = None
        
        # Initialize activity detector
        self.activity_detector = ActivityDetector(
            stream_url=self.stream_url,
            threshold=self.activity_threshold,
            loud_windows=self.activity_loud_windows,
            quiet_windows=self.activity_quiet_windows,
            window_ms=self.activity_window_ms
        )
        
        # Audio buffer for recognition (accumulates audio while PLAYING)
        self.recognition_buffer = []
        self.buffer_sample_rate = 44100
        self.buffer_channels = 2
        self.buffer_samples_needed = self.sample_seconds * self.buffer_sample_rate * self.buffer_channels
    
    def fetch_audio_chunk(self, duration_seconds: Optional[int] = None) -> Optional[bytes]:
        """
        Fetch audio chunk from Icecast stream
        
        Args:
            duration_seconds: Duration to fetch (defaults to self.sample_seconds)
        
        Returns:
            Raw PCM audio bytes or None if failed
        """
        try:
            # Use ffmpeg to fetch and convert audio
            import subprocess
            
            duration = duration_seconds or self.sample_seconds
            
            # Fetch audio using ffmpeg
            cmd = [
                'ffmpeg',
                '-i', self.stream_url,
                '-t', str(duration),
                '-f', 's16le',  # 16-bit PCM little-endian
                '-ar', str(self.buffer_sample_rate),
                '-ac', str(self.buffer_channels),
                '-loglevel', 'error',  # Suppress ffmpeg output
                '-'  # Output to stdout
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=duration + 5,
                check=False
            )
            
            if result.returncode != 0:
                logger.error(f"ffmpeg failed: {result.stderr.decode()}")
                return None
            
            return result.stdout
            
        except subprocess.TimeoutExpired:
            logger.error("Audio fetch timed out")
            return None
        except Exception as e:
            logger.error(f"Error fetching audio: {e}")
            return None
    
    def _accumulate_audio_buffer(self) -> bool:
        """
        Accumulate audio into recognition buffer while in PLAYING state
        
        Returns:
            True if buffer is full and ready for recognition, False otherwise
        """
        if not self.activity_detector.is_playing():
            return False
        
        # Fetch a small chunk (e.g., 1 second) to add to buffer
        chunk = self.fetch_audio_chunk(duration_seconds=1)
        if chunk:
            self.recognition_buffer.append(chunk)
            
            # Calculate total samples accumulated
            total_bytes = sum(len(b) for b in self.recognition_buffer)
            total_samples = total_bytes // 2  # 16-bit = 2 bytes per sample
            
            # Check if we have enough audio
            if total_samples >= self.buffer_samples_needed:
                return True
        
        return False
    
    def _get_buffered_audio(self) -> Optional[bytes]:
        """
        Get accumulated audio from buffer and clear it
        
        Returns:
            Concatenated audio bytes or None if buffer is empty
        """
        if not self.recognition_buffer:
            return None
        
        # Concatenate all chunks
        audio_data = b''.join(self.recognition_buffer)
        
        # Trim to exact size needed (in case we have more)
        max_bytes = self.buffer_samples_needed * 2  # 2 bytes per sample
        audio_data = audio_data[:max_bytes]
        
        # Clear buffer
        self.recognition_buffer.clear()
        
        return audio_data
    
    def _should_trigger_recognition(self) -> bool:
        """
        Check if recognition should be triggered based on throttling rules
        
        Returns:
            True if recognition should be triggered
        """
        # Must be in PLAYING state
        if not self.activity_detector.is_playing():
            return False
        
        # Check cooldown period
        current_time = time.time()
        if current_time - self.last_recognition_time < self.recognition_cooldown:
            logger.debug(f"Recognition cooldown active: {self.recognition_cooldown - (current_time - self.last_recognition_time):.1f}s remaining")
            return False
        
        return True
    
    def find_spotify_album(self, isrc: str, artist: str, title: str) -> Optional[str]:
        """
        Find Spotify album ID using ISRC or track search
        
        Args:
            isrc: ISRC code
            artist: Artist name
            title: Track title
        
        Returns:
            Spotify album ID or None
        """
        if not self.spotify:
            return None
        
        try:
            # Try ISRC search first
            if isrc:
                results = self.spotify.search(q=f'isrc:{isrc}', type='track', limit=1)
                if results['tracks']['items']:
                    track = results['tracks']['items'][0]
                    return track['album']['id']
            
            # Fall back to artist + title search
            query = f'artist:{artist} track:{title}'
            results = self.spotify.search(q=query, type='track', limit=1)
            
            if results['tracks']['items']:
                track = results['tracks']['items'][0]
                return track['album']['id']
            
            logger.warning(f"Could not find Spotify album for {artist} - {title}")
            return None
            
        except Exception as e:
            logger.error(f"Error searching Spotify: {e}")
            return None
    
    def recognize_track(self, audio_data: Optional[bytes] = None) -> Optional[dict]:
        """
        Recognize currently playing track
        
        Args:
            audio_data: Pre-fetched audio data (if None, will fetch new chunk)
        
        Returns:
            Dictionary with track info or None
        """
        # Fetch audio chunk if not provided
        if audio_data is None:
            logger.info("Fetching audio chunk for recognition...")
            audio_data = self.fetch_audio_chunk()
            if not audio_data:
                logger.warning("Failed to fetch audio chunk")
                return None
        
        logger.info(f"Processing {len(audio_data)} bytes of audio for recognition")
        
        # Generate fingerprint
        logger.info("Generating fingerprint...")
        fingerprint = self.fp_matcher.generate_fingerprint(audio_data, sample_rate=self.buffer_sample_rate)
        
        if not fingerprint:
            logger.warning("Failed to generate fingerprint")
            return None
        
        logger.info(f"Generated fingerprint: {fingerprint[:50]}...")
        
        # Try local matching first
        logger.info("Checking local database...")
        local_match = self.db.find_track_by_fingerprint(fingerprint, threshold=10)
        
        if local_match:
            logger.info(f"Local match found: {local_match.artist} - {local_match.title}")
            return {
                'artist': local_match.artist,
                'title': local_match.title,
                'album': local_match.album,
                'spotify_album_id': local_match.spotify_album_id,
                'source': 'local'
            }
        
        # Fall back to ACRCloud
        if not self.acr_client:
            logger.warning("ACRCloud not configured, cannot recognize unknown track")
            return None
        
        logger.info("No local match, trying ACRCloud...")
        acr_result = self.acr_client.identify_audio(audio_data, sample_rate=self.buffer_sample_rate)
        
        if not acr_result:
            logger.warning("ACRCloud recognition failed")
            return None
        
        logger.info(f"ACRCloud match: {acr_result['artist']} - {acr_result['title']}")
        
        # Save to local database
        spotify_album_id = None
        if acr_result.get('isrc') or (acr_result.get('artist') and acr_result.get('title')):
            # Try to find Spotify album
            spotify_album_id = self.find_spotify_album(
                acr_result.get('isrc', ''),
                acr_result['artist'],
                acr_result['title']
            )
            
            if spotify_album_id:
                # Queue album for fingerprinting
                logger.info(f"Queueing album for fingerprinting: {spotify_album_id}")
                self.db.add_fingerprint_job(spotify_album_id)
        
        # Save track to database
        self.db.save_track(
            fingerprint=fingerprint,
            artist=acr_result['artist'],
            title=acr_result['title'],
            album=acr_result.get('album'),
            spotify_track_id=acr_result.get('spotify_id'),
            spotify_album_id=spotify_album_id,
            isrc=acr_result.get('isrc'),
            duration=acr_result.get('duration')
        )
        
        return {
            **acr_result,
            'source': 'acrcloud',
            'spotify_album_id': spotify_album_id
        }
    
    def run(self):
        """Main recognition loop with activity detection and throttling"""
        logger.info("Starting recognizer service with activity detection...")
        logger.info(f"Stream URL: {self.stream_url}")
        logger.info(f"Activity detection: threshold={self.activity_threshold}, "
                   f"loud_windows={self.activity_loud_windows}, "
                   f"quiet_windows={self.activity_quiet_windows}")
        logger.info(f"Recognition throttling: cooldown={self.recognition_cooldown}s, "
                   f"min_confidence={self.min_confidence}")
        
        # Test Icecast connection
        if not self.metadata_updater.test_connection():
            logger.error("Cannot connect to Icecast server")
            sys.exit(1)
        
        logger.info("Connected to Icecast server")
        
        # Activity detection update interval (slightly faster than window_ms to ensure responsiveness)
        activity_update_interval = self.activity_window_ms / 1000.0
        
        # Main loop
        while True:
            try:
                # Update activity detection
                current_state = self.activity_detector.update()
                
                # Handle state transitions
                if current_state == ActivityState.IDLE:
                    # Reset recognition buffer when going idle
                    if self.recognition_buffer:
                        logger.debug("State changed to IDLE, clearing recognition buffer")
                        self.recognition_buffer.clear()
                    
                    # Wait before next activity check
                    time.sleep(activity_update_interval)
                    continue
                
                # We're in PLAYING state - accumulate audio buffer
                buffer_ready = self._accumulate_audio_buffer()
                
                if buffer_ready:
                    # Check if we should trigger recognition
                    if self._should_trigger_recognition():
                        # Get buffered audio
                        audio_data = self._get_buffered_audio()
                        
                        if audio_data:
                            logger.info("Buffer full, triggering recognition...")
                            
                            # Recognize track
                            result = self.recognize_track(audio_data=audio_data)
                            
                            if result:
                                # Check confidence threshold if available
                                confidence = result.get('confidence', 1.0)
                                if confidence < self.min_confidence:
                                    logger.debug(f"Recognition confidence {confidence} below threshold {self.min_confidence}")
                                    time.sleep(activity_update_interval)
                                    continue
                                
                                # Check if this is a new track
                                track_key = f"{result['artist']} - {result['title']}"
                                
                                if track_key != self.last_recognized_track_key:
                                    self.last_recognized_track_key = track_key
                                    self.last_recognition_time = time.time()
                                    
                                    # Update Icecast metadata (includes Home Assistant format)
                                    self.metadata_updater.update_ha_metadata(
                                        result['artist'],
                                        result['title']
                                    )
                                    
                                    logger.info(f"Now playing: {track_key} (source: {result.get('source', 'unknown')})")
                                else:
                                    logger.debug(f"Same track still playing: {track_key}")
                                    # Still update timestamp to prevent rapid re-recognition
                                    self.last_recognition_time = time.time()
                            else:
                                logger.debug("Recognition failed, will retry after cooldown")
                                # Update timestamp to prevent rapid retries
                                self.last_recognition_time = time.time()
                
                # Wait before next activity check
                time.sleep(activity_update_interval)
                
            except KeyboardInterrupt:
                logger.info("Shutting down...")
                break
            except Exception as e:
                logger.error(f"Error in recognition loop: {e}", exc_info=True)
                time.sleep(1)  # Brief wait before retrying


def main():
    """Entry point"""
    service = RecognizerService()
    service.run()


if __name__ == '__main__':
    main()
