"""
Database interface for fingerprint storage and matching
Supports both SQLite and PostgreSQL
"""

import os
import logging
from typing import Optional, List, Dict, Any
from sqlalchemy import create_engine, Column, Integer, String, Text, TIMESTAMP, CheckConstraint, Index
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.sql import func
from datetime import datetime

logger = logging.getLogger(__name__)

Base = declarative_base()


class Track(Base):
    """Track model for storing fingerprint data"""
    __tablename__ = 'tracks'
    
    id = Column(Integer, primary_key=True)
    fingerprint = Column(Text, nullable=False, unique=True)
    artist = Column(Text, nullable=False)
    title = Column(Text, nullable=False)
    album = Column(Text)
    spotify_track_id = Column(Text)
    spotify_album_id = Column(Text)
    isrc = Column(Text)
    duration = Column(Integer)
    date_added = Column(TIMESTAMP, default=datetime.utcnow)


class Album(Base):
    """Album model"""
    __tablename__ = 'albums'
    
    id = Column(Integer, primary_key=True)
    spotify_album_id = Column(Text, unique=True, nullable=False)
    title = Column(Text, nullable=False)
    artist = Column(Text, nullable=False)
    track_count = Column(Integer)
    date_added = Column(TIMESTAMP, default=datetime.utcnow)


class FingerprintJob(Base):
    """Fingerprint job queue"""
    __tablename__ = 'fingerprint_jobs'
    
    id = Column(Integer, primary_key=True)
    spotify_album_id = Column(Text, nullable=False)
    status = Column(Text, nullable=False, default='pending')
    error_message = Column(Text)
    created_at = Column(TIMESTAMP, default=datetime.utcnow)
    updated_at = Column(TIMESTAMP, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'processing', 'done', 'error')", name='check_status'),
        Index('idx_status', 'status'),
        Index('idx_spotify_album_id', 'spotify_album_id'),
    )


class Database:
    """Database interface for fingerprint operations"""
    
    def __init__(self, database_url: str):
        """
        Initialize database connection
        
        Args:
            database_url: SQLAlchemy database URL (e.g., sqlite:///data/fp.db or postgresql://...)
        """
        # Convert sqlite:/// to sqlite:/// for absolute paths
        if database_url.startswith('sqlite:///'):
            # Ensure directory exists
            db_path = database_url.replace('sqlite:///', '')
            os.makedirs(os.path.dirname(db_path) if os.path.dirname(db_path) else '.', exist_ok=True)
        
        self.engine = create_engine(database_url, echo=False)
        self.SessionLocal = sessionmaker(bind=self.engine)
        
        # Create tables if they don't exist
        Base.metadata.create_all(self.engine)
        logger.info(f"Database initialized: {database_url}")
    
    def get_session(self) -> Session:
        """Get a new database session"""
        return self.SessionLocal()
    
    def find_track_by_fingerprint(self, fingerprint: str, threshold: int = 5) -> Optional[Track]:
        """
        Find track by fingerprint using similarity matching
        
        Args:
            fingerprint: Chromaprint fingerprint string
            threshold: Maximum allowed difference (lower = stricter match)
        
        Returns:
            Matching Track object or None
        """
        session = self.get_session()
        try:
            # Get all tracks
            tracks = session.query(Track).all()
            
            best_match = None
            best_score = float('inf')
            
            # Simple Hamming distance comparison
            # In production, use a proper fingerprint matching library
            fp_chars = set(fingerprint)
            
            for track in tracks:
                if not track.fingerprint:
                    continue
                
                # Calculate similarity (simplified - use proper algorithm in production)
                track_fp_chars = set(track.fingerprint)
                diff = len(fp_chars.symmetric_difference(track_fp_chars))
                
                if diff < best_score and diff <= threshold:
                    best_score = diff
                    best_match = track
            
            if best_match:
                logger.info(f"Found local match: {best_match.artist} - {best_match.title} (score: {best_score})")
            
            return best_match
        finally:
            session.close()
    
    def save_track(self, fingerprint: str, artist: str, title: str, 
                   album: Optional[str] = None, spotify_track_id: Optional[str] = None,
                   spotify_album_id: Optional[str] = None, isrc: Optional[str] = None,
                   duration: Optional[int] = None) -> Track:
        """
        Save a new track fingerprint to the database
        
        Returns:
            Created Track object
        """
        session = self.get_session()
        try:
            # Check if fingerprint already exists
            existing = session.query(Track).filter_by(fingerprint=fingerprint).first()
            if existing:
                logger.info(f"Fingerprint already exists: {existing.artist} - {existing.title}")
                return existing
            
            track = Track(
                fingerprint=fingerprint,
                artist=artist,
                title=title,
                album=album,
                spotify_track_id=spotify_track_id,
                spotify_album_id=spotify_album_id,
                isrc=isrc,
                duration=duration
            )
            
            session.add(track)
            session.commit()
            session.refresh(track)
            
            logger.info(f"Saved new track: {artist} - {title}")
            return track
        except Exception as e:
            session.rollback()
            logger.error(f"Error saving track: {e}")
            raise
        finally:
            session.close()
    
    def add_fingerprint_job(self, spotify_album_id: str) -> FingerprintJob:
        """
        Add a new album to the fingerprinting queue
        
        Returns:
            Created FingerprintJob object
        """
        session = self.get_session()
        try:
            # Check if job already exists
            existing = session.query(FingerprintJob).filter_by(
                spotify_album_id=spotify_album_id,
                status='pending'
            ).first()
            
            if existing:
                logger.info(f"Job already exists for album: {spotify_album_id}")
                return existing
            
            job = FingerprintJob(
                spotify_album_id=spotify_album_id,
                status='pending'
            )
            
            session.add(job)
            session.commit()
            session.refresh(job)
            
            logger.info(f"Added fingerprint job for album: {spotify_album_id}")
            return job
        except Exception as e:
            session.rollback()
            logger.error(f"Error adding fingerprint job: {e}")
            raise
        finally:
            session.close()
    
    def get_pending_jobs(self, limit: int = 10) -> List[FingerprintJob]:
        """Get pending fingerprint jobs"""
        session = self.get_session()
        try:
            return session.query(FingerprintJob).filter_by(status='pending').limit(limit).all()
        finally:
            session.close()
    
    def update_job_status(self, job_id: int, status: str, error_message: Optional[str] = None):
        """Update fingerprint job status"""
        session = self.get_session()
        try:
            job = session.query(FingerprintJob).filter_by(id=job_id).first()
            if job:
                job.status = status
                job.error_message = error_message
                job.updated_at = datetime.utcnow()
                session.commit()
        except Exception as e:
            session.rollback()
            logger.error(f"Error updating job status: {e}")
            raise
        finally:
            session.close()
