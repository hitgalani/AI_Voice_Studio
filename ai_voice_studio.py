"""
AI Voice Studio - text to MP3 with a futuristic "armor suit AI" effect.

Install:  pip install customtkinter edge-tts pedalboard numpy
Run:      python ai_voice_studio.py
Internet is needed to create the voice.
"""
import asyncio
import os
import re
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk
import edge_tts
import numpy as np
from pedalboard import (Chorus, Compressor, Delay, HighpassFilter, Limiter,
                        LowShelfFilter, PeakFilter, Pedalboard, Reverb)
from pedalboard.io import AudioFile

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

EFFECTS = ["Armor AI", "Deep Commander", "Hologram", "Clean"]


def build_effect(name):
    if name == "Armor AI":
        return Pedalboard([
            HighpassFilter(90),
            PeakFilter(cutoff_frequency_hz=2800, gain_db=4, q=1.0),
            Chorus(rate_hz=0.8, depth=0.12, centre_delay_ms=7, mix=0.3),
            Delay(delay_seconds=0.018, feedback=0.25, mix=0.18),
            Reverb(room_size=0.15, wet_level=0.08, dry_level=0.9),
            Compressor(threshold_db=-18, ratio=3),
            Limiter(threshold_db=-1),
        ])
    if name == "Deep Commander":
        return Pedalboard([
            LowShelfFilter(cutoff_frequency_hz=200, gain_db=5),
            PeakFilter(cutoff_frequency_hz=3000, gain_db=2, q=1.0),
            Compressor(threshold_db=-20, ratio=4),
            Reverb(room_size=0.25, wet_level=0.1, dry_level=0.9),
            Limiter(threshold_db=-1),
        ])
    if name == "Hologram":
        return Pedalboard([
            HighpassFilter(250),
            Chorus(rate_hz=1.5, depth=0.3, mix=0.5),
            Delay(delay_seconds=0.09, feedback=0.3, mix=0.2),
            Reverb(room_size=0.5, wet_level=0.2, dry_level=0.8),
            Limiter(threshold_db=-1),
        ])
    return Pedalboard([Limiter(threshold_db=-1)])


def safe_path(folder, name):
    """Clean the file name and never overwrite an old file."""
    name = re.sub(r'[\\/:*?"<>|\n\r\t]', "", name).strip(" .") or "my_voice"
    if name.lower().endswith(".mp3"):
        name = name[:-4]
    path = Path(folder) / f"{name}.mp3"
    number = 2
    while path.exists():
        path = Path(folder) / f"{name}_{number}.mp3"
        number += 1
    return path


def create_voice(text, voice, effect, speed, pitch, out_path):
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, "raw.mp3")
        speech = edge_tts.Communicate(text, voice, rate=f"{speed:+d}%", pitch=f"{pitch:+d}Hz")
        asyncio.run(speech.save(raw))

        with AudioFile(raw) as f:
            rate, channels = f.samplerate, f.num_channels
            audio = f.read(f.frames)

    # Add silence at the end so the echo is not cut off
    tail = np.zeros((channels, int(rate * 0.6)), dtype=np.float32)
    audio = np.concatenate([audio, tail], axis=1)
    result = build_effect(effect)(audio, rate)

    with AudioFile(str(out_path), "w", rate, channels, quality=192) as f:
        f.write(result)


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("AI Voice Studio")
        self.geometry("720x680")
        self.minsize(640, 660)
        self.folder = Path.home() / "AI_Voices"
        self.last_file = None

        ctk.CTkLabel(self, text="⚡ AI VOICE STUDIO", text_color="#22d3ee",
                     font=("Segoe UI", 30, "bold")).pack(pady=(18, 0))
        ctk.CTkLabel(self, text="Voice for Reels, Shorts and videos",
                     text_color="gray").pack(pady=(0, 10))

        self.textbox = ctk.CTkTextbox(self, height=180, font=("Segoe UI", 15),
                                      border_width=2, border_color="#22d3ee", wrap="word")
        self.textbox.pack(fill="both", expand=True, padx=24)
        self.textbox.insert("1.0", "Systems online. Welcome back. All power levels are stable.")

        options = ctk.CTkFrame(self)
        options.pack(fill="x", padx=24, pady=12)
        options.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(options, text="Voice").grid(row=0, column=0, pady=(8, 0))
        ctk.CTkLabel(options, text="Effect").grid(row=0, column=1, pady=(8, 0))
        self.voice = ctk.CTkOptionMenu(options, values=list(VOICES))
        self.voice.grid(row=1, column=0, sticky="ew", padx=10)
        self.effect = ctk.CTkOptionMenu(options, values=EFFECTS)
        self.effect.grid(row=1, column=1, sticky="ew", padx=10)

        self.speed = self.add_slider(options, 0, "Speed", "%", -40, 40)
        self.pitch = self.add_slider(options, 1, "Pitch", "Hz", -30, 30)

        self.name = ctk.CTkEntry(self, placeholder_text="File name (example: reel_intro)", height=38)
        self.name.pack(fill="x", padx=24)

        self.folder_button = ctk.CTkButton(self, text=f"📁 Save in: {self.folder}",
                                           fg_color="transparent", border_width=1,
                                           text_color=("black", "white"),
                                           command=self.choose_folder)
        self.folder_button.pack(fill="x", padx=24, pady=8)

        self.create_button = ctk.CTkButton(self, text="🎙 CREATE MP3", height=46,
                                           font=("Segoe UI", 17, "bold"), command=self.start)
        self.create_button.pack(fill="x", padx=24)

        self.play_button = ctk.CTkButton(self, text="▶ Play last voice",
                                         state="disabled", command=self.play)
        self.play_button.pack(pady=8)

        self.status = ctk.CTkLabel(self, text="Ready", wraplength=660)
        self.status.pack(pady=(0, 10))

    def add_slider(self, parent, column, title, unit, low, high):
        label = ctk.CTkLabel(parent, text=f"{title}: +0 {unit}")
        label.grid(row=2, column=column, pady=(8, 0))
        slider = ctk.CTkSlider(
            parent, from_=low, to=high, number_of_steps=high - low,
            command=lambda v: label.configure(text=f"{title}: {round(v):+d} {unit}"))
        slider.set(0)
        slider.grid(row=3, column=column, sticky="ew", padx=10, pady=(0, 10))
        return slider

    def choose_folder(self):
        chosen = filedialog.askdirectory()
        if chosen:
            self.folder = Path(chosen)
            self.folder_button.configure(text=f"📁 Save in: {self.folder}")

    def start(self):
        text = self.textbox.get("1.0", "end").strip()
        if not text:
            self.status.configure(text="Please write some text first.")
            return
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.status.configure(text=f"Cannot use this folder: {error}")
            return
        args = (text, VOICES[self.voice.get()], self.effect.get(),
                round(self.speed.get()), round(self.pitch.get()),
                safe_path(self.folder, self.name.get()))
        self.create_button.configure(state="disabled", text="Creating...")
        self.status.configure(text="Please wait...")
        threading.Thread(target=self.work, args=args, daemon=True).start()

    def work(self, *args):
        try:
            create_voice(*args)
            self.after(0, self.finish, args[-1], None)
        except Exception as error:
            self.after(0, self.finish, None, str(error))

    def finish(self, path, error):
        self.create_button.configure(state="normal", text="🎙 CREATE MP3")
        if error:
            self.status.configure(text=f"Error: {error}")
            return
        self.last_file = path
        self.play_button.configure(state="normal")
        self.status.configure(text=f"✅ Saved: {path}")

    def play(self):
        if sys.platform == "win32":
            os.startfile(self.last_file)
        else:
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, str(self.last_file)])


if __name__ == "__main__":
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")
    App().mainloop()
