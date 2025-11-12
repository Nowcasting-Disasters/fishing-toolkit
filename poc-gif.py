import time
import tkinter as tk

import PySimpleGUI as sg
from PIL import Image, ImageTk


class GIFPlayer:
    _cache = {}  # Class-level cache to store frames for each GIF

    def __init__(self, gif_path, canvas, canvas_width, canvas_height):
        self.gif_path = gif_path
        self.canvas = canvas
        self.canvas_width = canvas_width
        self.canvas_height = canvas_height
        self.frames = []
        self.frame_delay = 200  # Default delay
        self.current_frame = 0
        self.is_playing = False
        self._load_gif()

    def _load_gif(self):
        """Load and resize the GIF frames, using cache if available."""
        if self.gif_path in GIFPlayer._cache:
            # Load from cache
            cached_data = GIFPlayer._cache[self.gif_path]
            self.frames = cached_data["frames"]
            self.frame_delay = cached_data["frame_delay"]
            print(f"Loaded {self.gif_path} from cache.")
        else:
            # Load and resize frames, then cache them
            print(f"Loading and resizing {self.gif_path}...")
            with Image.open(self.gif_path) as gif:
                frames = []
                for frame in range(gif.n_frames):
                    gif.seek(frame)
                    frame_image = gif.copy()
                    # Resize the frame to fit the canvas
                    frame_resized = frame_image.resize(
                        (self.canvas_width, self.canvas_height), Image.LANCZOS
                    )
                    frames.append(ImageTk.PhotoImage(frame_resized))
                self.frames = frames
                # Cache the frames and delay
                GIFPlayer._cache[self.gif_path] = {
                    "frames": self.frames,
                    "frame_delay": self.frame_delay,
                }
            print(f"Cached {self.gif_path}.")

    def play(self):
        """Start the GIF playback."""
        self.is_playing = True
        self.current_frame = 0

    def stop(self):
        """Stop the GIF playback."""
        self.is_playing = False

    def update_frame(self):
        """Update the current frame on the canvas if playing."""
        if self.is_playing:
            self.canvas.delete("all")
            self.canvas.create_image(
                0, 0, image=self.frames[self.current_frame], anchor=tk.NW
            )
            self.canvas.update()
            self.current_frame = (self.current_frame + 1) % len(
                self.frames
            )  # Loop to the first frame
            return True  # Indicate that the frame was updated
        return False


# PySimpleGUI layout with a Canvas
canvas_width, canvas_height = 500, 400  # Desired canvas size
# layout = [
#     [sg.Canvas(size=(canvas_width, canvas_height), key="-CANVAS-")],
#     [
#         sg.Button("Load GIF", key="-LOAD-"),
#         sg.Button("Start Animation", key="-START-", disabled=True),
#         sg.Button("Stop Animation", key="-STOP-", disabled=True),
#     ],
# ]

layout = [
    [
        sg.TabGroup(
            [
                [
                    sg.Tab(
                        "GIF Player",
                        [
                            [
                                sg.Canvas(
                                    size=(canvas_width, canvas_height), key="-CANVAS-"
                                )
                            ],
                            [
                                sg.Button("Load GIF", key="-LOAD-"),
                                sg.Button(
                                    "Start Animation", key="-START-", disabled=True
                                ),
                                sg.Button(
                                    "Stop Animation", key="-STOP-", disabled=True
                                ),
                            ],
                        ],
                    )
                ]
            ]
        )
    ]
]
# GIFPlayer(r"graphs\phl\2023\gif_KOINU.gif", canvas, canvas_width, canvas_height)
window = sg.Window("GIF Player with Resizing", layout, finalize=True, size=(1000, 900))
canvas = window["-CANVAS-"].TKCanvas
gif_player = None

# Event Loop
while True:
    event, values = window.read(timeout=50)

    if event == sg.WINDOW_CLOSED:
        if gif_player:
            gif_player.stop()  # Ensure playback stops when the window is closed
        break

    if event == "-LOAD-":
        # Allow user to select a GIF file
        gif_path = sg.popup_get_file(
            "Select a GIF file", file_types=(("GIF Files", "*.gif"),)
        )
        if gif_path:
            gif_player = GIFPlayer(gif_path, canvas, canvas_width, canvas_height)
            sg.popup("GIF Loaded Successfully!")
            window["-START-"].update(disabled=False)  # Enable the Start button
            window["-STOP-"].update(
                disabled=True
            )  # Ensure Stop button stays disabled initially
            gif_player.play()

    if event == "-START-":
        if gif_player:
            gif_player.play()
            window["-START-"].update(disabled=True)
            window["-STOP-"].update(disabled=False)

    if event == "-STOP-":
        if gif_player:
            gif_player.stop()
            window["-START-"].update(disabled=False)
            window["-STOP-"].update(disabled=True)

    # Update the frame if animation is playing
    if gif_player and gif_player.update_frame():
        time.sleep(
            gif_player.frame_delay / 1000.0
        )  # Delay in seconds to match frame rate

window.close()
