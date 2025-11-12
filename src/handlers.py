import os
import sys
import threading
import time
import tkinter as tk

import pandas as pd
import PySimpleGUI as sg
from PIL import Image, ImageTk

from config import DEBUG, country_map, cyclone_seasons, gis_path, output_path, root_path
from model_runner import run_r_model
from nowcast import NowcastConfig
from nowcast import main as nowcast_main
from processor import Config, main
from src.logger import get_logger
from src.utils import (
    get_current_simulation_type,
    get_last_run_country,
    get_last_run_cyclone_list,
    get_last_run_year,
    get_scale_value,
    get_size_statistics_tab,
    get_statistics_image_fname,
    resize_image,
    update_current_simulation_type,
    update_last_run_country,
    update_last_run_year,
    update_map_image_path,
    update_scale_value,
    update_table_headers,
)

logger = get_logger(__name__)
RUN_R_PROCESS = os.getenv("RUN_R_MODEL", "False").lower() == "true"
logger.info(f"Run R process: {RUN_R_PROCESS}")


# Function to run the first script with arguments
def run_script(
    country_code, year_selected, overwrite, read_from_file, file_upload_path=None
):
    try:
        # Get the current simulation type
        simulation_type = get_current_simulation_type()

        logger.info(
            f"Running {simulation_type} processor with country: {country_code} "
            f"& year: {year_selected}"
        )
        viirs_path = os.path.join(
            root_path, "viirs", f"{country_code}", f"{year_selected}"
        )

        graphs_path = os.path.join(
            root_path, "graphs", f"{country_code}", f"{year_selected}"
        )
        try:
            os.makedirs(viirs_path, exist_ok=True)
        except Exception as e:
            logger.error(f"Error creating VIIRS directory: {e}")

        try:
            os.makedirs(graphs_path, exist_ok=True)
        except Exception as e:
            logger.error(f"Error creating Graphs directory: {e}")

        t0 = time.perf_counter()

        if simulation_type == "nowcast":
            # Use nowcast script
            input_config = NowcastConfig(
                country=country_code,
                year_selected=int(year_selected),
                cyclone_seasons=cyclone_seasons,
                gis_path=gis_path,
                output_path=output_path,
                viirs_path=viirs_path,
                graphs_path=graphs_path,
                file_upload_path=file_upload_path,
            )
            result = nowcast_main(
                config=input_config,
                overwrite=overwrite,
                debug=DEBUG,
                read_from_file=read_from_file,
                file_upload_path=file_upload_path,
            )
        else:
            # Use historical processor script
            input_config = Config(
                country=country_code,
                year_selected=int(year_selected),
                cyclone_seasons=cyclone_seasons,
                gis_path=gis_path,
                output_path=output_path,
                viirs_path=viirs_path,
                graphs_path=graphs_path,
            )
            result = main(
                config=input_config,
                overwrite=overwrite,
                debug=DEBUG,
                read_from_file=read_from_file,
            )

        t1 = time.perf_counter()
        logger.info(f"Total processing time taken: {t1 - t0:.2f} seconds")
        logger.info(f"{simulation_type.capitalize()} processor output: {result}")

        return "Success!!!", result

    except Exception as e:
        import traceback

        error_traceback = traceback.format_exc()
        logger.error(
            (
                f"An exception occurred while running the {simulation_type} "
                f"script: {e}\n"
                f"Full traceback:\n{error_traceback}"
            ),
            stack_info=True,
        )
        return (
            (
                f"An exception occurred while running the {simulation_type} "
                f"script: {e}\n\n"
                f"Full traceback:\n{error_traceback}"
            ),
            None,
        )


# Function to run the R script via the new Python script
def run_r_script(country_code, year_selected):
    script_path = os.path.join(root_path, "R_model.R")
    r_exec_path = "Rscript"

    if hasattr(sys, "_MEIPASS"):
        r_path = os.path.join(sys._MEIPASS, "R-4.4.1")
        r_exec_path = os.path.join(r_path, "bin", "Rscript.exe")
        script_path = os.path.join(sys._MEIPASS, "R_model.R")

    try:
        # Create graph directory before running the R script
        graphs_path = os.path.join(
            root_path, "graphs", f"{country_code}", f"{year_selected}"
        )
        try:
            os.makedirs(graphs_path, exist_ok=True)
        except Exception as e:
            logger.error(f"Error creating graphs directory: {e}")

        run_r_model(r_exec_path, script_path, country_code, year_selected, root_path)
        image_path = os.path.join(
            graphs_path, "hierlasso_boats_fishing_model_plot_all_grounds.png"
        )
        if os.path.exists(image_path):
            return "success", image_path
        else:
            return "R script failed", None

    except Exception as e:
        logger.error(f"An exception occurred while running the R script: {e}")
        return f"An exception occurred while running the R script: {e}"


# Function to simulate a loading animation
def loading_animation(window, stop_event):
    animation_frames = ["-", "\\", "|", "/"]
    i = 0
    while not stop_event.is_set():
        window["loading_text"].update(
            f"Processing... {animation_frames[i % len(animation_frames)]}"
        )
        i += 1
        time.sleep(0.1)
    window["loading_text"].update("")


# Function to run the background task
def run_background_task(
    window,
    country_code,
    year_selected,
    overwrite,
    stop_event,
    read_from_file,
    file_upload_path=None,
):
    output, map_path = run_script(
        country_code, year_selected, overwrite, read_from_file, file_upload_path
    )
    r_image_path = None
    if map_path and RUN_R_PROCESS:
        r_output, r_image_path = run_r_script(country_code, year_selected)
    stop_event.set()  # Stop the loading animation
    window.write_event_value("task_done", (output, map_path, stop_event, r_image_path))


# Function to update the image on the canvas
def update_image_on_canvas(canvas, image_path, scale=1.0):
    img = Image.open(image_path)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    img_tk = ImageTk.PhotoImage(img)

    # cfg = canvas.config()
    # logger.info(f"Width: {cfg['width']}, Height: {cfg['height']}")
    # Update canvas size based on image dimensions
    # canvas.config(width=img.width, height=img.height)

    canvas.create_image(0, 0, anchor=tk.NW, image=img_tk)
    canvas.image = img_tk  # Keep a reference to avoid garbage collection
    canvas.config(scrollregion=canvas.bbox(tk.ALL))


# Event handlers for mouse events
def on_mouse_wheel(event, canvas, image_path):
    if event.state & 0x0004:  # Check if Ctrl key is pressed
        zoom(event, canvas, image_path)
    else:
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


def on_mouse_drag(event, canvas):
    canvas.scan_dragto(event.x, event.y, gain=1)


def on_mouse_click(event, canvas):
    canvas.scan_mark(event.x, event.y)


# Zoom function
def zoom(event, canvas, image_path):
    # global SCALE
    if event.delta > 0:
        update_scale_value(get_scale_value() * 1.1)
        # SCALE *= 1.1
    else:
        update_scale_value(get_scale_value() / 1.1)
        # SCALE /= 1.1
    update_image_on_canvas(canvas, image_path, get_scale_value())


# Function to reset zoom level and position
def reset_zoom(canvas, image_path):
    if not image_path:
        return
    update_scale_value(1.0)
    img = Image.open(image_path)

    # Get the canvas size
    canvas_width = canvas.winfo_width()
    canvas_height = canvas.winfo_height()

    # Resize the image to fit the canvas size
    img_resized = img.resize((canvas_width, canvas_height), Image.LANCZOS)
    img_tk = ImageTk.PhotoImage(img_resized)

    # Update canvas with the resized image
    canvas.create_image(0, 0, anchor=tk.NW, image=img_tk)
    canvas.image = img_tk  # Keep a reference to avoid garbage collection
    canvas.config(scrollregion=canvas.bbox(tk.ALL))
    canvas.xview_moveto(0)
    canvas.yview_moveto(0)


def create_table(headers, data, visible=True):
    # Create the table
    row = [
        sg.Table(
            values=data,
            headings=headers,
            auto_size_columns=False,
            justification="center",
            num_rows=10,
            key="-TABLE-",
            enable_click_events=True,
            visible=visible,
            expand_x=True,
            expand_y=True,
            vertical_scroll_only=False,
        )
    ]
    return row


def handle_run_button_click(window, values):
    """Handle the Run button click event: set up, disable UI, and start background tasks."""  # noqa E501
    display_country = values["country_combo"]
    country_code = country_map[display_country]
    year_selected = values["year_combo"]
    overwrite = values.get("overwrite_checkbox", False)
    read_from_file = values.get("read_checkbox", False)

    # Get file upload path for nowcast mode
    file_upload_path = values.get("file_upload_input", None)

    # Determine simulation type from radio button selection
    simulation_type = (
        "historical" if values.get("historical_radio", False) else "nowcast"
    )

    update_last_run_country(country_code)
    update_last_run_year(year_selected)
    update_current_simulation_type(simulation_type)

    # Disable the elements and start loading animation
    window["run_button"].update(disabled=True, button_color=("white", "gray"))
    window["reset_zoom_button"].update(disabled=True)
    window["country_combo"].update(disabled=True)
    window["year_combo"].update(disabled=True)
    window["overwrite_checkbox"].update(disabled=True)
    # window["stats_grounds_combo"].update(disabled=True)
    window["gif_cyclone_combo"].update(disabled=True)
    stop_event = threading.Event()

    # Start threads for animation and background task
    threading.Thread(
        target=loading_animation, args=(window, stop_event), daemon=True
    ).start()
    threading.Thread(
        target=run_background_task,
        args=(
            window,
            country_code,
            year_selected,
            overwrite,
            stop_event,
            read_from_file,
            file_upload_path,
        ),
        daemon=True,
    ).start()


def handle_task_done(canvas, window, values):
    """Handle the task completion event, update the UI with map and stats images."""

    output, map_path, stop_event, r_image_path = values["task_done"]
    if (
        not map_path
        or not os.path.exists(map_path)
        or (RUN_R_PROCESS and (not r_image_path or not os.path.exists(r_image_path)))
    ):
        sg.popup_error(f"Runtime Error: {output}", title="Error", keep_on_top=True)
        reset_ui(window, values)
        return

    logger.info(f"Output: {output}")
    logger.info(f"Map path: {map_path}")

    # Stop the loading animation
    stop_event.set()

    # Clear the loading text
    window["loading_text"].update("")
    # window.read(timeout=0)  # Refresh the window

    # Display the map image if available
    if map_path and os.path.exists(map_path):
        # Check if this is a nowcast run
        simulation_type = get_current_simulation_type()

        if simulation_type == "nowcast":
            # For nowcast, update the map tab with the nowcast map
            update_map_image_path(map_path)
            update_image_on_canvas(canvas, map_path, get_scale_value())
            update_map_text("map_paragraph1", window)
            update_map_text("map_paragraph2", window)
            logger.info(f"Nowcast map displayed: {map_path}")
        else:
            # For historical, update the map tab as usual
            update_map_image_path(map_path)
            update_image_on_canvas(canvas, map_path, get_scale_value())
            update_map_text("map_paragraph1", window)
            update_map_text("map_paragraph2", window)
            logger.info(f"Historical map displayed: {map_path}")
    else:
        sg.popup("Runtime Error", title="Error", keep_on_top=True)
        reset_ui(window, values)
        return

    if RUN_R_PROCESS and r_image_path and os.path.exists(r_image_path):
        # num_grounds = get_last_run_num_grounds()
        # grounds_list = ["All Grounds"] + [f"Ground_{i}" for i in range(num_grounds)]
        # window["stats_grounds_combo"].update(values=grounds_list)
        # window["stats_grounds_combo"].update(value="All Grounds")
        update_stats_text(window)

        element_width, element_height = get_size_statistics_tab(window)
        # Resize the image and get the path to the resized image
        resized_image_path = resize_image(r_image_path, (element_width, element_height))
        logger.info(f"Resized image path: {resized_image_path}")
        # Update the statistics_image element with the resized image
        window["statistics_image"].update(filename=resized_image_path)

    # Clear the existing table widget
    for element in window["-ROW_PANEL-"].Widget.winfo_children():
        element.destroy()

    country_code = get_last_run_country()
    year_selected = get_last_run_year()
    csv_path = os.path.join(
        root_path, "output", f"{country_code}_boatdiff2_{year_selected}.csv"
    )
    # Check if the CSV file exists
    if not os.path.exists(csv_path):
        logger.error(f"Summary table CSV not found: {csv_path}")
        raise FileNotFoundError(f"Summary table CSV not found: {csv_path}")

    # Read the CSV file into rows and headers
    boat_diff_df = pd.read_csv(csv_path, keep_default_na=False)
    table_data = boat_diff_df.values.tolist()  # Convert DataFrame to list of lists
    headers = boat_diff_df.columns.tolist()  # Extract headers
    update_table_headers(headers)

    window.extend_layout(window["-ROW_PANEL-"], [create_table(headers, table_data)])

    # Enable the Explore Data button now that we have data
    window["-EXPLORE_DATA_BTN-"].update(disabled=False)

    # Set cyclone dropdown for GIF tab
    cyclone_list = get_last_run_cyclone_list()
    if DEBUG:
        # Hardcoded demo 2023 cyclones
        cyclone_list = ["Doksuri", "Jelawat", "Koinu", "Saola", "Talim"]
    window["gif_cyclone_combo"].update(values=cyclone_list)
    update_gif_text(window)

    # Re-enable the Run button
    reset_ui(window, values)


def handle_cyclone_combo_change(window, values, root_path):
    """Handle the cyclone combo change event: update the statistics image."""
    statistic = values["stats_grounds_combo"]
    country_code = get_last_run_country()
    year_selected = get_last_run_year()

    stat = "all"
    if statistic != "All Grounds":
        stat = statistic

    image_fname = get_statistics_image_fname(stat)
    if not image_fname:
        logger.warning("No statistics image filename found.")
        window["statistics_image"].update(filename=None)
        return

    image_path = os.path.join(
        root_path, "graphs", country_code, year_selected, image_fname
    )
    logger.info(f"Displaying image: {image_path}")

    if not os.path.exists(image_path):
        logger.warning(f"Image file does not exist: {image_path}")
        window["statistics_image"].update(filename=None)
        return

    update_stats_text(window)
    try:
        element_width, element_height = get_size_statistics_tab(window)
        # Resize the image and get the path to the resized image
        resized_image_path = resize_image(image_path, (element_width, element_height))
        logger.info(f"Resized image path: {resized_image_path}")
        # Update the statistics_image element with the resized image
        window["statistics_image"].update(filename=resized_image_path)
    except Exception as e:
        # Log the exception and update the image to None to handle the error gracefully
        logger.exception(f"Error updating statistics image: {e}", stack_info=True)
        window["statistics_image"].update(filename=None)


def handle_gif_combo_change(window, values, root_path):
    """Handle the gif combo change event: update the gif image."""
    country_code = get_last_run_country()
    year_selected = get_last_run_year()
    cyclone = values["gif_cyclone_combo"]
    gif_fname = f"gif_{cyclone}.gif"
    gif_path = os.path.join(root_path, "graphs", country_code, year_selected, gif_fname)
    logger.info(f"Displaying gif: {gif_path}")

    if not os.path.exists(gif_path):
        logger.warning(f"Gif file does not exist: {gif_path}")
        window["gif_image"].update(filename=None)
        return

    canvas_width = min(window["gif_canvas"].TKCanvas.winfo_width(), 680)
    canvas_height = min(window["gif_canvas"].TKCanvas.winfo_height(), 510)
    gif_player = GIFPlayer(
        gif_path, window["gif_canvas"].TKCanvas, canvas_width, canvas_height
    )
    return gif_player


def reset_ui(window, values=None):
    """Reset UI elements after an error occurs."""
    logger.info("Resetting UI elements")
    window["run_button"].update(
        disabled=False, button_color=("white", sg.DEFAULT_BUTTON_COLOR[1])
    )
    window["reset_zoom_button"].update(disabled=False)
    window["country_combo"].update(disabled=False)

    # Only enable year_combo if nowcast_radio is not selected
    if values is None or not values.get("nowcast_radio", False):
        window["year_combo"].update(disabled=False)

    window["overwrite_checkbox"].update(disabled=False)
    # window["stats_grounds_combo"].update(disabled=False)
    window["loading_text"].update("")
    window["gif_cyclone_combo"].update(disabled=False)
    window["-RESET_TABLE_BTN-"].update(disabled=False)
    window["-EXPLORE_DATA_BTN-"].update(disabled=True)


def update_stats_text(window):
    # Update paragraph text
    window["stats_paragraph_1"].update(
        "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod tempor incididunt ut labore et dolore magna aliqua."  # noqa E501
    )
    window["stats_paragraph_2"].update(
        "Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo consequat."  # noqa E501
    )


def update_gif_text(window):
    # Update paragraph text
    window["gif_paragraph"].update(
        "The map shows blue points representing fishing boats and red points indicating the typhoon locations, with green dashed lines outlining the identified main fishing grounds. The animated visualization captures the movement and distribution of both boats and typhoons over time, providing a clear view of their spatial dynamics and interactions."  # noqa E501
    )


def update_map_text(key, window):
    paragraph_mapping = {
        "map_paragraph1": "The Visible Infrared Imaging Radiometer Suite,  operated by NASA and NOAA, is a dataset that detects bright lights emitted by fishing boats using an advanced algorithm that analyzes radiance intensity and spatial sharpness. The dataset is clipped to the country's maritime exclusive economic zone to focus solely on fishing activity within these boundaries.",  # noqa E501
        "map_paragraph2": "For analysis, only data during the typhoon season (e.g., June to December for the Philippines) is considered, while dates affected by typhoons are excluded to establish a baseline of fishing grounds. Kernel Density Estimation is then applied to identify and visualize areas of concentrated fishing activity.",  # noqa E501
    }
    window[key].update(paragraph_mapping[key])


class GIFPlayer:
    _cache: dict[str, list] = {}

    def __init__(self, gif_path, canvas, canvas_width, canvas_height):
        self.gif_path = gif_path
        self.canvas = canvas
        self.canvas_width = canvas_width
        self.canvas_height = canvas_height
        self.frames = []
        self.frame_delay = 400  # Default delay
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
            logger.info(f"Loaded {self.gif_path} from cache.")
        else:
            # Load and resize frames, then cache them
            logger.info(f"Loading and resizing {self.gif_path}...")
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
            logger.info(f"Cached {self.gif_path}.")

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
