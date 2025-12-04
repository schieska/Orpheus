"""
Fingerprint generation and matching using Chromaprint
"""

import subprocess
import logging
import tempfile
import os
from typing import Optional

logger = logging.getLogger(__name__)


class FingerprintMatcher:
    """Generate and match audio fingerprints using Chromaprint"""
    
    def __init__(self):
        """Initialize fingerprint matcher"""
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
            # Try common paths
            for path in ['/usr/bin/fpcalc', '/usr/local/bin/fpcalc']:
                if os.path.exists(path):
                    return path
            return None
    
    def generate_fingerprint(self, audio_data: bytes, sample_rate: int = 44100) -> Optional[str]:
        """
        Generate Chromaprint fingerprint from audio data
        
        Args:
            audio_data: Raw PCM audio bytes (16-bit signed little-endian)
            sample_rate: Sample rate of audio (default 44100)
        
        Returns:
            Fingerprint string or None if generation fails
        """
        # Use ffmpeg to convert PCM to WAV, then fpcalc to fingerprint
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as wav_file:
            wav_path = wav_file.name
        
        try:
            # Convert PCM to WAV using ffmpeg
            ffmpeg_cmd = [
                'ffmpeg',
                '-f', 's16le',  # 16-bit signed little-endian PCM
                '-ar', str(sample_rate),
                '-ac', '2',  # Stereo
                '-i', 'pipe:0',  # Read from stdin
                '-f', 'wav',
                '-y',  # Overwrite output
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
            
            # Use fpcalc to generate fingerprint from WAV
            cmd = [self.fpcalc_path, wav_path]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
            if result.returncode != 0:
                logger.error(f"fpcalc failed: {result.stderr}")
                return None
            
            # Parse fingerprint from output
            # Format: FINGERPRINT=...
            for line in result.stdout.split('\n'):
                if line.startswith('FINGERPRINT='):
                    fingerprint = line.split('=', 1)[1].strip()
                    logger.debug(f"Generated fingerprint: {fingerprint[:50]}...")
                    return fingerprint
            
            logger.warning("No fingerprint found in fpcalc output")
            return None
            
        except subprocess.TimeoutExpired:
            logger.error("Fingerprint generation timed out")
            return None
        except Exception as e:
            logger.error(f"Error generating fingerprint: {e}")
            return None
        finally:
            # Clean up temp file
            try:
                if os.path.exists(wav_path):
                    os.unlink(wav_path)
            except:
                pass
    
    def generate_fingerprint_from_file(self, file_path: str) -> Optional[str]:
        """
        Generate fingerprint from audio file
        
        Args:
            file_path: Path to audio file
        
        Returns:
            Fingerprint string or None
        """
        try:
            cmd = [self.fpcalc_path, file_path]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
            
            if result.returncode != 0:
                logger.error(f"fpcalc failed: {result.stderr}")
                return None
            
            for line in result.stdout.split('\n'):
                if line.startswith('FINGERPRINT='):
                    return line.split('=', 1)[1].strip()
            
            return None
        except Exception as e:
            logger.error(f"Error generating fingerprint from file: {e}")
            return None
    
    def compare_fingerprints(self, fp1: str, fp2: str) -> int:
        """
        Compare two fingerprints and return similarity score
        Lower score = more similar
        
        Args:
            fp1: First fingerprint string
            fp2: Second fingerprint string
        
        Returns:
            Difference score (0 = identical)
        """
        if not fp1 or not fp2:
            return float('inf')
        
        # Simple Hamming distance
        # In production, use proper fingerprint comparison algorithm
        set1 = set(fp1)
        set2 = set(fp2)
        return len(set1.symmetric_difference(set2))
