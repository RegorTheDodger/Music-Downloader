from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from typing import Iterable

import requests
from flask import Flask, jsonify, request, send_file

app = Flask(__name__)


@dataclass
class Track:
    title: str
    artist: str
    duration: str | None = None
    source_url: str | None = None
    query: str | None = None


YOUTUBE_HOSTS = ("youtube.com", "youtu.be", "music.youtube.com")
SPOTIFY_HOST = "spotify.com"


def detect_provider(url: str) -> str:
    lower_url = url.lower()
    if any(host in lower_url for host in YOUTUBE_HOSTS):
        if "music.youtube" in lower_url:
            return "ytmusic"
        return "youtube"
    if SPOTIFY_HOST in lower_url:
        return "spotify"
    return "unknown"


def ensure_tool(tool: str) -> None:
    if not shutil.which(tool):
        raise RuntimeError(
            f"Missing dependency: {tool}. Please install it and try again."
        )


def format_duration(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def youtube_watch_url(entry: dict) -> str | None:
    video_id = entry.get("url") or entry.get("id")
    if not video_id:
        return None
    if video_id.startswith("http"):
        return video_id
    return f"https://www.youtube.com/watch?v={video_id}"


def yt_dlp_playlist(url: str) -> tuple[str, list[Track]]:
    ensure_tool("yt-dlp")
    result = subprocess.run(
        [
            "yt-dlp",
            "--flat-playlist",
            "--dump-single-json",
            url,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    title = payload.get("title") or "YouTube Playlist"
    entries = payload.get("entries") or []
    tracks: list[Track] = []
    for entry in entries:
        tracks.append(
            Track(
                title=entry.get("title") or "Unknown title",
                artist=entry.get("uploader") or "Unknown artist",
                duration=format_duration(entry.get("duration")),
                source_url=youtube_watch_url(entry),
            )
        )
    return title, tracks


def spotify_token() -> str:
    access_token = os.getenv("SPOTIFY_ACCESS_TOKEN")
    if access_token:
        return access_token

    client_id = os.getenv("SPOTIFY_CLIENT_ID")
    client_secret = os.getenv("SPOTIFY_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError(
            "Spotify credentials missing. Set SPOTIFY_ACCESS_TOKEN or "
            "SPOTIFY_CLIENT_ID/SPOTIFY_CLIENT_SECRET."
        )

    response = requests.post(
        "https://accounts.spotify.com/api/token",
        data={"grant_type": "client_credentials"},
        auth=(client_id, client_secret),
        timeout=20,
    )
    response.raise_for_status()
    return response.json()["access_token"]


def spotify_playlist(url: str) -> tuple[str, list[Track]]:
    token = spotify_token()
    match = re.search(r"playlist/([a-zA-Z0-9]+)", url)
    if not match:
        raise RuntimeError("Invalid Spotify playlist URL.")
    playlist_id = match.group(1)

    headers = {"Authorization": f"Bearer {token}"}
    playlist_resp = requests.get(
        f"https://api.spotify.com/v1/playlists/{playlist_id}",
        headers=headers,
        timeout=20,
    )
    playlist_resp.raise_for_status()
    playlist_data = playlist_resp.json()

    title = playlist_data.get("name") or "Spotify Playlist"
    tracks: list[Track] = []
    next_url = playlist_data.get("tracks", {}).get("next")
    items = playlist_data.get("tracks", {}).get("items", [])

    while True:
        for item in items:
            track = item.get("track") or {}
            artists = ", ".join(artist["name"] for artist in track.get("artists", []))
            duration_ms = track.get("duration_ms")
            title = track.get("name") or "Unknown title"
            artist = artists or "Unknown artist"
            tracks.append(
                Track(
                    title=title,
                    artist=artist,
                    duration=format_duration(int(duration_ms / 1000)) if duration_ms else None,
                    query=f"{artist} - {title}",
                )
            )
        if not next_url:
            break
        page_resp = requests.get(next_url, headers=headers, timeout=20)
        page_resp.raise_for_status()
        page_data = page_resp.json()
        items = page_data.get("items", [])
        next_url = page_data.get("next")

    return title, tracks


def search_queries(tracks: Iterable[Track]) -> list[str]:
    return [track.query or f"{track.artist} - {track.title}" for track in tracks]


def download_single_track(track: Track, output_dir: str) -> None:
    ensure_tool("yt-dlp")
    source = track.source_url or f"ytsearch1:{track.query or track.title}"
    subprocess.run(
        [
            "yt-dlp",
            "-x",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "-o",
            os.path.join(output_dir, "%(title)s.%(ext)s"),
            source,
        ],
        check=True,
    )


def download_youtube_playlist(url: str, output_dir: str) -> None:
    ensure_tool("yt-dlp")
    subprocess.run(
        [
            "yt-dlp",
            "-x",
            "--audio-format",
            "mp3",
            "--audio-quality",
            "0",
            "-o",
            os.path.join(output_dir, "%(title)s.%(ext)s"),
            url,
        ],
        check=True,
    )


def download_search_results(queries: Iterable[str], output_dir: str) -> None:
    ensure_tool("yt-dlp")
    for query in queries:
        subprocess.run(
            [
                "yt-dlp",
                "-x",
                "--audio-format",
                "mp3",
                "--audio-quality",
                "0",
                "-o",
                os.path.join(output_dir, "%(title)s.%(ext)s"),
                f"ytsearch1:{query}",
            ],
            check=True,
        )


def zip_directory(source_dir: str, zip_path: str) -> None:
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        for root, _, files in os.walk(source_dir):
            for file in files:
                full_path = os.path.join(root, file)
                relative = os.path.relpath(full_path, source_dir)
                zipf.write(full_path, arcname=relative)


@app.post("/api/playlist")
def playlist_info():
    payload = request.get_json(force=True)
    url = (payload.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Missing playlist URL."}), 400

    provider = detect_provider(url)
    try:
        if provider in {"youtube", "ytmusic"}:
            title, tracks = yt_dlp_playlist(url)
        elif provider == "spotify":
            title, tracks = spotify_playlist(url)
        else:
            return jsonify({"error": "Unsupported playlist URL."}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500

    return jsonify(
        {
            "provider": provider,
            "title": title,
            "tracks": [track.__dict__ for track in tracks],
        }
    )


@app.post("/api/download")
def download_playlist():
    payload = request.get_json(force=True)
    url = (payload.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Missing playlist URL."}), 400

    provider = detect_provider(url)
    if provider == "unknown":
        return jsonify({"error": "Unsupported playlist URL."}), 400

    track_index = payload.get("index")
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            download_dir = os.path.join(temp_dir, "tracks")
            os.makedirs(download_dir, exist_ok=True)

            if provider in {"youtube", "ytmusic"}:
                title, tracks = yt_dlp_playlist(url)
            else:
                title, tracks = spotify_playlist(url)

            if track_index is not None:
                try:
                    track_index = int(track_index)
                except (TypeError, ValueError):
                    return jsonify({"error": "Invalid track index."}), 400
                if track_index < 0 or track_index >= len(tracks):
                    return jsonify({"error": "Track index out of range."}), 400

                track = tracks[track_index]
                if not track.query:
                    track.query = f"{track.artist} - {track.title}"
                download_single_track(track, download_dir)
            else:
                if provider in {"youtube", "ytmusic"}:
                    download_youtube_playlist(url, download_dir)
                else:
                    download_search_results(search_queries(tracks), download_dir)

            zip_path = os.path.join(temp_dir, "playlist.zip")
            zip_directory(download_dir, zip_path)

            return send_file(
                zip_path,
                as_attachment=True,
                download_name="playlist.zip",
            )
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 8000)), debug=True)
