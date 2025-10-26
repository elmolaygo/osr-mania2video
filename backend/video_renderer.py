import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import subprocess
import threading
import asyncio
import tempfile
import os
import json
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any
import time
from datetime import datetime
from hitsound_mixer import HitsoundMixer, Any
from replay_parser import OsuManiaReplayParser


class VideoRenderer:
    def __init__(self, config):
        self.config = config
        self.rendering = False
        self.current_render_id = None
        self.progress_callbacks = []
        self.hitsound_mixer = HitsoundMixer(config)
        self.replay_parser = OsuManiaReplayParser()

    async def render_video(
        self, render_id: str, settings: Dict[str, Any]
    ) -> Dict[str, Any]:
        try:
            self.rendering = True
            self.current_render_id = render_id

            # Get replay and audio data
            replay_data = settings.get("replay_data")
            replay_path = settings.get("replay_path")
            audio_path = settings.get("audio_path")
            beatmap_path = settings.get("beatmap_path")

            # Find audio file if not provided
            if not audio_path and beatmap_path:
                audio_path = self.find_audio_file(beatmap_path)

            # Mix hitsounds with audio if we have replay data
            mixed_audio_path = None
            if audio_path and replay_data:
                mixed_audio_path = self.hitsound_mixer.mix_hitsounds_with_audio(
                    audio_path, replay_data, beatmap_path
                )

            # Use mixed audio if available, otherwise original
            final_audio_path = mixed_audio_path if mixed_audio_path else audio_path

            # Calculate duration
            duration = self.calculate_duration(replay_data, replay_path, settings)
            settings["duration"] = duration

            # Setup paths
            output_dir = Path("output")
            output_dir.mkdir(exist_ok=True)

            # Generate output filename
            if replay_path:
                replay_name = Path(replay_path).stem
                filename = f"{replay_name}.{settings['format']}"
            else:
                filename = f"render_{render_id}.{settings['format']}"

            output_path = output_dir / filename

            # Setup FFmpeg with audio
            ffmpeg_process = self.setup_ffmpeg_with_audio(
                output_path, settings, final_audio_path
            )
            if not ffmpeg_process:
                return {"success": False, "error": "FFmpeg setup failed"}

            # Render frames
            total_frames = int(duration * settings["fps"])

            for frame_num in range(total_frames):
                if not self.rendering:
                    break

                current_time = frame_num / settings["fps"]
                frame = self.create_frame_with_replay(frame_num, settings, replay_data)
                ffmpeg_process.stdin.write(frame.tobytes())

                progress = (frame_num + 1) / total_frames * 100
                print(f"Progress: {progress:.1f}%")

            # Finalize
            ffmpeg_process.stdin.close()
            ffmpeg_process.wait()

            # Cleanup mixed audio file if it was created
            if mixed_audio_path and mixed_audio_path != audio_path:
                try:
                    os.remove(mixed_audio_path)
                except:
                    pass

            return {
                "success": True,
                "output_path": str(output_path),
                "file_size": output_path.stat().st_size,
                "duration": duration,
                "has_audio": final_audio_path is not None,
                "has_hitsounds": mixed_audio_path is not None,
            }

        except Exception as e:
            return {"success": False, "error": str(e)}
        finally:
            self.rendering = False

    def create_frame(self, frame_num: int, settings: Dict[str, Any]) -> np.ndarray:
        """Create a single video frame"""
        width = settings["width"]
        height = settings["height"]

        # Create frame with gradient
        frame = np.zeros((height, width, 3), dtype=np.uint8)

        # Add gradient background
        for y in range(height):
            color = int(100 * (y / height))
            frame[y, :] = [color, color, color + 50]

        # Add moving elements for demo
        time = frame_num / settings["fps"]

        # Moving circle
        center_x = int(width / 2 + np.sin(time * 2) * 200)
        center_y = int(height / 2 + np.cos(time) * 100)
        cv2.circle(frame, (center_x, center_y), 50, (0, 255, 255), -1)

        # Progress text
        text = f"Frame: {frame_num} | Time: {time:.1f}s"
        cv2.putText(
            frame, text, (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2
        )

        # Resolution info
        res_text = f"{width}x{height} | {settings['fps']}FPS"
        cv2.putText(
            frame,
            res_text,
            (50, 100),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
        )

        return frame

    def setup_ffmpeg(
        self, output_path: Path, settings: Dict[str, Any]
    ) -> subprocess.Popen:
        """Setup FFmpeg process for encoding"""
        try:
            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "rawvideo",
                "-vcodec",
                "rawvideo",
                "-s",
                f"{settings['width']}x{settings['height']}",
                "-pix_fmt",
                "bgr24",
                "-r",
                str(settings["fps"]),
                "-i",
                "-",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                str(output_path),
            ]

            return subprocess.Popen(cmd, stdin=subprocess.PIPE)
        except Exception as e:
            print(f"FFmpeg error: {e}")
            return None

    def cancel_render(self, render_id: str):
        """Cancel current render"""
        if self.current_render_id == render_id:
            self.rendering = False
            return True
        return False

    async def generate_preview(self, settings: Dict[str, Any]) -> Dict[str, Any]:
        """Generate a meaningful preview frame showing actual gameplay"""
        try:
            # Set default settings if not provided
            preview_settings = {
                "width": settings.get("width", 1920),
                "height": settings.get("height", 1080),
                "fps": settings.get("fps", 60),
                "key_count": settings.get("key_count", 4),
                "note_speed": settings.get("note_speed", 20),
                "skin": settings.get("skin", "default"),
                "mods": settings.get("mods", []),
                "show_ur_bar": settings.get("show_ur_bar", True),
                "show_combo": settings.get("show_combo", True),
                "show_progress": settings.get("show_progress", True),
            }

            # Create a frame showing multiple gameplay elements
            frame = await self.create_detailed_preview_frame(preview_settings)

            # Encode as base64 for web display
            success, buffer = cv2.imencode(".png", frame)
            if success:
                import base64

                frame_base64 = base64.b64encode(buffer).decode("utf-8")
                return {
                    "success": True,
                    "preview": frame_base64,
                    "width": preview_settings["width"],
                    "height": preview_settings["height"],
                    "settings": preview_settings,
                }
            else:
                return {"success": False, "error": "Failed to encode preview"}

        except Exception as e:
            print(f"Error generating preview: {e}")
            return {"success": False, "error": str(e)}

    async def create_detailed_preview_frame(
        self, settings: Dict[str, Any]
    ) -> np.ndarray:
        """Create a detailed preview frame showing multiple gameplay elements"""
        width = settings["width"]
        height = settings["height"]

        # Create frame with gradient background
        frame = self.create_gradient_background(width, height)

        # Draw playfield
        frame = await self.draw_preview_playfield(frame, settings)

        # Draw UI elements
        frame = self.draw_preview_ui(frame, settings)

        # Draw info text
        frame = self.draw_preview_info(frame, settings)

        # Apply mod effects if any
        if settings.get("mods"):
            frame = self.apply_preview_mod_effects(frame, settings)

        return frame

    def create_gradient_background(self, width: int, height: int) -> np.ndarray:
        """Create a nice gradient background"""
        frame = np.zeros((height, width, 3), dtype=np.uint8)

        # Blue to dark blue gradient
        for y in range(height):
            # Calculate gradient intensity
            intensity = 1.0 - (y / height) * 0.7
            r = int(10 * intensity)
            g = int(20 * intensity)
            b = int(40 * intensity)
            frame[y, :] = [b, g, r]

        return frame

    async def draw_preview_playfield(
        self, frame: np.ndarray, settings: Dict[str, Any]
    ) -> np.ndarray:
        """Draw the main playfield with notes and lanes"""
        width = settings["width"]
        height = settings["height"]
        key_count = settings["key_count"]
        note_speed = settings["note_speed"]

        # Calculate playfield dimensions
        note_width = 64
        total_width = note_width * key_count
        playfield_x = (width - total_width) // 2
        playfield_y = height - 250  # Higher to show more notes

        # Draw stage background
        cv2.rectangle(
            frame,
            (playfield_x - 10, playfield_y - 20),
            (playfield_x + total_width + 10, height),
            (20, 20, 30),
            -1,
        )

        # Draw lane backgrounds (alternating colors)
        for i in range(key_count):
            lane_x = playfield_x + i * note_width
            color = (35, 35, 45) if i % 2 == 0 else (25, 25, 35)
            cv2.rectangle(
                frame, (lane_x, playfield_y), (lane_x + note_width, height), color, -1
            )

        # Draw lane separators
        for i in range(key_count + 1):
            x = playfield_x + i * note_width
            cv2.line(frame, (x, playfield_y), (x, height), (60, 60, 80), 2)

        # Draw judgement line
        judgement_y = playfield_y + 400
        cv2.line(
            frame,
            (playfield_x, judgement_y),
            (playfield_x + total_width, judgement_y),
            (255, 255, 255),
            3,
        )

        # Draw approaching notes
        frame = await self.draw_preview_notes(
            frame, settings, playfield_x, playfield_y, judgement_y, note_width
        )

        # Draw hit effects
        frame = self.draw_hit_effects(
            frame, playfield_x, playfield_y, judgement_y, total_width
        )

        return frame

    async def draw_preview_notes(
        self,
        frame: np.ndarray,
        settings: Dict[str, Any],
        playfield_x: int,
        playfield_y: int,
        judgement_y: int,
        note_width: int,
    ) -> np.ndarray:
        """Draw falling notes in the preview"""
        key_count = settings["key_count"]
        note_speed = settings["note_speed"]
        scroll_speed = self.calculate_scroll_speed(note_speed)

        # Create a variety of notes for the preview
        notes = []
        current_time = 2.0  # Show notes 2 seconds before hitting

        # Normal notes
        for i in range(key_count):
            time_offset = i * 0.3  # Stagger notes
            notes.append(
                {
                    "lane": i,
                    "type": "normal",
                    "hit_time": current_time + time_offset,
                    "color": self.get_lane_color(i, key_count),
                }
            )

        # Hold notes
        if key_count >= 4:
            notes.append(
                {
                    "lane": 1,
                    "type": "hold_head",
                    "hit_time": current_time + 1.0,
                    "color": (255, 255, 0),
                    "hold_duration": 1.0,
                }
            )
            notes.append(
                {
                    "lane": 2,
                    "type": "hold_body",
                    "hit_time": current_time + 1.0,
                    "color": (255, 200, 0),
                    "hold_duration": 1.0,
                }
            )

        # Draw each note
        for note in notes:
            time_to_hit = note["hit_time"]
            y_offset = time_to_hit * scroll_speed
            note_y = judgement_y - y_offset

            # Only draw if note is visible
            if playfield_y <= note_y <= frame.shape[0]:
                lane_x = playfield_x + note["lane"] * note_width

                if note["type"] == "normal":
                    # Draw normal note
                    cv2.rectangle(
                        frame,
                        (lane_x + 2, int(note_y)),
                        (lane_x + note_width - 2, int(note_y) + 20),
                        note["color"],
                        -1,
                    )
                    cv2.rectangle(
                        frame,
                        (lane_x + 2, int(note_y)),
                        (lane_x + note_width - 2, int(note_y) + 20),
                        (255, 255, 255),
                        2,
                    )

                elif "hold" in note["type"]:
                    # Draw hold note
                    hold_height = 60 if "body" in note["type"] else 25
                    color = note["color"]

                    cv2.rectangle(
                        frame,
                        (lane_x + 2, int(note_y)),
                        (lane_x + note_width - 2, int(note_y) + hold_height),
                        color,
                        -1,
                    )
                    cv2.rectangle(
                        frame,
                        (lane_x + 2, int(note_y)),
                        (lane_x + note_width - 2, int(note_y) + hold_height),
                        (255, 255, 255),
                        2,
                    )

        return frame

    def draw_hit_effects(
        self,
        frame: np.ndarray,
        playfield_x: int,
        playfield_y: int,
        judgement_y: int,
        total_width: int,
    ) -> np.ndarray:
        """Draw hit effects and lighting"""
        # Draw hit lighting
        for i in range(3):
            x = playfield_x + total_width // 4 * (i + 1)
            radius = 30 - i * 8
            cv2.circle(frame, (x, judgement_y), radius, (255, 255, 255, 100), 2)

        # Draw hit bursts
        burst_positions = [
            playfield_x + total_width // 4,
            playfield_x + total_width // 2,
        ]
        for x in burst_positions:
            for size in [40, 30, 20]:
                cv2.circle(frame, (x, judgement_y), size, (255, 200, 100, 150), 3)

        return frame

    def draw_preview_ui(
        self, frame: np.ndarray, settings: Dict[str, Any]
    ) -> np.ndarray:
        """Draw UI elements like combo, score, UR bar, etc."""
        height, width = frame.shape[:2]

        # Draw combo counter
        combo = 247
        self.draw_text_with_background(
            frame,
            f"{combo}x",
            width - 120,
            80,
            (255, 255, 255),
            (0, 0, 0, 150),
            scale=2.0,
        )

        # Draw score
        score = 2_347_890
        self.draw_text_with_background(
            frame,
            f"Score: {score:,}",
            50,
            80,
            (255, 255, 255),
            (0, 0, 0, 150),
            scale=1.0,
        )

        # Draw accuracy
        accuracy = 97.34
        self.draw_text_with_background(
            frame,
            f"Accuracy: {accuracy}%",
            50,
            120,
            (255, 255, 255),
            (0, 0, 0, 150),
            scale=1.0,
        )

        # Draw UR bar
        if settings.get("show_ur_bar", True):
            self.draw_ur_bar_preview(frame, settings)

        # Draw progress bar
        if settings.get("show_progress", True):
            self.draw_progress_bar_preview(frame)

        # Draw key overlay
        self.draw_key_overlay(frame, settings)

        return frame

    def draw_ur_bar_preview(self, frame: np.ndarray, settings: Dict[str, Any]):
        """Draw Unstable Rate bar for preview"""
        height, width = frame.shape[:2]

        bar_width = 250
        bar_height = 25
        bar_x = width - bar_width - 30
        bar_y = 30

        # Background
        cv2.rectangle(
            frame,
            (bar_x, bar_y),
            (bar_x + bar_width, bar_y + bar_height),
            (40, 40, 40),
            -1,
        )

        # UR value (simulated)
        ur_value = 18.7  # Good UR
        ur_ratio = min(abs(ur_value) / 50.0, 1.0)  # Normalize to 0-50 UR scale

        # Color based on UR quality
        if ur_value <= 20:
            color = (0, 200, 0)  # Green for excellent
        elif ur_value <= 40:
            color = (200, 200, 0)  # Yellow for good
        else:
            color = (200, 0, 0)  # Red for poor

        fill_width = int(bar_width * ur_ratio)
        cv2.rectangle(
            frame, (bar_x, bar_y), (bar_x + fill_width, bar_y + bar_height), color, -1
        )

        # Border
        cv2.rectangle(
            frame,
            (bar_x, bar_y),
            (bar_x + bar_width, bar_y + bar_height),
            (255, 255, 255),
            2,
        )

        # UR text
        self.draw_text_with_background(
            frame,
            f"UR: {ur_value:.1f}",
            bar_x,
            bar_y - 10,
            (255, 255, 255),
            (0, 0, 0, 150),
            scale=0.8,
        )

    def draw_progress_bar_preview(self, frame: np.ndarray):
        """Draw progress bar for preview"""
        height, width = frame.shape[:2]

        bar_width = width - 100
        bar_height = 15
        bar_x = 50
        bar_y = height - 40

        # Background
        cv2.rectangle(
            frame,
            (bar_x, bar_y),
            (bar_x + bar_width, bar_y + bar_height),
            (50, 50, 50),
            -1,
        )

        # Progress (simulated at 45%)
        progress = 0.45
        fill_width = int(bar_width * progress)
        cv2.rectangle(
            frame,
            (bar_x, bar_y),
            (bar_x + fill_width, bar_y + bar_height),
            (100, 150, 255),
            -1,
        )

        # Border
        cv2.rectangle(
            frame,
            (bar_x, bar_y),
            (bar_x + bar_width, bar_y + bar_height),
            (255, 255, 255),
            2,
        )

        # Time text
        current_time = "01:23"
        total_time = "03:07"
        time_text = f"{current_time} / {total_time}"
        self.draw_text_with_background(
            frame,
            time_text,
            bar_x + bar_width // 2 - 60,
            bar_y - 10,
            (255, 255, 255),
            (0, 0, 0, 150),
            scale=0.7,
        )

    def draw_key_overlay(self, frame: np.ndarray, settings: Dict[str, Any]):
        """Draw keyboard key overlay"""
        key_count = settings["key_count"]
        height, width = frame.shape[:2]

        key_width = 50
        key_height = 40
        key_spacing = 10
        total_keys_width = key_count * key_width + (key_count - 1) * key_spacing
        keys_x = (width - total_keys_width) // 2
        keys_y = height - 100

        key_labels = ["D", "F", "J", "K", "L", ";", "'", "]", "\\"]

        for i in range(key_count):
            key_x = keys_x + i * (key_width + key_spacing)

            # Key background (some pressed for demonstration)
            is_pressed = i in [1, 3]  # Simulate some pressed keys
            key_color = (80, 80, 100) if is_pressed else (40, 40, 60)

            cv2.rectangle(
                frame,
                (key_x, keys_y),
                (key_x + key_width, keys_y + key_height),
                key_color,
                -1,
            )

            cv2.rectangle(
                frame,
                (key_x, keys_y),
                (key_x + key_width, keys_y + key_height),
                (255, 255, 255),
                2,
            )

            # Key label
            label = key_labels[i] if i < len(key_labels) else str(i + 1)
            self.draw_text_centered(
                frame,
                label,
                key_x + key_width // 2,
                keys_y + key_height // 2,
                (255, 255, 255),
                scale=1.2,
            )

    def draw_preview_info(
        self, frame: np.ndarray, settings: Dict[str, Any]
    ) -> np.ndarray:
        """Draw preview information text"""
        height, width = frame.shape[:2]

        info_lines = [
            f"Keys: {settings['key_count']}K",
            f"Skin: {settings.get('skin', 'default')}",
            f"Note Speed: {settings['note_speed']}",
            f"FPS: {settings['fps']}",
            f"Resolution: {settings['width']}x{settings['height']}",
            f"Mods: {', '.join(settings.get('mods', [])) or 'None'}",
        ]

        y_start = 180
        for i, line in enumerate(info_lines):
            self.draw_text_with_background(
                frame,
                line,
                50,
                y_start + i * 30,
                (200, 200, 255),
                (0, 0, 0, 150),
                scale=0.8,
            )

        # Preview watermark
        self.draw_text_with_background(
            frame,
            "PREVIEW - Adjust settings to see changes",
            width // 2 - 200,
            40,
            (255, 255, 100),
            (0, 0, 0, 150),
            scale=1.0,
        )

        return frame

    def apply_preview_mod_effects(
        self, frame: np.ndarray, settings: Dict[str, Any]
    ) -> np.ndarray:
        """Apply visual effects for active mods"""
        mods = settings.get("mods", [])

        if "HD" in mods:
            # Hidden mod - add some visual indication
            self.draw_text_with_background(
                frame,
                "HIDDEN",
                frame.shape[1] // 2 - 40,
                frame.shape[0] // 2 - 20,
                (255, 100, 100),
                (0, 0, 0, 200),
                scale=1.5,
            )

        if "FL" in mods:
            # Flashlight mod - darken edges
            frame = self.apply_vignette_effect(frame, 0.7)

        return frame

    # Utility methods
    def calculate_scroll_speed(self, note_speed: int) -> float:
        """Calculate scroll speed based on note speed setting"""
        base_speed = 300  # pixels per second
        return base_speed * (note_speed / 20.0)

    def get_lane_color(self, lane: int, total_lanes: int) -> Tuple[int, int, int]:
        """Get color for lane based on position"""
        colors = [
            (255, 100, 100),  # Red
            (100, 255, 100),  # Green
            (100, 100, 255),  # Blue
            (255, 255, 100),  # Yellow
            (255, 100, 255),  # Magenta
            (100, 255, 255),  # Cyan
            (255, 150, 100),  # Orange
            (150, 100, 255),  # Purple
            (100, 255, 150),  # Mint
        ]
        return colors[lane % len(colors)]

    def draw_text_with_background(
        self,
        frame: np.ndarray,
        text: str,
        x: int,
        y: int,
        text_color: Tuple[int, int, int],
        bg_color: Tuple[int, int, int, int],
        scale: float = 1.0,
    ):
        """Draw text with a background rectangle"""
        try:
            font = cv2.FONT_HERSHEY_SIMPLEX
            text_size = cv2.getTextSize(text, font, scale, 2)[0]

            # Draw background
            bg_x1 = x - 5
            bg_y1 = y - text_size[1] - 5
            bg_x2 = x + text_size[0] + 5
            bg_y2 = y + 5

            overlay = frame.copy()
            cv2.rectangle(overlay, (bg_x1, bg_y1), (bg_x2, bg_y2), bg_color[:3], -1)
            cv2.addWeighted(
                overlay, bg_color[3] / 255.0, frame, 1 - bg_color[3] / 255.0, 0, frame
            )

            # Draw text
            cv2.putText(frame, text, (x, y), font, scale, text_color, 2, cv2.LINE_AA)

        except Exception as e:
            print(f"Error drawing text with background: {e}")

    def draw_text_centered(
        self,
        frame: np.ndarray,
        text: str,
        x: int,
        y: int,
        color: Tuple[int, int, int],
        scale: float = 1.0,
    ):
        """Draw centered text"""
        try:
            font = cv2.FONT_HERSHEY_SIMPLEX
            text_size = cv2.getTextSize(text, font, scale, 2)[0]
            text_x = x - text_size[0] // 2
            text_y = y + text_size[1] // 2
            cv2.putText(
                frame, text, (text_x, text_y), font, scale, color, 2, cv2.LINE_AA
            )
        except Exception as e:
            print(f"Error drawing centered text: {e}")

    def apply_vignette_effect(
        self, frame: np.ndarray, strength: float = 0.5
    ) -> np.ndarray:
        """Apply vignette (darkened edges) effect"""
        height, width = frame.shape[:2]

        # Create vignette mask
        kernel_x = cv2.getGaussianKernel(width, width / 4)
        kernel_y = cv2.getGaussianKernel(height, height / 4)
        kernel = kernel_y * kernel_x.T

        # Normalize and apply strength
        mask = kernel / kernel.max()
        mask = 1 - mask * strength

        # Apply to each channel
        result = frame.copy()
        for i in range(3):
            result[:, :, i] = (frame[:, :, i] * mask).astype(np.uint8)

        return result

        def create_frame_with_replay(
            self,
            frame_num: int,
            settings: Dict[str, Any],
            replay_data: Dict[str, Any] = None,
        ) -> np.ndarray:
            width = settings["width"]
            height = settings["height"]

            # Current time in milliseconds (for replay sync)
            current_time_ms = (frame_num / settings["fps"]) * 1000

            # Create frame
            frame = self.create_gradient_background(width, height)

            # Draw playfield
            frame = self.draw_playfield_with_notes(
                frame, current_time_ms, settings, replay_data
            )

            # Draw hitsound effects
            frame = self.draw_hitsound_effects(
                frame, current_time_ms, settings, replay_data
            )

            # Draw UI
            frame = self.draw_ui_elements(frame, current_time_ms, settings, replay_data)

            return frame

    def draw_hitsound_effects(
        self,
        frame: np.ndarray,
        current_time_ms: float,
        settings: Dict[str, Any],
        replay_data: Dict[str, Any] = None,
    ) -> np.ndarray:
        """Draw visual effects for hitsounds"""
        if not replay_data or "frames" not in replay_data:
            return frame

        width = settings["width"]
        height = settings["height"]
        key_count = settings.get("key_count", 4)

        # Calculate playfield dimensions
        note_width = 64
        total_width = note_width * key_count
        playfield_x = (width - total_width) // 2
        playfield_y = height - 300

        # Check for recent hitsound events (within last 200ms)
        recent_hitsounds = []
        frames = replay_data["frames"]

        for frame_data in frames:
            time_diff = current_time_ms - frame_data["time"]
            if 0 <= time_diff <= 200:  # Last 200ms
                keys = frame_data.get("keys", 0)
                if keys > 0:
                    for lane in range(key_count):
                        if keys & (1 << lane):
                            recent_hitsounds.append(
                                {
                                    "lane": lane,
                                    "time_since_hit": time_diff,
                                    "intensity": 1.0 - (time_diff / 200.0),  # Fade out
                                }
                            )

        # Draw hitsound effects
        for hitsound in recent_hitsounds:
            lane = hitsound["lane"]
            intensity = hitsound["intensity"]

            lane_x = playfield_x + lane * note_width
            center_x = lane_x + note_width // 2

            # Draw hit explosion effect
            radius = int(30 * intensity)
            color = (255, 255, 100, int(150 * intensity))

            cv2.circle(frame, (center_x, playfield_y + 400), radius, color, 3)

            # Draw lane highlight
            highlight_color = (100, 200, 255, int(100 * intensity))
            cv2.rectangle(
                frame,
                (lane_x, playfield_y),
                (lane_x + note_width, height),
                highlight_color,
                -1,
            )

        return frame

    def calculate_duration(
        self,
        replay_data: Dict[str, Any] = None,
        replay_path: str = None,
        settings: Dict[str, Any] = None,
    ) -> float:
        """Calculate video duration based on replay data or default value"""
        try:
            # If we have replay data with frames, calculate from last frame time
            if replay_data and "frames" in replay_data and replay_data["frames"]:
                frames = replay_data["frames"]
                if frames:
                    # Get the time of the last frame in milliseconds
                    last_frame_time = frames[-1]["time"] / 1000.0  # Convert to seconds
                    # Add some buffer time (e.g., 2 seconds)
                    return last_frame_time + 2.0

            # If we have replay path but no data, try to estimate from file
            if replay_path:
                # Estimate based on file size or other heuristics
                # For now, return a default duration
                return 30.0  # 30 seconds default

            # If no replay data, use duration from settings or default
            return settings.get("duration", 10.0) if settings else 10.0

        except Exception as e:
            print(f"Error calculating duration: {e}")
            return 10.0  # Fallback duration

    def find_audio_file(self, beatmap_path: str) -> Optional[str]:
        """Find audio file associated with beatmap"""
        try:
            beatmap_dir = Path(beatmap_path).parent

            # Common audio file extensions
            audio_extensions = [".mp3", ".ogg", ".wav", ".flac"]

            for ext in audio_extensions:
                # Look for audio files in beatmap directory
                for audio_file in beatmap_dir.glob(f"*{ext}"):
                    if audio_file.is_file():
                        return str(audio_file)

            return None
        except Exception as e:
            print(f"Error finding audio file: {e}")
            return None

    def setup_ffmpeg_with_audio(
        self,
        output_path: Path,
        settings: Dict[str, Any],
        audio_path: Optional[str] = None,
    ) -> Optional[subprocess.Popen]:
        """Setup FFmpeg process with audio if available"""
        try:
            base_cmd = [
                "ffmpeg",
                "-y",  # Overwrite output file
                "-f",
                "rawvideo",
                "-vcodec",
                "rawvideo",
                "-s",
                f"{settings['width']}x{settings['height']}",
                "-pix_fmt",
                "bgr24",
                "-r",
                str(settings["fps"]),
                "-i",
                "-",  # Input from stdin
            ]

            # Add audio input if available
            if audio_path and os.path.exists(audio_path):
                base_cmd.extend(
                    [
                        "-i",
                        audio_path,
                        "-c:a",
                        "aac",
                        "-b:a",
                        "192k",
                    ]
                )
            else:
                # No audio - add silent audio
                base_cmd.extend(
                    [
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=channel_layout=stereo:sample_rate=44100",
                    ]
                )

            # Video encoding settings
            base_cmd.extend(
                [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "23",
                    "-pix_fmt",
                    "yuv420p",
                    "-shortest",  # Finish when the shortest stream ends
                    str(output_path),
                ]
            )

            return subprocess.Popen(base_cmd, stdin=subprocess.PIPE)

        except Exception as e:
            print(f"FFmpeg with audio error: {e}")
            return None

    def draw_playfield_with_notes(
        self,
        frame: np.ndarray,
        current_time_ms: float,
        settings: Dict[str, Any],
        replay_data: Dict[str, Any] = None,
    ) -> np.ndarray:
        """Draw playfield with notes based on replay data"""
        # For now, return the frame as-is since this is a complex method
        # You'll need to implement the actual note drawing logic here
        return frame

    def draw_ui_elements(
        self,
        frame: np.ndarray,
        current_time_ms: float,
        settings: Dict[str, Any],
        replay_data: Dict[str, Any] = None,
    ) -> np.ndarray:
        """Draw UI elements like score, combo, etc."""
        # For now, return the frame as-is
        # You'll need to implement the actual UI drawing logic here
        return frame

    def calculate_duration(
        self,
        replay_data: Dict[str, Any] = None,
        replay_path: str = None,
        settings: Dict[str, Any] = None,
    ) -> float:
        """Calculate video duration based on replay data or file"""
        try:
            # If we already have replay data with duration
            if replay_data and "duration" in replay_data:
                return replay_data["duration"]

            # If we have a replay path but no data, parse it
            if replay_path and not replay_data:
                replay_data = self.replay_parser.parse_replay_file(replay_path)
                if replay_data and "duration" in replay_data:
                    return replay_data["duration"]

            # If we have replay data with frames
            if replay_data and "frames" in replay_data and replay_data["frames"]:
                frames = replay_data["frames"]
                if frames:
                    last_frame_time = frames[-1]["time"] / 1000.0  # Convert to seconds
                    return last_frame_time + 2.0  # Add buffer

            # Fallback to settings or default
            return settings.get("duration", 30.0) if settings else 30.0

        except Exception as e:
            print(f"Error calculating duration: {e}")
            return 30.0

    def parse_replay_file(self, replay_path: str) -> Dict[str, Any]:
        """Parse an osu!mania replay file"""
        return self.replay_parser.parse_replay_file(replay_path)

    def create_frame_with_replay(
        self,
        frame_num: int,
        settings: Dict[str, Any],
        replay_data: Dict[str, Any] = None,
    ) -> np.ndarray:

        width = settings["width"]
        height = settings["height"]

        # Current time in milliseconds (for replay sync)
        current_time_ms = (frame_num / settings["fps"]) * 1000

        # Create frame with gameplay background
        frame = self.create_gameplay_background(width, height, settings, replay_data)

        # Draw playfield with notes
        frame = self.draw_playfield_with_notes(
            frame, current_time_ms, settings, replay_data
        )

        # Draw hitsound effects
        frame = self.draw_hitsound_effects(
            frame, current_time_ms, settings, replay_data
        )

        # Draw UI elements
        frame = self.draw_ui_elements(frame, current_time_ms, settings, replay_data)

        return frame

    def create_gameplay_background(
        self,
        width: int,
        height: int,
        settings: Dict[str, Any],
        replay_data: Dict[str, Any] = None,
    ) -> np.ndarray:
        """Create a background suitable for gameplay"""
        frame = np.zeros((height, width, 3), dtype=np.uint8)

        # Dark blue gradient background
        for y in range(height):
            intensity = 1.0 - (y / height) * 0.8
            r = int(15 * intensity)
            g = int(25 * intensity)
            b = int(45 * intensity)
            frame[y, :] = [b, g, r]

        return frame
