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
    
    def fetch_audio_chunk(self) -> Optional[bytes]:
        """
        Fetch audio chunk from Icecast stream
        
        Returns:
            Raw PCM audio bytes or None if failed
        """
        try:
            # Use ffmpeg to fetch and convert audio
            import subprocess
            
            # Fetch audio using ffmpeg
            cmd = [
                'ffmpeg',
                '-i', self.stream_url,
                '-t', str(self.sample_seconds),
                '-f', 's16le',  # 16-bit PCM little-endian
                '-ar', '44100',
                '-ac', '2',
                '-'  # Output to stdout
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=self.sample_seconds + 5,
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
    
    def recognize_track(self) -> Optional[dict]:
        """
        Recognize currently playing track
        
        Returns:
            Dictionary with track info or None
        """
        logger.info("Fetching audio chunk for recognition...")
        
        # Fetch audio chunk
        audio_data = self.fetch_audio_chunk()
        if not audio_data:
            logger.warning("Failed to fetch audio chunk")
            return None
        
        logger.info(f"Fetched {len(audio_data)} bytes of audio")
        
        # Generate fingerprint
        logger.info("Generating fingerprint...")
        fingerprint = self.fp_matcher.generate_fingerprint(audio_data, sample_rate=44100)
        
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
        acr_result = self.acr_client.identify_audio(audio_data, sample_rate=44100)
        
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
        """Main recognition loop"""
        logger.info("Starting recognizer service...")
        logger.info(f"Stream URL: {self.stream_url}")
        
        # Test Icecast connection
        if not self.metadata_updater.test_connection():
            logger.error("Cannot connect to Icecast server")
            sys.exit(1)
        
        logger.info("Connected to Icecast server")
        
        # Main loop
        while True:
            try:
                # Recognize track
                result = self.recognize_track()
                
                if result:
                    # Check if this is a new track
                    track_key = f"{result['artist']} - {result['title']}"
                    
                    if track_key != self.current_track:
                        self.current_track = track_key
                        
                        # Update Icecast metadata
                        self.metadata_updater.update_metadata(
                            result['artist'],
                            result['title']
                        )
                        
                        logger.info(f"Now playing: {track_key} (source: {result.get('source', 'unknown')})")
                    else:
                        logger.debug("Same track still playing")
                
                # Wait before next recognition attempt
                # Recognize every 30 seconds
                time.sleep(30)
                
            except KeyboardInterrupt:
                logger.info("Shutting down...")
                break
            except Exception as e:
                logger.error(f"Error in recognition loop: {e}", exc_info=True)
                time.sleep(10)  # Wait before retrying


def main():
    """Entry point"""
    service = RecognizerService()
    service.run()


if __name__ == '__main__':
    main()
