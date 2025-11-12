# Fishing Study

## Introduction
This project studies the impact of typhoons on fishing...

## Installation for Development
To get started with this project as a developer, follow the steps below:

1. Clone the repository:
    ```sh
    git clone https://github.com/username/fishing-study.git
    ```
2. Install system dependencies:
    - Python 3.9
    - GDAL
    - Poetry
      - To install Poetry, follow the instructions [here](https://python-poetry.org/docs/#installation).

3. Navigate to the project directory:
    ```sh
    cd fishing-study
    ```
4. Install the required dependencies:
    ```sh
    poetry install --with dev
    ```

## Running the Project
To run the project, execute the following command:
```sh
poetry run python main.py
```
To have an easier time running the project, you can enable the virtual environment shell:
```sh
poetry shell
```
Then you can run the project with:
```sh
python main.py
```

## Features

### Data Explorer
The application now includes an interactive data explorer that opens in a web view when you click the "Explore Data" button in the Summary Table tab. This feature provides:

- **Interactive Table View**: Sort and filter typhoon data with enhanced visualization
- **Statistical Summary**: View key metrics like total typhoons, average speeds, and traffic changes
- **Modern UI**: Clean, responsive interface optimized for data exploration
- **Export Capabilities**: Easy data access and manipulation

The Explore Data button becomes available after running an analysis and will display the current analysis results in an enhanced, sortable table format.

### Typhoon Track Creation
For **Nowcast** simulations, the application includes a powerful track creation tool:

- **Interactive Map Interface**: Draw custom typhoon tracks on an interactive map
- **Point-by-Point Data Entry**: Add detailed information for each point including:
  - Date & Time
  - Cyclone Speed (km/h)
  - Wind Speed (km/h)
- **Visual Track Building**: See your track develop in real-time with connected points
- **Shapefile Export**: Automatically saves tracks as shapefiles in the `gis/` directory
- **Seamless Integration**: Created tracks are automatically loaded into the analysis

Access this feature by selecting "Nowcast" simulation type and clicking the "Create Track" button.

## Usage

### Historical Analysis
1. Select a country from the dropdown
2. Choose "Historical" simulation type
3. Select the year for analysis
4. Configure optional parameters (overwrite VIIRS data, read from existing files)
5. Click "Run" to start the analysis
6. Once complete, use the "Explore Data" button for enhanced data viewing

### Nowcast Analysis
1. Select a country from the dropdown
2. Choose "Nowcast" simulation type
3. **Optional**: Provide typhoon track data by either:
   - **Upload Track**: Select an existing shapefile
   - **Create Track**: Draw a custom track using the interactive map tool
4. Configure optional parameters (overwrite VIIRS data, read from existing files)
5. Click "Run" to start the analysis
6. View results in the Map and Summary Table tabs
