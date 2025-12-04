-- Orpheus Database Schema
-- Supports local fingerprint matching and Spotify album fingerprinting queue

-- Tracks table: stores fingerprint data and metadata for recognized tracks
CREATE TABLE IF NOT EXISTS tracks (
    id SERIAL PRIMARY KEY,
    fingerprint TEXT NOT NULL,
    artist TEXT NOT NULL,
    title TEXT NOT NULL,
    album TEXT,
    spotify_track_id TEXT,
    spotify_album_id TEXT,
    isrc TEXT,
    duration INTEGER,
    date_added TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT unique_fingerprint UNIQUE(fingerprint)
);

-- Albums table: stores album metadata
CREATE TABLE IF NOT EXISTS albums (
    id SERIAL PRIMARY KEY,
    spotify_album_id TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    track_count INTEGER,
    date_added TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Fingerprint jobs table: queue for Spotify album fingerprinting
CREATE TABLE IF NOT EXISTS fingerprint_jobs (
    id SERIAL PRIMARY KEY,
    spotify_album_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'done', 'error')),
    error_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_tracks_fingerprint ON tracks(fingerprint);
CREATE INDEX IF NOT EXISTS idx_tracks_spotify_track_id ON tracks(spotify_track_id);
CREATE INDEX IF NOT EXISTS idx_tracks_spotify_album_id ON tracks(spotify_album_id);
CREATE INDEX IF NOT EXISTS idx_albums_spotify_album_id ON albums(spotify_album_id);
CREATE INDEX IF NOT EXISTS idx_fingerprint_jobs_status ON fingerprint_jobs(status);
CREATE INDEX IF NOT EXISTS idx_fingerprint_jobs_spotify_album_id ON fingerprint_jobs(spotify_album_id);
