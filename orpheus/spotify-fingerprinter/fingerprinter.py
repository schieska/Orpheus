"""
Fingerprint generation from audio streams
"""

import subprocess
import logging
import tempfile
import os
import requests
from typing import Optional

logger = logging.getLogger(__name__)


class Fingerprinter:
    """Generate fingerprints from audio"""
    
    def __init__(self):
        """Initialize fingerprinter"""
        self.fpcalc_path = self._find_fpcalc()
        if not self.fpcalc_path:
            raise RuntimeError("fpcalc not found. Install chromaprint-tools.")
    
    def _find_fpcalc(self) -> Optional[str]:
        """Find fpcalc binary"""
        try:
            result = subprocess.run(['which', 'fpcalc'], 
                                  capture_output=True, text=True, check=True)
            return result.stdout.strip()
        except subprocess.CalledProcessError:
            for path in ['/usr/bin/fpcalc', '/usr/local/bin/fpcalc']:
                if os.path.exists(path):
                    return path
            return None
    
    def fingerprint_from_url(self, audio_url: str, duration: int = 30) -> Optional[str]:
        """
        Generate fingerprint from audio URL (e.g., Spotify preview)
        
        Args:
            audio_url: URL to audio file
            duration: Maximum duration to process (seconds)
        
        Returns:
            Fingerprint string or None
        """
        try:
            # Download audio to temp file
            response = requests.get(audio_url, timeout=10)
            response.raise_for_status()
            
            with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as tmp_file:
                tmp_file.write(response.content)
                tmp_file.flush()
                
                return self.fingerprint_from_file(tmp_file.name)
        except Exception as e:
            logger.error(f"Error fingerprinting from URL: {e}")
            return None
        finally:
            try:
                os.unlink(tmp_file.name)
            except:
                pass
    
    def fingerprint_from_file(self, file_path: str) -> Optional[str]:
        """
        Generate fingerprint from audio file
        
        Args:
            file_path: Path to audio file
        
        Returns:
            Fingerprint string or None
        """
        try:
            cmd = [self.fpcalc_path, file_path]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            
            if result.returncode != 0:
                logger.error(f"fpcalc failed: {result.stderr}")
                return None
            
            for line in result.stdout.split('\n'):
                if line.startswith('FINGERPRINT='):
                    fingerprint = line.split('=', 1)[1].strip()
                    logger.debug(f"Generated fingerprint: {fingerprint[:50]}...")
                    return fingerprint
            
            return None
        except subprocess.TimeoutExpired:
            logger.error("fpcalc timed out")
            return None
        except Exception as e:
            logger.error(f"Error generating fingerprint from file: {e}")
            return None
    
    def fingerprint_from_stream(self, stream_data: bytes, sample_rate: int = 44100) -> Optional[str]:
        """
        Generate fingerprint from raw PCM stream
        
        Args:
            stream_data: Raw PCM audio bytes
            sample_rate: Sample rate
        
        Returns:
            Fingerprint string or None
        """
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_file:
            try:
                # Write PCM data (simplified - use proper WAV encoding in production)
                tmp_file.write(stream_data)
                tmp_file.flush()
                
                cmd = [
                    self.fpcalc_path,
                    '-raw',
                    '-rate', str(sample_rate),
                    '-channels', '2',
                    '-format', 'raw',
                    tmp_file.name
                ]
                
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                
                if result.returncode != 0:
                    logger.error(f"fpcalc failed: {result.stderr}")
                    return None
                
                for line in result.stdout.split('\n'):
                    if line.startswith('FINGERPRINT='):
                        return line.split('=', 1)[1].strip()
                
                return None
            finally:
                try:
                    os.unlink(tmp_file.name)
                except:
                    pass
