import PySimpleGUI as sg
import subprocess
import os
from PIL import Image

root_path = os.path.dirname(os.path.abspath(__file__))

# Country code mapping
country_map = {
    "Fiji": "fji",
    "Philippines": "phl",
    "Vietnam": "vnm"
}

# Reverse mapping for display
reverse_country_map = {v: k for k, v in country_map.items()}

# Function to run the first script with arguments
def run_script(country_code, year_selected):
    try:
        print(f"Running command: python3 test_demo.py {country_code} {year_selected}")

        result = subprocess.run(["python3", "test_demo.py", country_code, year_selected],
                                capture_output=True, text=True, timeout=1000)
        
        if result.returncode == 0:
            output = result.stdout.strip()
            print(f"Script output:\n{output}")
            map_path = None
            for line in output.split('\n'):
                if "Map saved to" in line:
                    map_path = line.split("Map saved to ")[1]
            return output, map_path
        else:
            return f"Script failed with error code {result.returncode}.\nError Output:\n{result.stderr}", None
    
    except Exception as e:
        return f"An exception occurred while running the script: {e}", None

# Function to run the R script via the new Python script
def run_r_script(country_code, year_selected):
    try:
        print(f"Running R script via: python3 run_r_model.py {country_code} {year_selected}")

        result = subprocess.run(["python3", "run_r_model.py", country_code, year_selected],
                                capture_output=True, text=True, timeout=1000)
        
        if result.returncode == 0:
            output = result.stdout.strip()
            print(f"R script output:\n{output}")
            # return output
            image_path = os.path.join(root_path, "hierlasso_boats_fishing_model_plot_all_grounds.png")
            if os.path.exists(image_path):
                return output, image_path
            else:
                return output, None
        else:
            return f"R script failed with error code {result.returncode}.\nError Output:\n{result.stderr}"
    
    except Exception as e:
        return f"An exception occurred while running the R script: {e}"

# Define the layout for the tabs
tab1_layout = [
    [sg.Image(key="map_image")]  # Element to display the map image
]

# tab2_layout = [
#     [sg.Text("Statistics will be displayed here.")]
# ]
tab2_layout = [
    [sg.Text("statistics_image")]
]

# Define the layout
layout = [
    [sg.Text("Select Country:")],
    # [sg.Combo(["fji", "phl", "vnm"], default_value="phl", key="country_combo")],
    [sg.Combo(list(country_map.keys()), default_value="Philippines", key="country_combo")],
    [sg.Text("Select Year:")],
    [sg.Combo([str(year) for year in range(2012, 2024)], default_value="2023", key="year_combo")],
    [sg.Button("Run", key="run_button")],
    # [sg.Multiline("", size=(60, 10), key="output_text", disabled=True)],
    [sg.TabGroup([
        [sg.Tab('Maps', 
            [[sg.Column([[sg.Image(key='map_image')]], scrollable=True, size=(850, 850))]]
        ),
        # sg.Tab('Statistics', 
        #     [[sg.Column([[sg.Text('Statistics will be displayed here.')]], scrollable=True, size=(850, 850))]]
        # )]
        sg.Tab('Statistics', 
            [[sg.Column([[sg.Image(key='statistics_image')]], scrollable=True, size=(850, 850))]]
        )]
    ])]
]

# Create the window
window = sg.Window("Fishing and Cyclone: Country Case Studies", layout, size=(900, 900), resizable=True, finalize=True)

# Event loop
while True:
    event, values = window.read()
    
    if event == sg.WIN_CLOSED:
        break
    elif event == "run_button":
        # country = values["country_combo"]
        display_country = values["country_combo"]
        country_code = country_map[display_country]
        year_selected = values["year_combo"]

        # Run the first script and capture the output
        output, map_path = run_script(country_code, year_selected)
        
        # Debugging output
        print(f"Map path: {map_path}")
        
        # # Display the map if the path is available
        # if map_path and os.path.exists(map_path):
        #     image = Image.open(map_path)
        #     image_width, image_height = image.size
        #     window["map_image"].update(filename=map_path)
        #     window.TKroot.geometry(f'{image_width}x{image_height + 200}')  # Adding 200 for other elements
        
        # # Run the R script
        # r_output = run_r_script(country, year_selected)
        # print(f"R script output: {r_output}")

         # Display the map if the path is available
        if map_path and os.path.exists(map_path):
            # window["map_image"].update(filename=map_path)
            image = Image.open(map_path)
            image_width, image_height = image.size
            window["map_image"].update(filename=map_path)
            window.TKroot.geometry(f'{image_width}x{image_height + 200}')  # Adding 200 for other elements
        
        # Run the R script and capture the output for the statistics image
        r_output, r_image_path = run_r_script(country_code, year_selected)
        
        # Display the statistics image if the path is available
        if r_image_path and os.path.exists(r_image_path):
            # window["statistics_image"].update(filename=r_image_path)
            image = Image.open(r_image_path)
            image_width, image_height = image.size
            window["statistics_image"].update(filename=r_image_path)
            window.TKroot.geometry(f'{image_width}x{image_height + 200}')  # Adjust window size based on statistics image

            
    
    # Show the map when the Maps tab is selected
    # if event == 'tab_group' and values['tab_group'] == 'tab_maps':
    #     if map_path and os.path.exists(map_path):
    #         window["map_image"].update(filename=map_path)
    #     else:
    #         window["map_image"].update(filename='')

# Close the window
window.close()
