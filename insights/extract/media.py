"""Safe wrappers around ffmpeg and ffprobe."""

import json
import subprocess

# Uploaded files are untrusted. Only plain video containers may be opened, so a
# disguised playlist cannot make ffmpeg read other files or use the network.
SAFE_INPUT = [
    "-protocol_whitelist", "file",
    "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
]


class MediaError(Exception):
    pass


def run(program, *arguments, timeout=600):
    command = [program, "-v", "error", *arguments]
    if program == "ffmpeg":
        command[1:1] = ["-nostdin", "-hide_banner"]
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MediaError(f"{program}: {type(error).__name__}") from error
    if done.returncode:
        raise MediaError(f"{program} exit code {done.returncode}")
    return done.stdout


def probe(video):
    """Return (duration or None, has_video, has_audio)."""
    data = json.loads(
        run("ffprobe", *SAFE_INPUT, "-show_entries", "format=duration:stream=codec_type",
            "-of", "json", str(video.resolve()))
    )
    kinds = {s.get("codec_type") for s in data.get("streams", [])}
    try:
        duration = float(data["format"]["duration"])
    except (KeyError, ValueError):
        duration = None
    return duration, "video" in kinds, "audio" in kinds
