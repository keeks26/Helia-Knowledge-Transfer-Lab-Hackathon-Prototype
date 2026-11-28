"""Narrated audio for Learning Studio scripts.

macOS: the built-in `say` voices, encoded to .m4a with `afconvert`.
Linux: `espeak-ng` (or `espeak`), encoded to .mp3 with `ffmpeg` (or `lame`).
Podcasts use two voices (Host and Expert); audio lessons use one.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

GERMAN_WORDS = {"der", "die", "das", "und", "ist", "nicht", "wir", "sie", "mit", "für", "eine", "auch", "werden", "bei", "wird", "den"}
MAC_VOICES = {"en": ("Samantha", "Daniel"), "de": ("Anna", "Reed (German (Germany))")}
ESPEAK_VOICES = {"en": ("en+f3", "en+m3"), "de": ("de+f3", "de+m3")}
SPEAKER = re.compile(r"^\*\*\s*(host|expert|moderator|moderatorin|guest|gast)\s*:?\s*\*\*\s*:?\s*", re.IGNORECASE)
PAUSE_SECONDS = 0.45


class AudioUnavailable(RuntimeError):
    pass


def spoken(text: str) -> str:
    """Strip Markdown markers and [citations] so the voice reads only the content."""
    text = re.sub(r"\[[^\]]*\]", "", text)
    text = re.sub(r"^\s*(#{1,6}|[-*•]|\d+[.)])\s+", "", text)
    return re.sub(r"\s+", " ", text.replace("**", "").replace("`", "")).strip()


def segments(markdown: str, podcast: bool) -> list[tuple[int, str]]:
    """Return (voice index, text) pieces; consecutive pieces by the same voice are merged."""
    pieces: list[tuple[int, str]] = []
    voice = 0
    for line in markdown.splitlines():
        stripped = line.strip()
        if not stripped or re.fullmatch(r"-{3,}|\*{3,}|_{3,}", stripped):
            continue
        if podcast:
            match = SPEAKER.match(stripped)
            if match:
                voice = 0 if match.group(1).lower() in {"host", "moderator", "moderatorin"} else 1
                stripped = stripped[match.end():]
            elif stripped.startswith("#"):
                continue
        text = spoken(stripped)
        if not text:
            continue
        if stripped.startswith("#") and not text.endswith((".", "!", "?", ":")):
            text += "."
        if pieces and pieces[-1][0] == voice:
            pieces[-1] = (voice, f"{pieces[-1][1]} {text}")
        else:
            pieces.append((voice, text))
    return pieces


def language(text: str) -> str:
    words = re.findall(r"[a-zäöüß]+", text.lower())
    return "de" if words and sum(word in GERMAN_WORDS for word in words) / len(words) > 0.04 else "en"


def join_wavs(paths: list[Path], target: Path) -> None:
    with wave.open(str(paths[0])) as first:
        params = first.getparams()
    silence = b"\x00" * int(params.framerate * PAUSE_SECONDS) * params.sampwidth * params.nchannels
    with wave.open(str(target), "wb") as output:
        output.setparams(params)
        for index, path in enumerate(paths):
            with wave.open(str(path)) as part:
                if index:
                    output.writeframes(silence)
                output.writeframes(part.readframes(part.getnframes()))


def run(command: list[str]) -> None:
    subprocess.run(command, check=True, capture_output=True, timeout=600)


def synthesize(markdown: str, podcast: bool) -> tuple[bytes, str, str]:
    """Return (audio bytes, file extension, MIME type)."""
    pieces = segments(markdown, podcast)
    if not pieces:
        raise AudioUnavailable("There is no script to read aloud.")
    lang = language(" ".join(text for _, text in pieces))
    mac = sys.platform == "darwin" and shutil.which("say") and shutil.which("afconvert")
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    encoder = shutil.which("ffmpeg") or shutil.which("lame")
    if not mac and not (espeak and encoder):
        raise AudioUnavailable("Audio needs espeak-ng and ffmpeg (or lame) on this server. Install them, e.g. 'apt install espeak-ng ffmpeg'.")
    with tempfile.TemporaryDirectory(prefix="helia-audio-") as folder:
        work = Path(folder)
        parts = []
        for index, (voice, text) in enumerate(pieces):
            script, wav = work / f"{index}.txt", work / f"{index}.wav"
            script.write_text(text, encoding="utf-8")
            if mac:
                run(["say", "-v", MAC_VOICES[lang][voice], "-f", str(script), "-o", str(wav), "--file-format=WAVE", "--data-format=LEI16@22050"])
            else:
                run([espeak, "-v", ESPEAK_VOICES[lang][voice], "-f", str(script), "-w", str(wav)])
            parts.append(wav)
        combined = work / "combined.wav"
        join_wavs(parts, combined)
        if mac:
            output = work / "audio.m4a"
            run(["afconvert", "-f", "m4af", "-d", "aac", str(combined), str(output)])
            return output.read_bytes(), "m4a", "audio/mp4"
        output = work / "audio.mp3"
        if Path(encoder).name == "ffmpeg":
            run([encoder, "-y", "-loglevel", "error", "-i", str(combined), "-codec:a", "libmp3lame", "-q:a", "4", str(output)])
        else:
            run([encoder, "--quiet", str(combined), str(output)])
        return output.read_bytes(), "mp3", "audio/mpeg"
