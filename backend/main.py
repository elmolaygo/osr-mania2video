from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import uvicorn
import os
from typing import Dict, List, Any

from video_renderer import VideoRenderer
import asyncio

from config import Config
from file_browser import FileBrowser

# Create FastAPI app
app = FastAPI(title="osu!mania Replay Renderer", version="1.0.0")

# CORS middleware to allow frontend-backend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for development
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize components
config = Config()
file_browser = FileBrowser(config)
video_renderer = VideoRenderer(config)

active_renders: Dict[str, Any] = {}


@app.get("/")
async def read_root():
    return {"message": "osu!mania Replay Renderer API", "status": "running"}


@app.get("/api/initial-paths")
async def get_initial_paths():
    """Get initial file browser paths"""
    try:
        paths = file_browser.get_initial_paths()
        return {"success": True, "paths": paths}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/browse")
async def browse_directory(path: str = None):
    """Browse a directory"""
    try:
        if not path:
            # Return initial paths if no path specified
            paths = file_browser.get_initial_paths()
            return {
                "success": True,
                "current_path": "Initial Locations",
                "items": paths,
                "is_root": True,
            }

        result = file_browser.browse_directory(path)
        return {"success": True, **result}

    except HTTPException as e:
        return {"success": False, "error": e.detail}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/file-info")
async def get_file_info(path: str):
    """Get information about a specific file"""
    try:
        file_info = file_browser.get_file_info(path)
        if file_info:
            return {"success": True, "file": file_info}
        else:
            return {"success": False, "error": "File not found or inaccessible"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/search")
async def search_files(path: str, pattern: str = "*.osr"):
    """Search for files in a directory"""
    try:
        matches = file_browser.search_files(path, pattern)
        return {"success": True, "matches": matches, "count": len(matches)}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/set-osu-directory")
async def set_osu_directory(data: dict):
    """Set the osu! directory"""
    try:
        path = data.get("path")
        if not path:
            return {"success": False, "error": "No path provided"}

        path_obj = Path(path)
        if not path_obj.exists():
            return {"success": False, "error": "Path does not exist"}

        config.set_osu_directory(str(path_obj))
        return {"success": True, "message": "osu! directory set successfully"}

    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/get-osu-directory")
async def get_osu_directory():
    """Get the current osu! directory"""
    try:
        osu_path = config.get_osu_directory()
        return {"success": True, "path": osu_path}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/api/quick-access")
async def get_quick_access():
    """Get quick access locations including osu! replays folder"""
    try:
        quick_paths = []

        # osu! replays folder
        osu_path = config.get_osu_directory()
        if osu_path:
            replays_path = Path(osu_path) / "Replays"
            if replays_path.exists():
                quick_paths.append(
                    {
                        "name": "osu! Replays",
                        "path": str(replays_path),
                        "type": "directory",
                        "icon": "🎮",
                    }
                )

        # Desktop (common for replays)
        desktop_path = Path.home() / "Desktop"
        if desktop_path.exists():
            quick_paths.append(
                {
                    "name": "Desktop",
                    "path": str(desktop_path),
                    "type": "directory",
                    "icon": "📁",
                }
            )

        # Downloads
        downloads_path = Path.home() / "Downloads"
        if downloads_path.exists():
            quick_paths.append(
                {
                    "name": "Downloads",
                    "path": str(downloads_path),
                    "type": "directory",
                    "icon": "📥",
                }
            )

        return {"success": True, "paths": quick_paths}

    except Exception as e:
        return {"success": False, "error": str(e)}


# Only run this if the file is executed directly
if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)

# Rendering communication


@app.post("/api/render-preview")
async def render_preview(data: dict):
    """Generate a preview frame"""
    try:
        # Extract settings from request
        settings = {
            "width": data.get("width", 1920),
            "height": data.get("height", 1080),
            "fps": data.get("fps", 60),
            "format": data.get("format", "mp4"),
            "bitrate": data.get("bitrate", 8000),
            "key_count": data.get("key_count", 4),
            "note_speed": data.get("note_speed", 20),
            "mods": data.get("mods", []),
            "duration": data.get("duration", 10.0),
        }

        result = await video_renderer.generate_preview(settings)
        return result

    except Exception as e:
        return {"success": False, "error": str(e)}


@app.post("/api/start-render")
async def start_render(data: dict):
    """Start video rendering with hitsound support"""
    try:
        render_id = os.urandom(8).hex()
        replay_path = data.get("replay_path")

        # Get full replay data for hitsound processing
        replay_data = None
        if replay_path:
            from replay_parser import ReplayParser

            parser = ReplayParser(config)
            replay_data = parser.parse_replay(replay_path)

        # Get beatmap and audio info
        beatmap_path = None
        audio_path = data.get("audio_path")

        if replay_data and replay_data.get("beatmap_hash"):
            beatmap_path = parser.find_beatmap_file(replay_data["beatmap_hash"])

            if not audio_path and beatmap_path:
                from video_renderer import VideoRenderer

                temp_renderer = VideoRenderer(config)
                audio_path = temp_renderer.find_audio_file(beatmap_path)

        settings = {
            "width": data.get("width", 1920),
            "height": data.get("height", 1080),
            "fps": data.get("fps", 60),
            "format": data.get("format", "mp4"),
            "bitrate": data.get("bitrate", 8000),
            "key_count": data.get("key_count", 4),
            "note_speed": data.get("note_speed", 20),
            "replay_path": replay_path,
            "audio_path": audio_path,
            "beatmap_path": beatmap_path,
            "replay_data": replay_data,  # Full replay data for hitsounds
        }

        # Start render in background
        asyncio.create_task(render_video_background(render_id, settings))

        return {
            "success": True,
            "render_id": render_id,
            "has_audio": audio_path is not None,
            "has_hitsounds": replay_data is not None,
            "audio_source": audio_path if audio_path else "No audio found",
        }

    except Exception as e:
        return {"success": False, "error": str(e)}


async def render_video_background(render_id: str, settings: Dict[str, Any]):
    """Run render in background"""
    try:
        result = await video_renderer.render_video(render_id, settings)
        print(f"Render completed: {result}")
    except Exception as e:
        print(f"Render failed: {e}")


@app.post("/api/cancel-render")
async def cancel_render(data: dict):
    """Cancel a render"""
    try:
        render_id = data.get("render_id")
        if video_renderer.cancel_render(render_id):
            return {"success": True, "message": "Render cancelled"}
        return {"success": False, "error": "Render not found"}
    except Exception as e:
        return {"success": False, "error": str(e)}


# Skin picker endpoint


@app.get("/api/skins")
async def get_skins():
    """Get available skins"""
    try:
        skins = skin_loader.get_available_skins()
        return {"success": True, "skins": skins}
    except Exception as e:
        return {"success": False, "error": str(e)}


# Generate mockup

# Add this to your main.py for testing


@app.post("/api/render-preview")
async def render_preview(data: dict):
    """Generate a preview frame"""
    try:
        print("Received preview request")

        # Create a simple test image
        import base64
        from io import BytesIO
        from PIL import Image, ImageDraw

        width = data.get("width", 1920)
        height = data.get("height", 1080)

        # Create test image
        img = Image.new("RGB", (width, height), color=(30, 30, 50))
        draw = ImageDraw.Draw(img)

        # Draw some test content
        draw.rectangle([100, 100, width - 100, height - 100], outline="white", width=5)
        draw.text(
            (width // 2 - 200, height // 2 - 50), "BACKEND WORKING!", fill="green"
        )
        draw.text(
            (width // 2 - 150, height // 2),
            f"Resolution: {width}x{height}",
            fill="white",
        )
        draw.text((width // 2 - 100, height // 2 + 50), "Preview Test", fill="yellow")

        # Convert to base64
        buffered = BytesIO()
        img.save(buffered, format="PNG")
        img_str = base64.b64encode(buffered.getvalue()).decode()

        return {"success": True, "preview": img_str, "settings": data}

    except Exception as e:
        return {"success": False, "error": str(e)}

        from fastapi.middleware.cors import CORSMiddleware


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],  # This allows POST
    allow_headers=["*"],
)
