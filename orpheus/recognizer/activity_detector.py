"""
Audio activity detection module
Monitors audio stream and classifies as IDLE or PLAYING using RMS-based volume gate
"""

import os
import logging
import subprocess
import numpy as np
from typing import Optional, Tuple
from enum import Enum
from collections import deque

logger = logging.getLogger(__name__)


class ActivityState(Enum):
    """Audio activity states"""
    IDLE = "idle"
    PLAYING = "playing"


class ActivityDetector:
    """
    Detects audio activity using RMS-based volume gate
    
    Monitors audio stream and classifies it as either:
    - IDLE: no meaningful audio (silence, noise floor, needle-up)
    - PLAYING: sustained musical content present
    """
    
    def __init__(self, 
                 stream_url: str,
                 threshold: float = 0.05,
                 loud_windows: int = 3,
                 quiet_windows: int = 5,
                 window_ms: int = 250,
                 sample_rate: int = 16000):
        """
        Initialize activity detector
        
        Args:
            stream_url: URL to Icecast stream
            threshold: RMS threshold (0-1) for detecting music
            loud_windows: Consecutive windows above threshold to declare PLAYING
            quiet_windows: Consecutive windows below threshold to return to IDLE
            window_ms: Size of each RMS analysis window in milliseconds
            sample_rate: Target sample rate for analysis (16 kHz mono)
        """
        self.stream_url = stream_url
        self.threshold = float(threshold)
        self.loud_windows = int(loud_windows)
        self.quiet_windows = int(quiet_windows)
        self.window_ms = int(window_ms)
        self.sample_rate = int(sample_rate)
        
        # Calculate samples per window
        self.samples_per_window = int((self.window_ms / 1000.0) * self.sample_rate)
        
        # State tracking
        self.current_state = ActivityState.IDLE
        self.window_history = deque(maxlen=max(self.loud_windows, self.quiet_windows))
        self.consecutive_loud = 0
        self.consecutive_quiet = 0
        
        # Audio buffer for continuous monitoring
        self.audio_buffer = deque(maxlen=self.samples_per_window * 10)  # Keep last 10 windows
        
        logger.info(f"ActivityDetector initialized: threshold={threshold}, "
                   f"loud_windows={loud_windows}, quiet_windows={quiet_windows}, "
                   f"window_ms={window_ms}, sample_rate={sample_rate}")
    
    def _fetch_audio_window(self) -> Optional[np.ndarray]:
        """
        Fetch a single window of audio from the stream
        
        Returns:
            NumPy array of PCM samples (mono, 16-bit) or None if failed
        """
        try:
            # Use ffmpeg to fetch and convert audio
            cmd = [
                'ffmpeg',
                '-i', self.stream_url,
                '-t', f'{self.window_ms / 1000.0:.3f}',  # Duration in seconds
                '-f', 's16le',  # 16-bit PCM little-endian
                '-ar', str(self.sample_rate),
                '-ac', '1',  # Mono
                '-loglevel', 'error',  # Suppress ffmpeg output
                '-'  # Output to stdout
            ]
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=(self.window_ms / 1000.0) + 1,
                check=False
            )
            
            if result.returncode != 0:
                logger.debug(f"ffmpeg failed: {result.stderr.decode()}")
                return None
            
            if len(result.stdout) == 0:
                return None
            
            # Convert bytes to numpy array (16-bit signed integers)
            audio_data = np.frombuffer(result.stdout, dtype=np.int16)
            
            return audio_data.astype(np.float32) / 32768.0  # Normalize to [-1, 1]
            
        except subprocess.TimeoutExpired:
            logger.debug("Audio fetch timed out")
            return None
        except Exception as e:
            logger.debug(f"Error fetching audio window: {e}")
            return None
    
    def _calculate_rms(self, audio_samples: np.ndarray) -> float:
        """
        Calculate RMS (Root Mean Square) of audio samples
        
        Args:
            audio_samples: Normalized audio samples (-1 to 1)
        
        Returns:
            RMS value normalized to 0-1
        """
        if len(audio_samples) == 0:
            return 0.0
        
        # Calculate RMS
        rms = np.sqrt(np.mean(audio_samples ** 2))
        
        # Normalize to 0-1 range (assuming max RMS of 1.0)
        return min(rms, 1.0)
    
    def update(self) -> ActivityState:
        """
        Update activity detection by analyzing a new window
        
        Returns:
            Current activity state (IDLE or PLAYING)
        """
        # Fetch new audio window
        audio_window = self._fetch_audio_window()
        
        if audio_window is None or len(audio_window) == 0:
            # If we can't fetch audio, assume IDLE
            self.consecutive_loud = 0
            self.consecutive_quiet += 1
            
            if self.consecutive_quiet >= self.quiet_windows:
                self.current_state = ActivityState.IDLE
            
            return self.current_state
        
        # Calculate RMS for this window
        rms = self._calculate_rms(audio_window)
        
        # Add to history
        self.window_history.append(rms)
        
        # Update state based on threshold
        if rms > self.threshold:
            self.consecutive_loud += 1
            self.consecutive_quiet = 0
            
            # Transition to PLAYING if we've had enough loud windows
            if self.consecutive_loud >= self.loud_windows:
                self.current_state = ActivityState.PLAYING
        else:
            self.consecutive_quiet += 1
            self.consecutive_loud = 0
            
            # Transition to IDLE if we've had enough quiet windows
            if self.consecutive_quiet >= self.quiet_windows:
                self.current_state = ActivityState.IDLE
        
        return self.current_state
    
    def get_state(self) -> ActivityState:
        """Get current activity state"""
        return self.current_state
    
    def is_playing(self) -> bool:
        """Check if currently in PLAYING state"""
        return self.current_state == ActivityState.PLAYING
    
    def is_idle(self) -> bool:
        """Check if currently in IDLE state"""
        return self.current_state == ActivityState.IDLE
    
    def reset(self):
        """Reset detector state (useful when stream changes)"""
        self.current_state = ActivityState.IDLE
        self.window_history.clear()
        self.consecutive_loud = 0
        self.consecutive_quiet = 0
        self.audio_buffer.clear()
        logger.debug("Activity detector reset")
