import json
import os
from pathlib import Path


class Config:
    def __init__(self):
        self.config_file = "config.json"
        self.load_config()

    def load_config(self):
        if os.path.exists(self.config_file):
            with open(self.config_file, "r") as f:
                self.data = json.load(f)
        else:
            self.data = {
                "osu_directory": "",
                "default_paths": [
                    "C:/",
                    "D:/",
                    f"C:/Users/{os.getenv('USERNAME', 'User')}",
                ],
            }
            self.save_config()

    def save_config(self):
        with open(self.config_file, "w") as f:
            json.dump(self.data, f, indent=2)

    def set_osu_directory(self, path):
        self.data["osu_directory"] = path
        self.save_config()

    def get_osu_directory(self):
        return self.data.get("osu_directory", "")

    def get_default_paths(self):
        return self.data.get("default_paths", [])
