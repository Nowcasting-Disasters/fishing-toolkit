import contextily as ctx
import fiona
import geopandas as gpd
import PySimpleGUI as sg
import shapely

# from shapely.geometry import Point

print("Running Fiona version", fiona.__version__)
print("Running PySimpleGUI version", sg.__version__)
print("Running GeoPandas version", gpd.__version__)
print("Running Shapely version", shapely.__version__)
print("Running Contextily version", ctx.__version__)

column = [[sg.Image(filename="phl_2023_map.png", key="Image")]]
layout = [
    [sg.Column(column, size=(200, 200), scrollable=True, key="Column")],
    [sg.FileBrowse("Load", enable_events=True)],
]
window = sg.Window("test", layout, finalize=True)

while True:

    event, values = window.read()
    print(event, values)
    if event == sg.WINDOW_CLOSED:
        break
    elif event == "Load":
        filename = values["Load"]
        if filename:
            window["Image"].Update(filename=filename)
            # Refresh the update
            window.refresh()
            # Update for scroll area of Column element
            window["Column"].contents_changed()

window.close()
