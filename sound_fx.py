"""
Zero-Copyright Procedural Cartoon SFX & Ducked Background Music Mixer
=====================================================================
Generates crisp, upbeat cartoon sound effects (`pop`, `whoosh`, `ding`,
`shock`) and a soft background music loop purely in NumPy — ZERO external
copyright claims, ZERO downloads, works 100% locally and on GitHub Actions!
"""

from __future__ import annotations

import os
import wave
from typing import List, Tuple

import numpy as np


def _read_wav_mono(path: str) -> Tuple[np.ndarray, int]:
    with wave.open(path, "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def _write_wav_mono(path: str, data: np.ndarray, sr: int) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    clipped = np.clip(data, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def make_bubble_pop(sr: int) -> np.ndarray:
    t = np.linspace(0, 0.09, int(sr * 0.09), endpoint=False)
    freq = np.linspace(380, 920, len(t))
    phase = 2 * np.pi * np.cumsum(freq) / sr
    env = np.exp(-t * 38.0) * np.sin(np.pi * t / 0.09)
    return 0.22 * np.sin(phase) * env


def make_whoosh(sr: int) -> np.ndarray:
    n = int(sr * 0.24)
    rng = np.random.default_rng(1)
    noise = rng.standard_normal(n).astype(np.float32)
    t = np.linspace(0, 1, n)
    env = np.sin(np.pi * t) ** 2
    smooth = np.convolve(noise, np.ones(15) / 15.0, mode="same")
    return 0.14 * smooth * env


def make_ding(sr: int) -> np.ndarray:
    t = np.linspace(0, 0.45, int(sr * 0.45), endpoint=False)
    env = np.exp(-t * 8.0)
    return 0.18 * (np.sin(2 * np.pi * 1046.5 * t) + 0.4 * np.sin(2 * np.pi * 2093.0 * t)) * env


def make_shock_hit(sr: int) -> np.ndarray:
    t = np.linspace(0, 0.38, int(sr * 0.38), endpoint=False)
    freq = np.linspace(145, 42, len(t))
    phase = 2 * np.pi * np.cumsum(freq) / sr
    env = np.exp(-t * 9.5)
    return 0.28 * np.sin(phase) * env


def make_comedy_bgm(length: int, sr: int) -> np.ndarray:
    """Gentle, cheerful plucked marimba loop (zero copyright)."""
    notes = [261.63, 329.63, 392.00, 329.63, 293.66, 349.23, 392.00, 440.00]
    beat_sec = 0.42
    bgm = np.zeros(length, dtype=np.float32)
    n_beats = int(np.ceil((length / sr) / beat_sec))
    for i in range(n_beats):
        st = int(i * beat_sec * sr)
        dur = min(int(beat_sec * 0.9 * sr), length - st)
        if dur <= 0:
            break
        local_t = np.arange(dur, dtype=np.float32) / sr
        f = notes[i % len(notes)]
        env = np.exp(-local_t * 6.5) * np.minimum(1.0, local_t / 0.012)
        tone = np.sin(2 * np.pi * f * local_t) + 0.22 * np.sin(2 * np.pi * f * 2 * local_t)
        bgm[st : st + dur] += tone * env * 0.09
    return bgm


def mix_audio_with_sfx_and_bgm(
    voice_wav: str,
    events: List[Tuple[float, str]],
    out_wav: str,
    bgm_volume: float = 0.55,
) -> str:
    voice, sr = _read_wav_mono(voice_wav)
    mix = voice.copy()

    bgm = make_comedy_bgm(len(voice), sr) * bgm_volume
    win = max(1, int(sr * 0.05))
    rms = np.array([np.sqrt(np.mean(voice[i : i + win] ** 2)) for i in range(0, len(voice), win)])
    duck_win = np.where(rms > 0.03, 0.35, 1.0).astype(np.float32)
    duck_env = np.repeat(duck_win, win)[: len(voice)]
    mix += bgm * duck_env

    sfx_bank = {
        "pop": make_bubble_pop(sr),
        "whoosh": make_whoosh(sr),
        "ding": make_ding(sr),
        "shock": make_shock_hit(sr),
    }
    for t_sec, kind in events:
        clip = sfx_bank.get(kind)
        if clip is None:
            continue
        idx = int(max(0.0, t_sec) * sr)
        end = min(len(mix), idx + len(clip))
        if end > idx:
            mix[idx:end] += clip[: end - idx]

    _write_wav_mono(out_wav, mix, sr)
    return out_wav
