# flake8: noqa E402
import ctypes
import gc
import json
import os
import platform
import random
import sys
import time
import tkinter as tk

import geopandas as gpd
import pandas as pd
import PySimpleGUI as sg
import webview
from dotenv import load_dotenv
from PIL import Image, ImageTk
from shapely.geometry import Point

load_dotenv()
root_assets_dir = os.path.dirname(os.path.abspath("__file__"))
root_data_dir = root_assets_dir
if hasattr(sys, "_MEIPASS"):
    # When running as a bundled executable
    root_assets_dir = sys._MEIPASS
    root_data_dir = os.path.join(root_assets_dir, "..")
    os.environ["GDAL_DATA"] = os.path.join(root_assets_dir, "fiona", "gdal_data")
    os.environ["PROJ_LIB"] = os.path.join(root_assets_dir, "rasterio", "proj_data")

    # Print the values of the environment variables
    print(f"GDAL_DATA: {os.environ['GDAL_DATA']}")
    print(f"PROJ_LIB: {os.environ['PROJ_LIB']}")

from config import (  # noqa: E402
    DEBUG,
    MAX_HEIGHT,
    MAX_WIDTH,
    country_map,
    gis_path,
    root_path,
)
from src.handlers import (  # noqa: E402
    create_table,
    handle_cyclone_combo_change,
    handle_gif_combo_change,
    handle_run_button_click,
    handle_task_done,
    on_mouse_click,
    on_mouse_drag,
    on_mouse_wheel,
    reset_ui,
    reset_zoom,
)
from src.logger import get_logger  # noqa: E402
from src.utils import get_map_image_path, get_table_headers  # noqa: E402

logger = get_logger(__name__)
logger.info(f"Running application in DEMO mode: {DEBUG}")


# Initialize DPI awareness for Windows
def init_dpi_awareness():
    """Initialize DPI awareness settings for Windows to ensure consistent rendering."""
    if platform.system() == "Windows":
        try:
            # Try to make the application DPI aware
            # Process-wide DPI awareness (Windows 8.1+)
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # 1 = System DPI aware
            logger.info("Set process DPI awareness to system-aware")
        except Exception as e:
            # Fallback for older Windows versions
            try:
                # This is for older versions of Windows (Vista through 8.0)
                ctypes.windll.user32.SetProcessDPIAware()
                logger.info("Set process as DPI aware (legacy method)")
            except Exception as e2:
                logger.warning(f"Could not set DPI awareness: {e}, {e2}")


# Initialize DPI awareness at startup
init_dpi_awareness()

# Get the screen width and height
screen_width, screen_height = sg.Window.get_screen_size()

# Define the proportions
width_percentage = 0.8
height_percentage = 0.8

# Calculate the dimensions
WIDTH = min(int(screen_width * width_percentage), MAX_WIDTH)
HEIGHT = min(int(screen_height * height_percentage), MAX_HEIGHT)

logger.info(f"Setting window size to {WIDTH}x{HEIGHT}")


def load_image(filename, size=(200, 200)):
    try:
        img = Image.open(filename)
        img.thumbnail(size)  # Resize the image to fit nicely
        return ImageTk.PhotoImage(img)
    except Exception as e:
        sg.popup_error(f"Error loading image: {e}")
        return None


CURRENT_YEAR = time.localtime().tm_year

# Set global font configuration
sg.set_options(font=("Helvetica", 14))

# Define the layout for the tabs
tab1_layout = [
    [
        sg.Button(
            "Reset Zoom",
            key="reset_zoom_button",
            button_color=("black", "lightgrey"),
            font=("Helvetica", 8, "bold"),
        )
    ],
    [
        sg.Text(
            "Tip: Use Ctrl+Mouse Wheel to zoom",
            text_color="#D3D3D3",
            font=("Helvetica", 8, "italic"),
        )
    ],
    [
        sg.Column(
            [
                [
                    sg.Canvas(
                        key="map_canvas",
                        background_color="white",
                        expand_x=True,
                        expand_y=True,
                    )
                ]
            ],
            pad=(0, 0),
            expand_y=True,
            expand_x=True,
        ),
        sg.Column(
            [
                [
                    sg.Text(
                        "",
                        key="map_paragraph1",
                        expand_y=True,
                        expand_x=True,
                        size=(35, None),
                        justification="left",
                        pad=(0, (0, 5)),
                    )
                ],
                [
                    sg.Text(
                        "",
                        key="map_paragraph2",
                        expand_y=True,
                        expand_x=True,
                        size=(35, None),
                        justification="left",
                        pad=(0, (5, 0)),
                    )
                ],
            ],
            pad=(10, 0),
            expand_y=True,
            expand_x=True,
            size=(WIDTH // 3, HEIGHT),  # Set text column to 1/3 of the tab width
            element_justification="left",  # Ensure elements are tightly packed
        ),
    ],
]
tab2_layout = [
    # Add buttons row above the table
    [
        sg.Button(
            "Explore Data",
            key="-EXPLORE_DATA_BTN-",
            button_color=("white", "#3498db"),
            font=("Helvetica", 8, "bold"),
            disabled=False,
            tooltip="Explore the data in a new window",
        ),
        sg.Button(
            "Reset Table",
            key="-RESET_TABLE_BTN-",
            button_color=("black", "lightgrey"),
            font=("Helvetica", 8, "bold"),
            disabled=True,
        ),
    ],
    [
        sg.Column(
            [create_table([], [], False)],
            key="-ROW_PANEL-",
            expand_x=True,
            expand_y=True,
            # size=(600, 400),  # Adjust size as needed
        )
    ],
]

tab3_layout = [
    [
        sg.Text("Select Typhoon:"),
        sg.Combo(
            [],
            default_value="",
            key="gif_cyclone_combo",
            readonly=True,
            enable_events=True,
        ),
    ],
    [
        sg.Column(
            [
                [
                    sg.Canvas(
                        key="gif_canvas",
                        background_color="white",
                        expand_x=True,
                        expand_y=True,
                    )
                ],
                [
                    sg.Button(
                        "Start Animation", key="-START-", disabled=True, pad=(5, 0)
                    ),
                    sg.Button(
                        "Stop Animation", key="-STOP-", disabled=True, pad=(5, 0)
                    ),
                ],
            ],
            pad=(0, 0),
            expand_y=True,
            expand_x=True,
        ),
        sg.Column(
            [[sg.Text("", size=(30, 20), key="gif_paragraph")]],
            pad=(10, 0),
        ),
    ],
]

tab_group_layout = [
    [sg.Tab("Map", tab1_layout, key="tab_map", expand_x=True, expand_y=True)],
    [
        sg.Tab(
            "Summary Table",
            tab2_layout,
            key="tab_summary_table",
            expand_x=True,
            expand_y=True,
        )
    ],
    [
        sg.Tab(
            "Fishing Activity",
            tab3_layout,
            key="tab_fishing_activity",
            expand_x=True,
            expand_y=True,
            pad=(0, 0),
        )
    ],
]

# Define the layout
# fmt: off
# Define the layout with an optional checkbox for local environments
layout = [
    [
        sg.Text("Select Country:"),
        sg.Combo(sorted(list(country_map.keys())), default_value="Philippines", key="country_combo", readonly=True),
        sg.Push(),
        sg.Image(data="", pad=(0, 0), key="logo_image")  # Add the logo image
    ],
    [
        sg.Text("Simulation Type:"),
        sg.Radio("Historical", "RADIO1", enable_events=True, key="historical_radio", default=True, tooltip="Select this option to run the historical simulation."),
        sg.Radio("Nowcast", "RADIO1", enable_events=True, key="nowcast_radio", tooltip="Select this option to run the now-cast simulation.")
    ],
    [
        sg.Text("Select Year:"),
        sg.Combo([str(year) for year in range(CURRENT_YEAR-1, 2011, -1)], default_value="2024", key="year_combo", readonly=True, disabled=True)
    ],
    [
        sg.pin(sg.Text("Typhoon Track Shapefile (Optional):", key="file_upload_text", visible=False)),
    ],
    [
        sg.pin(sg.Input(key="file_upload_input", visible=False)),
        sg.pin(sg.FileBrowse("Upload Track", key="file_upload_browse", visible=False, file_types=(("Shapefile", "*.shp"),), target="file_upload_input")),
        sg.pin(sg.Button("Create Track", key="create_track", visible=False, button_color=("white", "#28a745")))
    ],
    [
        sg.Checkbox("Overwrite downloaded VIIRS data?", default=False, key="overwrite_checkbox",
                    tooltip="This will prevent re-downloading of existing VIIRS data locally.", disabled=True)
    ],
]

# Conditionally add checkbox if environment is local
# if os.getenv("ENV") == "local":
layout.append([sg.Checkbox("Read filtered cyclone tracks from existing file?", default=False, key="read_checkbox", tooltip="Check this box ONLY IF you already have a processed IBTrACS locally. ", disabled=True)])  # noqa E501
# Add remaining elements to the layout
layout += [
    [sg.Button("Run", key="run_button", size=(8, 1), disabled=True, disabled_button_color=('white', 'grey')), sg.Button("Exit", key="exit_button", size=(8, 1), button_color=("white", "#8B0000")), sg.Button("Open Data Folder", key="open_data_folder")],  # noqa E501
    [sg.Text("", key="loading_text")],
    [sg.TabGroup(tab_group_layout, enable_events=True, key="tab_group", expand_x=True, expand_y=True)],  # noqa E501
]
# fmt: on

# Create the window
window = sg.Window(
    "Fishing and Cyclone: Country Case Studies",
    layout,
    size=(WIDTH, HEIGHT),
    resizable=True,
    finalize=True,
)

# Initialize user data storage for webview integration
window.user_data = {}

# Initialize simulation type to match the default radio button selection
from src.utils import update_current_simulation_type

update_current_simulation_type("historical")

# Set the custom icon
window.set_icon(os.path.join(root_assets_dir, "app.ico"))

# Set the custom icon for popups
sg.set_options(icon=os.path.join(root_assets_dir, "app.ico"))

# Load the logo image
logo_image = load_image(os.path.join(root_assets_dir, "logo.jpg"), size=(200, 200))
window["logo_image"].update(data=logo_image)

# Get the tkinter canvas elements
map_canvas_element = window["map_canvas"].TKCanvas
gif_canvas_element = window["gif_canvas"].TKCanvas

# Create a tkinter canvas and add scrollbars
canvas = tk.Canvas(map_canvas_element, width=WIDTH * 0.6)
hbar = tk.Scrollbar(map_canvas_element, orient=tk.HORIZONTAL, command=canvas.xview)
vbar = tk.Scrollbar(map_canvas_element, orient=tk.VERTICAL, command=canvas.yview)
canvas.config(xscrollcommand=hbar.set, yscrollcommand=vbar.set)
hbar.pack(side=tk.BOTTOM, fill=tk.X)
vbar.pack(side=tk.RIGHT, fill=tk.Y)
canvas.pack(side=tk.LEFT, expand=True, fill=tk.BOTH)

# Bind mouse events to the canvas
canvas.bind("<ButtonPress-1>", lambda event: on_mouse_click(event, canvas))
canvas.bind("<B1-Motion>", lambda event: on_mouse_drag(event, canvas))
canvas.bind(
    "<MouseWheel>", lambda event: on_mouse_wheel(event, canvas, get_map_image_path())
)
# canvas.bind("<Control-MouseWheel>", lambda event: zoom(event, canvas))


def get_resource_path(filename):
    """Get the resource path for a file, handling both development and bundled environments."""
    if hasattr(sys, "_MEIPASS"):
        # PyInstaller bundle
        return os.path.join(sys._MEIPASS, filename)
    else:
        # Development environment
        return os.path.join(os.path.dirname(__file__), filename)


class TableViewerApi:
    """API class for webview table communication."""

    def __init__(self, window):
        self.window = window
        self._current_csv_path = None

    def get_table_html(self):
        """Load and return the HTML template with current data."""
        try:
            # Read the HTML template
            html_path = get_resource_path("static/table.html")
            with open(html_path, encoding="utf-8") as f:
                template = f.read()

            # If we have current CSV data, inject it
            if self._current_csv_path and os.path.exists(self._current_csv_path):
                csv_data = self._load_csv_data()
                js_code = self._generate_table_js(csv_data)

                # Inject the JavaScript code
                template = template.replace(
                    "// Initialize on page load",
                    f"{js_code}\n        // Initialize on page load",
                )

            return template

        except Exception as e:
            logger.error(f"Error loading table HTML: {e}")
            return "<html><body><h1>Error loading table</h1></body></html>"

    def _load_csv_data(self):
        """Load CSV data from the current path."""
        try:
            with open(self._current_csv_path, encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            logger.error(f"Error loading CSV data: {e}")
            return ""

    def _generate_table_js(self, csv_data):
        """Generate JavaScript code to populate the table with CSV data."""
        try:
            # Parse CSV data
            lines = csv_data.strip().split("\n")
            if len(lines) < 2:
                return "typhoonData = [];"

            headers = lines[0].split(",")
            ave_daily_boats = lines[1].split(",") if len(lines) > 1 else []

            # Generate data rows
            js_data = []
            for i, line in enumerate(lines[2:], start=2):
                values = line.split(",")
                if len(values) >= len(headers):
                    row_data = {
                        "typhoon": values[0] if len(values) > 0 else "",
                        "speed": values[1] if len(values) > 1 else "",
                        "dateRange": values[2] if len(values) > 2 else "",
                    }

                    # Add ground data dynamically
                    for j in range(3, len(values), 2):
                        ground_num = (j - 3) // 2
                        if j < len(values):
                            row_data[f"g{ground_num}Distance"] = values[j]
                        if j + 1 < len(values):
                            row_data[f"g{ground_num}Diff"] = values[j + 1]

                    js_data.append(row_data)

            # Generate header cells
            header_cells = []
            sub_header_cells = []

            header_cells.extend(
                [
                    '<th class="typhoon-name" rowspan="2" data-col="typhoon">Typhoon</th>',
                    '<th class="speed" rowspan="2" data-col="speed">Ave. Storm Speed <br>(knot)</th>',
                    '<th class="date-range" rowspan="2" data-col="dateRange">Date Range</th>',
                ]
            )

            # Ground columns
            for j in range(3, len(headers), 2):
                ground_num = (j - 3) // 2
                ave_boats_idx = j + 1
                ave_boats = (
                    ave_daily_boats[ave_boats_idx]
                    if ave_boats_idx < len(ave_daily_boats)
                    else ""
                )

                header_cells.append(
                    f'<th colspan="2">Ground {ground_num} ({ave_boats} average daily boats)</th>'
                )
                sub_header_cells.extend(
                    [
                        f'<th class="distance" data-col="g{ground_num}Distance">Distance (km)</th>',
                        f'<th class="diff" data-col="g{ground_num}Diff">Boat Diff%</th>',
                    ]
                )

            return f"""
                // Update table headers dynamically
                const thead = document.querySelector('#typhoonTable thead');
                if (thead) {{
                    thead.innerHTML = `
                        <tr>
                            {''.join(header_cells)}
                        </tr>
                        <tr>
                            {''.join(sub_header_cells)}
                        </tr>
                    `;
                }}

                // Set up global variables
                typhoonData = {json.dumps(js_data)};
                aveDailyBoats = {json.dumps(ave_daily_boats)};

                // Detect ground columns dynamically
                groundColumns = [];
                if (typhoonData.length > 0) {{
                    const firstRow = typhoonData[0];
                    for (let i = 0; i < 20; i++) {{
                        const distKey = `g${{i}}Distance`;
                        const diffKey = `g${{i}}Diff`;
                        if (distKey in firstRow || diffKey in firstRow) {{
                            groundColumns.push({{
                                number: i,
                                distanceKey: distKey,
                                diffKey: diffKey
                            }});
                        }}
                    }}
                }}

                // Populate the table with data
                populateTable();
                calculateStats();
                addSortListeners();
                updateFileStatus('Current Analysis Data');
            """
        except Exception as e:
            logger.error(f"Error generating table JS: {e}")
            return "typhoonData = [];"

    def set_csv_path(self, csv_path):
        """Set the current CSV path for the table."""
        self._current_csv_path = csv_path

    def open_csv_dialog(self):
        """Open a file dialog to select a CSV file."""
        try:
            import webview

            window = webview.windows[0]
            result = window.create_file_dialog(
                webview.OPEN_DIALOG,
                directory=os.path.abspath("."),
                file_types=("CSV Files (*.csv)", "All files (*.*)"),
            )
            if result:
                self.load_csv(result[0])
        except Exception as e:
            logger.exception(f"Error opening CSV dialog: {e}")

    def load_csv(self, path):
        """Load a CSV file and update the table."""
        try:
            import webview

            # Update the current CSV path
            self._current_csv_path = path

            # Get the webview window
            window = webview.windows[0]

            # Read the CSV file as text and escape for JS
            with open(path, encoding="utf-8") as f:
                csv_text = (
                    f.read()
                    .replace("\\", "\\\\")
                    .replace("'", "\\'")
                    .replace("\n", "\\n")
                )

            # Send the CSV text to JS to update the table
            window.evaluate_js(f"window.loadCSVData('{csv_text}')")
            window.evaluate_js(f"updateFileStatus('{os.path.basename(path)}');")

            logger.info(f"Loaded CSV file: {path}")
            return self.get_table_html()

        except Exception as e:
            logger.exception(f"Error loading CSV file: {e}")
            return None


class TrackCreatorApi:
    """API class for webview track creation communication."""

    def __init__(self, window):
        self.window = window
        self._track_path = None

    def save_track(self, track_data):
        """Save the track data as a shapefile with point attributes."""
        try:
            # Ensure gis directory exists
            os.makedirs(gis_path, exist_ok=True)

            track_json = json.loads(track_data)
            if track_json["points"]:
                # Create lists to store point data
                geometries = []
                years = []
                months = []
                days = []
                hours = []
                minutes = []
                cyclone_speeds = []
                wind_speeds = []
                iso_times = []
                names = []

                # Process all points
                for point_data in track_json["points"]:
                    coords = point_data["coordinates"]
                    point = Point(coords[0], coords[1])  # lon, lat
                    geometries.append(point)

                    # Parse datetime and separate into components
                    from datetime import datetime

                    dt = datetime.fromisoformat(
                        point_data["date_time"].replace("T", " ")
                    )
                    years.append(dt.year)
                    months.append(dt.month)
                    days.append(dt.day)
                    hours.append(dt.hour)
                    minutes.append(dt.minute)

                    cyclone_speeds.append(point_data["cyclone_spd"])
                    wind_speeds.append(point_data["wind_spd"])
                    iso_times.append(point_data["date_time"])
                    names.append("Track 1")

                # Create a GeoDataFrame with all point data
                gdf = gpd.GeoDataFrame(
                    {
                        "geometry": geometries,
                        "year": years,
                        "month": months,
                        "day": days,
                        "hour": hours,
                        "minute": minutes,
                        "NAME": names,
                        "STORM_SPD": cyclone_speeds,
                        "USA_WIND": wind_speeds,
                        "ISO_TIME": iso_times,
                    },
                    crs="EPSG:4326",
                )

                # Add explicit LAT and LON columns from geometry
                gdf["LAT"] = gdf.geometry.y
                gdf["LON"] = gdf.geometry.x

                # Save as shapefile
                output_path = os.path.join(gis_path, "typhoon_track_points.shp")
                gdf.to_file(output_path)
                self._track_path = output_path
                logger.info(f"Track saved to: {output_path}")
                return output_path
        except Exception as e:
            print(f"Error saving track: {e}")
            return None
        return None

    def update_track_path(self, path):
        """Update the track path in the main window."""
        if self.window:
            self.window.write_event_value("-UPDATE_TRACK_PATH-", path)


def create_track_window():
    """Create a webview window for track drawing."""
    try:
        api = TrackCreatorApi(window)
        html_path = get_resource_path("static/track_drawer.html")
        if not os.path.exists(html_path):
            sg.popup_error(f"Could not find track_drawer.html at {html_path}")
            return

        # Save the current window size, position, and state before hiding
        window_location = window.CurrentLocation()
        window_size = window.size
        window_maximized = (
            window.TKroot.state() == "zoomed"
        )  # Check if window is maximized

        # Save the current DPI awareness context
        try:
            # Get the DPI awareness of the current process (Windows only)
            if platform.system() == "Windows":
                # Define the DPI awareness context values
                DPI_AWARENESS_CONTEXT_UNAWARE = -1
                DPI_AWARENESS_CONTEXT_SYSTEM_AWARE = -2
                DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE = -3
                DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4

                # Get current DPI awareness
                awareness = ctypes.windll.user32.GetThreadDpiAwarenessContext()
                logger.info(f"Current DPI awareness context: {awareness}")
        except Exception as e:
            logger.exception(f"Error checking DPI awareness: {e}")

        # Store these values in the window's user_data for safekeeping
        window.user_data.update(
            {
                "prev_location": window_location,
                "prev_size": window_size,
                "prev_maximized": window_maximized,
            }
        )

        logger.info(
            f"Saving window properties - Size: {window_size}, Location: {window_location}, Maximized: {window_maximized}"
        )

        # Hide the main window while the webview is open
        window.hide()

        # Create and start the webview window
        webview.create_window(
            "Draw Typhoon Track", html_path, js_api=api, width=WIDTH, height=HEIGHT
        )
        webview.start()

        # Show the main window again after webview closes
        window.un_hide()

        # Try to ensure the window is using the same DPI awareness as before
        if platform.system() == "Windows":
            try:
                # Force a redraw of the window to ensure proper DPI scaling
                window.refresh()
                # Explicitly set DPI scaling behavior
                ctypes.windll.shcore.SetProcessDpiAwareness(1)  # 1 = System DPI aware
            except Exception as e:
                logger.exception(f"Error setting DPI awareness: {e}")

        # Restore the original window properties
        if window.user_data.get("prev_maximized", False):
            # If window was maximized before, maximize it again
            window.maximize()
            logger.info("Restoring maximized state")
        else:
            # Otherwise restore the exact size and position
            prev_size = window.user_data.get("prev_size", (WIDTH, HEIGHT))
            prev_location = window.user_data.get("prev_location", (0, 0))
            geometry_string = (
                f"{prev_size[0]}x{prev_size[1]}+{prev_location[0]}+{prev_location[1]}"
            )
            logger.info(f"Restoring window geometry: {geometry_string}")

            # Force window to update its geometry
            window.TKroot.geometry(geometry_string)
            # Ensure the window is not in a maximized state
            window.TKroot.state("normal")
            # Apply geometry again to ensure it takes effect
            window.TKroot.update_idletasks()
            window.TKroot.geometry(geometry_string)

        # Force a complete redraw of the window
        window.refresh()

    except Exception as e:
        logger.exception(f"Error creating track window: {e}")
        sg.popup_error(f"Error creating track window: {e}")
        window.un_hide()

        # Attempt to restore window properties
        try:
            if window.user_data.get("prev_maximized", False):
                window.maximize()
            else:
                prev_size = window.user_data.get("prev_size", (WIDTH, HEIGHT))
                prev_location = window.user_data.get("prev_location", (0, 0))
                window.TKroot.geometry(
                    f"{prev_size[0]}x{prev_size[1]}+{prev_location[0]}+{prev_location[1]}"
                )
                window.TKroot.state("normal")
        except Exception as restore_error:
            logger.exception(f"Error restoring window: {restore_error}")


def create_table_viewer_window():
    """Create a webview window for the table viewer."""
    try:
        from src.utils import (
            get_current_simulation_type,
            get_last_run_country,
            get_last_run_year,
        )

        # Get current data
        country_code = get_last_run_country()
        year_selected = get_last_run_year()
        simulation_type = get_current_simulation_type()

        # Try to load the dashboard CSV file first
        dashboard_csv_path = os.path.join(
            root_path,
            "output",
            "dashboard",
            f"{simulation_type}_{country_code}_{year_selected}.csv",
        )

        # Fallback to the old boatdiff2 CSV if dashboard file doesn't exist
        fallback_csv_path = os.path.join(
            root_path, "output", f"{country_code}_boatdiff2_{year_selected}.csv"
        )

        csv_path = None
        if os.path.exists(dashboard_csv_path):
            csv_path = dashboard_csv_path
            logger.info(f"Loading dashboard CSV: {dashboard_csv_path}")
        elif os.path.exists(fallback_csv_path):
            csv_path = fallback_csv_path
            logger.info(f"Loading fallback CSV: {fallback_csv_path}")
        else:
            # No CSV file found, show empty table
            logger.warning(
                f"No CSV file found for {simulation_type}_{country_code}_{year_selected}"
            )
            csv_path = None

        api = TableViewerApi(window)
        if csv_path:
            api.set_csv_path(csv_path)
        else:
            # Set empty data
            api._current_csv_path = None

        # Save current window properties
        window_location = window.CurrentLocation()
        window_size = window.size
        window_maximized = window.TKroot.state() == "zoomed"

        window.user_data.update(
            {
                "prev_location": window_location,
                "prev_size": window_size,
                "prev_maximized": window_maximized,
            }
        )

        logger.info(
            f"Saving window properties - Size: {window_size}, Location: {window_location}, Maximized: {window_maximized}"
        )
        logger.info(f"Opening table viewer for: {csv_path}")

        # Hide the main window while the webview is open
        window.hide()

        # Create and start the webview window (blocking call)
        webview.create_window(
            "Fishing Analysis - Data Explorer",
            html=api.get_table_html(),
            js_api=api,
            width=1200,
            height=800,
        )
        webview.start()

        # Show the main window again after webview closes
        window.un_hide()

        # Try to ensure the window is using the same DPI awareness as before
        if platform.system() == "Windows":
            try:
                # Force a redraw of the window to ensure proper DPI scaling
                window.refresh()
                # Explicitly set DPI scaling behavior
                ctypes.windll.shcore.SetProcessDpiAwareness(1)  # 1 = System DPI aware
            except Exception as e:
                logger.exception(f"Error setting DPI awareness: {e}")

        # Restore the original window properties
        if window.user_data.get("prev_maximized", False):
            # If window was maximized before, maximize it again
            window.maximize()
            logger.info("Restoring maximized state")
        else:
            # Otherwise restore the exact size and position
            prev_size = window.user_data.get("prev_size", (WIDTH, HEIGHT))
            prev_location = window.user_data.get("prev_location", (0, 0))
            geometry_string = (
                f"{prev_size[0]}x{prev_size[1]}+{prev_location[0]}+{prev_location[1]}"
            )
            logger.info(f"Restoring window geometry: {geometry_string}")

            # Force window to update its geometry
            window.TKroot.geometry(geometry_string)
            # Ensure the window is not in a maximized state
            window.TKroot.state("normal")
            # Apply geometry again to ensure it takes effect
            window.TKroot.update_idletasks()
            window.TKroot.geometry(geometry_string)

        # Force a complete redraw of the window
        window.refresh()

    except Exception as e:
        logger.exception(f"Error creating table viewer window: {e}")
        sg.popup_error(f"Error creating table viewer window: {e}")
        window.un_hide()

        # Attempt to restore window properties
        try:
            if window.user_data.get("prev_maximized", False):
                window.maximize()
            else:
                prev_size = window.user_data.get("prev_size", (WIDTH, HEIGHT))
                prev_location = window.user_data.get("prev_location", (0, 0))
                window.TKroot.geometry(
                    f"{prev_size[0]}x{prev_size[1]}+{prev_location[0]}+{prev_location[1]}"
                )
                window.TKroot.state("normal")
        except Exception as restore_error:
            logger.exception(f"Error restoring window: {restore_error}")


# Event loop
gif_player = None
timeout_value = 50  # Timeout value in milliseconds
table_name = None
while True:
    try:
        event, values = window.read(timeout=timeout_value)

        if event == sg.WIN_CLOSED or event == "exit_button":
            if gif_player:
                gif_player.stop()
            break
        elif event == "historical_radio":
            from src.utils import update_current_simulation_type

            update_current_simulation_type("historical")
            window["year_combo"].update(disabled=False, value=CURRENT_YEAR - 1)
            window["overwrite_checkbox"].update(disabled=False)
            window["read_checkbox"].update(disabled=False)
            window["run_button"].update(disabled=False)
            window["file_upload_text"].update(visible=False)
            window["file_upload_input"].update(visible=False)
            window["file_upload_browse"].update(visible=False)
            window["create_track"].update(visible=False)
            window["tab_fishing_activity"].update(visible=True)
        elif event == "nowcast_radio":
            from src.utils import update_current_simulation_type

            update_current_simulation_type("nowcast")
            window["year_combo"].update(disabled=True, value=CURRENT_YEAR)
            window["overwrite_checkbox"].update(disabled=False)
            window["read_checkbox"].update(disabled=False)
            window["run_button"].update(disabled=False)
            window["file_upload_text"].update(visible=True)
            window["file_upload_input"].update(visible=True)
            window["file_upload_browse"].update(visible=True)
            window["create_track"].update(visible=True)
            window["tab_fishing_activity"].update(visible=False)
        elif event == "open_data_folder":
            if platform.system() == "Darwin":  # macOS
                os.system(f"open {root_data_dir}")
            elif platform.system() == "Windows":  # Windows
                os.system(f"explorer {root_data_dir}")
            elif platform.system() == "Linux":  # Linux
                os.system(f"xdg-open {root_data_dir}")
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
        elif event == "run_button":
            handle_run_button_click(window, values)
            timeout_value = 500  # Increase timeout value for slower loading
        elif event == "task_done":
            logger.info("Task done event received")
            handle_task_done(canvas, window, values)
            window["loading_text"].update("")
            timeout_value = 50  # Reset timeout value
        elif event == "reset_zoom_button":
            reset_zoom(canvas, get_map_image_path())
        elif event == "stats_grounds_combo":
            print(f"Selected cyclone: {values['stats_grounds_combo']}")
            handle_cyclone_combo_change(window, values, root_path)
        elif event == "gif_cyclone_combo":
            print(f"Selected cyclone: {values['gif_cyclone_combo']}")
            gif_player = handle_gif_combo_change(window, values, root_path)
            gif_player.play()
            window["-START-"].update(disabled=True)
            window["-STOP-"].update(disabled=False)
        elif event == "-GENERATE-":
            # Destroy the existing table widget
            for element in window["-ROW_PANEL-"].Widget.winfo_children():
                element.destroy()

            # Generate and add the new table
            csv_files = [
                r"output\phl_boatdiff_2020.csv",
                r"output\fji_boatdiff_2020.csv",
            ]
            csvf = random.choice(csv_files)
            df = pd.read_csv(csvf)
            headers = df.columns.tolist()
            data = df.values.tolist()

            window.extend_layout(window["-ROW_PANEL-"], [create_table(headers, data)])
        elif isinstance(event, tuple) and "-TABLE-" in event[0] and event[2][0] == -1:
            col_num = event[2][1]
            table_name = event[0]
            if col_num is not None:
                displaycolumns = list(window[table_name].Widget.cget("displaycolumns"))
                displaycolumns.remove(displaycolumns[col_num])
                window[table_name].Widget.configure(displaycolumns=displaycolumns)
        elif event == "-RESET_TABLE_BTN-":
            window[table_name].Widget.configure(displaycolumns=get_table_headers())
        elif event == "-EXPLORE_DATA_BTN-":
            # Open the webview table viewer
            create_table_viewer_window()
        elif event == "create_track":
            # Open the track creation window
            logger.info("Opening track creation window...")
            create_track_window()
        elif event == "-UPDATE_TRACK_PATH-":
            # Track has been created, update the file path
            if values[event]:
                window["file_upload_input"].update(values[event])
                logger.info(f"Track path updated: {values[event]}")
        # Update the frame if animation is playing
        if gif_player and gif_player.update_frame():
            time.sleep(
                gif_player.frame_delay / 1000.0
            )  # Delay in seconds to match frame rate
    except Exception as e:
        logger.exception(f"An error occurred: {e}", stack_info=True)
        sg.popup(f"Runtime Error: {e}", title="Error", keep_on_top=True)
        reset_ui(window, values)

# Close the window and clean up
window.close()
layout = []
window = None
gc.collect()

# width=map_canvas_element.winfo_width(), height=map_canvas_element.winfo_height()
