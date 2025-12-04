"""
Spotify Album Fingerprinter Worker
Processes fingerprint jobs from the queue
"""

import os
import sys
import logging
import time
import requests
from typing import Optional
from dotenv import load_dotenv

from db import Database
from spotify_api import SpotifyAPI
from fingerprinter import Fingerprinter

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class FingerprintWorker:
    """Worker for processing fingerprint jobs"""
    
    def __init__(self):
        """Initialize fingerprint worker"""
        # Database
        self.db = Database(os.getenv('DATABASE_URL', 'sqlite:///data/fp.db'))
        
        # Spotify API
        spotify_client_id = os.getenv('SPOTIFY_CLIENT_ID')
        spotify_client_secret = os.getenv('SPOTIFY_CLIENT_SECRET')
        spotify_refresh_token = os.getenv('SPOTIFY_REFRESH_TOKEN')
        
        if not spotify_client_id or not spotify_client_secret:
            raise ValueError("Spotify credentials not configured")
        
        self.spotify = SpotifyAPI(spotify_client_id, spotify_client_secret, spotify_refresh_token)
        
        # Fingerprinter
        self.fingerprinter = Fingerprinter()
    
    def process_album(self, album_id: str) -> bool:
        """
        Process an album: fetch tracks and fingerprint each one
        
        Args:
            album_id: Spotify album ID
        
        Returns:
            True if successful, False otherwise
        """
        logger.info(f"Processing album: {album_id}")
        
        # Fetch album metadata
        album = self.spotify.get_album(album_id)
        if not album:
            logger.error(f"Failed to fetch album metadata: {album_id}")
            return False
        
        album_name = album['name']
        album_artist = album['artists'][0]['name'] if album['artists'] else 'Unknown'
        
        logger.info(f"Album: {album_artist} - {album_name}")
        
        # Save album to database
        try:
            from sqlalchemy import text
            session = self.db.get_session()
            try:
                # Check if album exists
                result = session.execute(
                    text("SELECT id FROM albums WHERE spotify_album_id = :album_id"),
                    {'album_id': album_id}
                ).first()
                
                if not result:
                    session.execute(
                        text("""
                            INSERT INTO albums (spotify_album_id, title, artist, track_count)
                            VALUES (:album_id, :title, :artist, :track_count)
                        """),
                        {
                            'album_id': album_id,
                            'title': album_name,
                            'artist': album_artist,
                            'track_count': album['total_tracks']
                        }
                    )
                    session.commit()
            finally:
                session.close()
        except Exception as e:
            logger.error(f"Error saving album: {e}")
        
        # Fetch all tracks
        tracks = self.spotify.get_album_tracks(album_id)
        logger.info(f"Found {len(tracks)} tracks in album")
        
        if not tracks:
            logger.warning("No tracks found in album")
            return False
        
        # Process each track
        success_count = 0
        for track in tracks:
            try:
                if self.process_track(track, album_id, album_name, album_artist):
                    success_count += 1
            except Exception as e:
                logger.error(f"Error processing track {track.get('name', 'unknown')}: {e}")
        
        logger.info(f"Processed {success_count}/{len(tracks)} tracks successfully")
        return success_count > 0
    
    def process_track(self, track: dict, album_id: str, album_name: str, album_artist: str) -> bool:
        """
        Process a single track: fingerprint and save to database
        
        Args:
            track: Track dictionary from Spotify API
            album_id: Spotify album ID
            album_name: Album name
            album_artist: Album artist
        
        Returns:
            True if successful, False otherwise
        """
        track_name = track['name']
        track_artist = track['artists'][0]['name'] if track['artists'] else album_artist
        track_id = track['id']
        duration_ms = track.get('duration_ms', 0)
        isrc = track.get('external_ids', {}).get('isrc')
        
        logger.info(f"Processing track: {track_artist} - {track_name}")
        
        # Try to get preview URL
        preview_url = track.get('preview_url')
        
        if not preview_url:
            logger.warning(f"No preview URL for {track_name}, skipping")
            return False
        
        # Download and fingerprint preview
        logger.debug(f"Fingerprinting from preview URL...")
        fingerprint = self.fingerprinter.fingerprint_from_url(preview_url)
        
        if not fingerprint:
            logger.warning(f"Failed to generate fingerprint for {track_name}")
            return False
        
        # Save to database
        try:
            self.db.save_track(
                fingerprint=fingerprint,
                artist=track_artist,
                title=track_name,
                album=album_name,
                spotify_track_id=track_id,
                spotify_album_id=album_id,
                isrc=isrc,
                duration=duration_ms // 1000 if duration_ms else None
            )
            logger.info(f"Saved fingerprint for {track_artist} - {track_name}")
            return True
        except Exception as e:
            logger.error(f"Error saving track: {e}")
            return False
    
    def run(self):
        """Main worker loop"""
        logger.info("Starting fingerprint worker...")
        
        while True:
            try:
                # Get pending jobs
                jobs = self.db.get_pending_jobs(limit=5)
                
                if not jobs:
                    logger.debug("No pending jobs, waiting...")
                    time.sleep(30)
                    continue
                
                for job in jobs:
                    logger.info(f"Processing job {job.id}: album {job.spotify_album_id}")
                    
                    # Mark as processing
                    self.db.update_job_status(job.id, 'processing')
                    
                    try:
                        # Process album
                        success = self.process_album(job.spotify_album_id)
                        
                        if success:
                            self.db.update_job_status(job.id, 'done')
                            logger.info(f"Job {job.id} completed successfully")
                        else:
                            self.db.update_job_status(job.id, 'error', 'Failed to process album')
                            logger.error(f"Job {job.id} failed")
                    
                    except Exception as e:
                        error_msg = str(e)
                        self.db.update_job_status(job.id, 'error', error_msg)
                        logger.error(f"Job {job.id} error: {error_msg}")
                    
                    # Small delay between jobs
                    time.sleep(2)
                
            except KeyboardInterrupt:
                logger.info("Shutting down...")
                break
            except Exception as e:
                logger.error(f"Error in worker loop: {e}", exc_info=True)
                time.sleep(10)


def main():
    """Entry point"""
    try:
        worker = FingerprintWorker()
        worker.run()
    except Exception as e:
        logger.error(f"Failed to start worker: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()
