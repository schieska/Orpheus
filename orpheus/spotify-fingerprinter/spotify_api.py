"""
Spotify API client for fetching album metadata and streaming tracks
"""

import os
import logging
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)


class SpotifyAPI:
    """Spotify API client"""
    
    def __init__(self, client_id: str, client_secret: str, refresh_token: Optional[str] = None):
        """
        Initialize Spotify API client
        
        Args:
            client_id: Spotify client ID
            client_secret: Spotify client secret
            refresh_token: Optional refresh token for authentication
        """
        self.client_id = client_id
        self.client_secret = client_secret
        self.refresh_token = refresh_token
        
        # Initialize Spotipy client
        try:
            auth_manager = SpotifyOAuth(
                client_id=client_id,
                client_secret=client_secret,
                redirect_uri='http://localhost:8080/callback',
                scope='user-read-private user-read-email',
                cache_path='/tmp/.spotify_cache'
            )
            
            self.client = spotipy.Spotify(auth_manager=auth_manager)
            
            # If refresh token provided, use it
            if refresh_token:
                # Note: In production, properly handle token refresh
                logger.info("Spotify client initialized")
            else:
                logger.warning("No refresh token provided - may need manual authentication")
                
        except Exception as e:
            logger.error(f"Failed to initialize Spotify client: {e}")
            raise
    
    def get_album(self, album_id: str) -> Optional[Dict[str, Any]]:
        """
        Get album metadata
        
        Args:
            album_id: Spotify album ID
        
        Returns:
            Album metadata dictionary or None
        """
        try:
            album = self.client.album(album_id)
            return album
        except Exception as e:
            logger.error(f"Error fetching album {album_id}: {e}")
            return None
    
    def get_album_tracks(self, album_id: str) -> List[Dict[str, Any]]:
        """
        Get all tracks from an album
        
        Args:
            album_id: Spotify album ID
        
        Returns:
            List of track dictionaries
        """
        try:
            tracks = []
            results = self.client.album_tracks(album_id)
            
            while results:
                tracks.extend(results['items'])
                if results['next']:
                    results = self.client.next(results)
                else:
                    break
            
            return tracks
        except Exception as e:
            logger.error(f"Error fetching album tracks {album_id}: {e}")
            return []
    
    def get_track_preview_url(self, track_id: str) -> Optional[str]:
        """
        Get preview URL for a track (30-second preview)
        
        Args:
            track_id: Spotify track ID
        
        Returns:
            Preview URL or None
        """
        try:
            track = self.client.track(track_id)
            return track.get('preview_url')
        except Exception as e:
            logger.error(f"Error fetching track preview {track_id}: {e}")
            return None
    
    def search_track_by_isrc(self, isrc: str) -> Optional[Dict[str, Any]]:
        """
        Search for track by ISRC
        
        Args:
            isrc: ISRC code
        
        Returns:
            Track dictionary or None
        """
        try:
            results = self.client.search(q=f'isrc:{isrc}', type='track', limit=1)
            if results['tracks']['items']:
                return results['tracks']['items'][0]
            return None
        except Exception as e:
            logger.error(f"Error searching by ISRC {isrc}: {e}")
            return None
