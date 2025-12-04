"""
ACRCloud API client for music recognition
"""

import os
import base64
import hmac
import hashlib
import time
import requests
import logging
import tempfile
import subprocess
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)


class ACRCloudClient:
    """Client for ACRCloud music recognition API"""
    
    def __init__(self, access_key: str, access_secret: str, endpoint: str, timeout: int = 10):
        """
        Initialize ACRCloud client
        
        Args:
            access_key: ACRCloud access key
            access_secret: ACRCloud access secret
            endpoint: ACRCloud API endpoint URL
            timeout: Request timeout in seconds
        """
        self.access_key = access_key
        self.access_secret = access_secret
        self.endpoint = endpoint
        self.timeout = timeout
    
    def _generate_signature(self, http_method: str, uri: str, data_type: str, signature_version: str) -> str:
        """Generate ACRCloud API signature"""
        timestamp = str(int(time.time()))
        
        string_to_sign = http_method + "\n" + uri + "\n" + self.access_key + "\n" + \
                        data_type + "\n" + signature_version + "\n" + timestamp
        
        signature = base64.b64encode(
            hmac.new(self.access_secret.encode('utf-8'), 
                    string_to_sign.encode('utf-8'), 
                    digestmod=hashlib.sha1).digest()
        ).decode('utf-8')
        
        return signature
    
    def identify_audio(self, audio_data: bytes, sample_rate: int = 44100) -> Optional[Dict[str, Any]]:
        """
        Identify audio using ACRCloud API
        
        Args:
            audio_data: Raw PCM audio bytes (16-bit signed little-endian)
            sample_rate: Sample rate of audio
        
        Returns:
            Dictionary with recognition results or None if failed
        """
        import tempfile
        import subprocess
        
        # Convert PCM to WAV using ffmpeg
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as wav_file:
            wav_path = wav_file.name
        
        try:
            # Convert PCM to WAV
            ffmpeg_cmd = [
                'ffmpeg',
                '-f', 's16le',
                '-ar', str(sample_rate),
                '-ac', '2',
                '-i', 'pipe:0',
                '-f', 'wav',
                '-y',
                wav_path
            ]
            
            ffmpeg_process = subprocess.run(
                ffmpeg_cmd,
                input=audio_data,
                capture_output=True,
                timeout=10
            )
            
            if ffmpeg_process.returncode != 0:
                logger.error(f"ffmpeg conversion failed: {ffmpeg_process.stderr.decode()}")
                return None
            
            # Read WAV file
            with open(wav_path, 'rb') as f:
                wav_data = f.read()
            
            # Prepare request
            http_method = "POST"
            uri = "/v1/identify"
            data_type = "audio"
            signature_version = "1"
            
            timestamp = str(int(time.time()))
            signature = self._generate_signature(http_method, uri, data_type, signature_version)
            
            # Prepare form data
            files = {
                'sample': ('audio.wav', wav_data, 'audio/wav')
            }
            
            data = {
                'access_key': self.access_key,
                'sample_bytes': str(len(wav_data)),
                'sample_rate': str(sample_rate),
                'timestamp': timestamp,
                'signature': signature,
                'data_type': data_type,
                'signature_version': signature_version
            }
            
            # Make request
            response = requests.post(
                self.endpoint,
                files=files,
                data=data,
                timeout=self.timeout
            )
            
            if response.status_code != 200:
                logger.error(f"ACRCloud API error: {response.status_code} - {response.text}")
                return None
            
            result = response.json()
            
            # Parse response
            if result.get('status', {}).get('code') == 0:
                music = result.get('metadata', {}).get('music', [])
                if music:
                    track = music[0]
                    return {
                        'artist': track.get('artists', [{}])[0].get('name', 'Unknown'),
                        'title': track.get('title', 'Unknown'),
                        'album': track.get('album', {}).get('name', ''),
                        'isrc': track.get('external_ids', {}).get('isrc', ''),
                        'duration': track.get('duration_ms', 0) // 1000,
                        'spotify_id': track.get('external_metadata', {}).get('spotify', {}).get('track', {}).get('id', ''),
                        'acr_id': track.get('acrid', '')
                    }
                else:
                    logger.warning("ACRCloud returned no music results")
                    return None
            else:
                logger.warning(f"ACRCloud recognition failed: {result.get('status', {}).get('msg', 'Unknown error')}")
                return None
                
        except requests.exceptions.Timeout:
            logger.error("ACRCloud request timed out")
            return None
        except Exception as e:
            logger.error(f"Error calling ACRCloud API: {e}")
            return None
        finally:
            # Clean up temp file
            try:
                if os.path.exists(wav_path):
                    os.unlink(wav_path)
            except:
                pass
    
    def identify_file(self, file_path: str) -> Optional[Dict[str, Any]]:
        """
        Identify audio file using ACRCloud
        
        Args:
            file_path: Path to audio file
        
        Returns:
            Dictionary with recognition results or None
        """
        try:
            with open(file_path, 'rb') as f:
                audio_data = f.read()
            return self.identify_audio(audio_data)
        except Exception as e:
            logger.error(f"Error reading file for ACRCloud: {e}")
            return None
