"""
AI Voice Studio Pro
Install:  pip install -U customtkinter edge-tts pedalboard numpy
Run:      python ai_voice_studio_pro.py
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
import edge_tts
import numpy as np
from pedalboard import (Chorus, Compressor, Delay, HighpassFilter, Limiter,
                        LowpassFilter, LowShelfFilter, PeakFilter, Pedalboard,
                        PitchShift, Reverb)
from pedalboard.io import AudioFile

APP_DIR = Path(__file__).resolve().parent
SETTINGS = APP_DIR / "settings.json"

VOICES = {
    "British Male (AI style)": "en-GB-RyanNeural",
    "US Male Deep": "en-US-ChristopherNeural",
    "US Male": "en-US-GuyNeural",
    "US Female": "en-US-JennyNeural",
    "British Female": "en-GB-SoniaNeural",
    "Indian English Male": "en-IN-PrabhatNeural",
    "Indian English Female": "en-IN-NeerjaNeural",
    "Hindi Male": "hi-IN-MadhurNeural",
    "Hindi Female": "hi-IN-SwaraNeural",
    "Gujarati Male": "gu-IN-NiranjanNeural",
    "Gujarati Female": "gu-IN-DhwaniNeural",
}

EFFECTS = {
    "Armor AI": [HighpassFilter(90), PeakFilter(2800, 4, 1.0),
                 Chorus(rate_hz=0.8, depth=0.12, mix=0.3),
                 Delay(0.018, 0.25, 0.18), Reverb(room_size=0.15, wet_level=0.08),
                 Compressor(-18, 3)],
    "Deep Commander": [PitchShift(-2), LowShelfFilter(200, 5), Compressor(-20, 4),
                       Reverb(room_size=0.25, wet_level=0.1)],
    "Hologram": [HighpassFilter(250), Chorus(rate_hz=1.5, depth=0.3, mix=0.5),
                 Delay(0.09, 0.3, 0.2), Reverb(room_size=0.5, wet_level=0.2)],
    "Robot": [Delay(0.008, 0.6, 0.5), HighpassFilter(120), Compressor(-18, 3)],
    "Radio": [HighpassFilter(400), LowpassFilter(3200), Compressor(-25, 6)],
    "Cinema Trailer": [PitchShift(-3), LowShelfFilter(180, 6),
                       Reverb(room_size=0.6, wet_level=0.15)],
    "Clean": [],
}


def make_voice(job):
    """Create a preview file. Returns (audio path, subtitle text)."""
    folder = Path(tempfile.gettempdir())
    stem = f"voice_{uuid.uuid4().hex[:8]}"
    raw = folder / f"{stem}_raw.mp3"
    words = []

    async def download():
        speech = edge_tts.Communicate(
            job["text"], job["voice"], rate=f"{job['speed']:+d}%",
            pitch=f"{job['pitch']:+d}Hz", boundary="WordBoundary")
        with open(raw, "wb") as f:
            async for part in speech.stream():
                if part["type"] == "audio":
                    f.write(part["data"])
                elif part["type"] == "WordBoundary":
                    start = part["offset"] / 1e7
                    words.append((start, start + part["duration"] / 1e7, part["text"]))

    asyncio.run(download())
    with AudioFile(str(raw)) as f:
        rate = f.samplerate
        voice = f.read(f.frames)
    raw.unlink()

    voice = np.concatenate([voice, np.zeros((voice.shape[0], rate), np.float32)], axis=1)
    voice = Pedalboard(EFFECTS[job["effect"]])(voice, rate)

    if job["music"]:
        with AudioFile(job["music"]).resampled_to(rate) as f:
            chunks, total = [], 0
            while total < voice.shape[1]:
                chunk = f.read(rate)
                if chunk.shape[1] == 0:
                    break
                chunks.append(chunk)
                total += chunk.shape[1]
        music = np.concatenate(chunks, axis=1)[:2]
        repeat = voice.shape[1] // music.shape[1] + 1
        music = np.tile(music, repeat)[:, :voice.shape[1]] * job["music_volume"]
        fade = min(rate * 2, music.shape[1])
        music[:, -fade:] *= np.linspace(1, 0, fade)
        voice = voice[:1] + music  # mono voice on top of the music

    voice = Pedalboard([Limiter(threshold_db=-1)])(voice.astype(np.float32), rate)
    peak = np.max(np.abs(voice))
    if peak > 0:
        voice = voice * (0.95 / peak)

    out = folder / f"{stem}.{job['format']}"
    extra = {"quality": 192} if job["format"] == "mp3" else {}
    with AudioFile(str(out), "w", rate, voice.shape[0], **extra) as f:
        f.write(voice)
    return out, make_srt(words)


def make_srt(words):
    def stamp(sec):
        ms = int(sec * 1000)
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"

    blocks = []
    for i in range(0, len(words), 5):  # 5 words per subtitle, good for Reels
        group = words[i:i + 5]
        line = " ".join(w[2] for w in group)
        blocks.append(f"{len(blocks) + 1}\n{stamp(group[0][0])} --> {stamp(group[-1][1])}\n{line}\n")
    return "\n".join(blocks)


def open_path(path):
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("AI Voice Studio Pro")
        self.geometry("760x780")
        try:
            self.saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.saved = {}
        self.folder = Path(self.saved.get("folder", APP_DIR))
        if not self.folder.is_dir():
            self.folder = APP_DIR
        self.music = ""
        self.preview = None
        self.srt = ""

        page = ctk.CTkScrollableFrame(self)
        page.pack(fill="both", expand=True)
        ctk.CTkLabel(page, text="⚡ AI VOICE STUDIO PRO", text_color="#22d3ee",
                     font=("Segoe UI", 28, "bold")).pack(pady=10)

        self.textbox = ctk.CTkTextbox(page, height=190, font=("Segoe UI", 15), wrap="word",
                                      border_width=2, border_color="#22d3ee")
        self.textbox.pack(fill="x", padx=15)
        self.textbox.bind("<KeyRelease>", lambda e: self.count())
        self.counter = ctk.CTkLabel(page, text="0 words", text_color="gray")
        self.counter.pack()

        row = self.row(page)
        self.button(row, "📄 Open text file", self.open_text)
        self.button(row, "🧹 Clear", self.clear)

        row = self.row(page)
        self.voice = self.menu(row, list(VOICES), "voice")
        self.effect = self.menu(row, list(EFFECTS), "effect")
        self.format = self.menu(row, ["mp3", "wav"], "format")

        self.speed = self.slider(page, "Speed (%)", -40, 40, self.saved.get("speed", 0))
        self.pitch = self.slider(page, "Pitch (Hz)", -30, 30, self.saved.get("pitch", 0))

        row = self.row(page)
        self.button(row, "🎵 Add background music", self.choose_music)
        self.button(row, "✖ Remove music", self.remove_music)
        self.music_label = ctk.CTkLabel(page, text="No music", text_color="gray")
        self.music_label.pack()
        self.volume = self.slider(page, "Music volume (%)", 0, 60, 15)

        self.create_button = ctk.CTkButton(page, text="🎙 1. CREATE AND PREVIEW", height=44,
                                           font=("Segoe UI", 16, "bold"), command=self.create)
        self.create_button.pack(fill="x", padx=15, pady=8)
        row = self.row(page)
        self.play_button = self.button(row, "▶ Play again", lambda: open_path(self.preview))
        self.save_button = self.button(row, "💾 2. SAVE AS...", self.save)
        self.play_button.configure(state="disabled")
        self.save_button.configure(state="disabled")

        self.subtitles = ctk.CTkCheckBox(page, text="Also save subtitles (.srt)")
        self.subtitles.pack(pady=5)
        self.button(self.row(page), "📁 Open save folder", lambda: open_path(self.folder))
        self.status = ctk.CTkLabel(page, text="Ready", wraplength=680)
        self.status.pack(pady=8)
        self.protocol("WM_DELETE_WINDOW", self.close)

    # ---------- small UI helpers ----------
    def row(self, parent):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=10, pady=3)
        return frame

    def button(self, parent, text, command):
        b = ctk.CTkButton(parent, text=text, command=command)
        b.pack(side="left", expand=True, fill="x", padx=5)
        return b

    def menu(self, parent, values, key):
        m = ctk.CTkOptionMenu(parent, values=values)
        m.pack(side="left", expand=True, fill="x", padx=5)
        if self.saved.get(key) in values:
            m.set(self.saved[key])
        return m

    def slider(self, parent, title, low, high, start):
        label = ctk.CTkLabel(parent, text=f"{title}: {start}")
        label.pack()
        s = ctk.CTkSlider(parent, from_=low, to=high, number_of_steps=high - low,
                          command=lambda v: label.configure(text=f"{title}: {round(v)}"))
        s.set(start)
        s.pack(fill="x", padx=15)
        return s

    # ---------- actions ----------
    def count(self):
        n = len(self.textbox.get("1.0", "end").split())
        self.counter.configure(text=f"{n} words, about {round(n / 2.5)} seconds")

    def clear(self):
        self.textbox.delete("1.0", "end")
        self.count()

    def open_text(self):
        path = filedialog.askopenfilename(filetypes=[("Text", "*.txt")])
        if not path:
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            self.status.configure(text=f"Cannot read file: {error}")
            return
        self.clear()
        self.textbox.insert("1.0", text)
        self.count()

    def choose_music(self):
        path = filedialog.askopenfilename(filetypes=[("Audio", "*.mp3 *.wav *.flac *.ogg")])
        if path:
            self.music = path
            self.music_label.configure(text=Path(path).name)

    def remove_music(self):
        self.music = ""
        self.music_label.configure(text="No music")

    def create(self):
        text = self.textbox.get("1.0", "end").strip()
        if not text:
            self.status.configure(text="Please write some text first.")
            return
        job = {"text": text, "voice": VOICES[self.voice.get()], "effect": self.effect.get(),
               "format": self.format.get(), "speed": round(self.speed.get()),
               "pitch": round(self.pitch.get()), "music": self.music,
               "music_volume": self.volume.get() / 100}
        self.create_button.configure(state="disabled", text="Creating...")
        self.play_button.configure(state="disabled")
        self.save_button.configure(state="disabled")
        threading.Thread(target=self.work, args=(job,), daemon=True).start()

    def work(self, job):
        try:
            result = make_voice(job)
            self.after(0, self.done, result, None)
        except Exception as error:
            self.after(0, self.done, None, str(error))

    def done(self, result, error):
        self.create_button.configure(state="normal", text="🎙 1. CREATE AND PREVIEW")
        if error:
            self.status.configure(text=f"Error: {error}")
            return
        self.preview, self.srt = result
        self.play_button.configure(state="normal")
        self.save_button.configure(state="normal")
        self.status.configure(text="Preview ready. If you like it, click SAVE AS.")
        open_path(self.preview)

    def save(self):
        ext = self.preview.suffix
        first_words = " ".join(self.textbox.get("1.0", "end").split()[:4])
        name = re.sub(r'[\\/:*?"<>|.]', "", first_words) or "my_voice"
        target = filedialog.asksaveasfilename(
            initialdir=self.folder, initialfile=name + ext,
            defaultextension=ext, filetypes=[("Audio", f"*{ext}")])
        if not target:
            return
        try:
            shutil.copy(self.preview, target)
            if self.subtitles.get() and self.srt:
                Path(target).with_suffix(".srt").write_text(self.srt, encoding="utf-8")
        except OSError as error:
            self.status.configure(text=f"Could not save: {error}")
            return
        self.folder = Path(target).parent
        self.status.configure(text=f"✅ Saved: {target}")

    def close(self):
        data = {"folder": str(self.folder), "voice": self.voice.get(),
                "effect": self.effect.get(), "format": self.format.get(),
                "speed": round(self.speed.get()), "pitch": round(self.pitch.get())}
        try:
            SETTINGS.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass
        self.destroy()


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    App().mainloop()
