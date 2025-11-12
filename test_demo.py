# flake8: noqa

import csv
import glob
import io
import json
import logging
import os
import re
import sys
import zipfile
from datetime import datetime, timedelta
from functools import reduce

import contextily as ctx
import geojson
import geopandas as gpd
import imageio
import matplotlib as mt
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests
import seaborn as sns
from bs4 import BeautifulSoup
from geopy.distance import geodesic
from matplotlib.path import Path
from scipy import stats
from shapely.errors import TopologicalError
from shapely.geometry import Point, Polygon, box, shape
from shapely.validation import make_valid

if len(sys.argv) != 3:
    print("Usage: python3 test_demo.py <country> <year_selected>")
    sys.exit(1)

country = sys.argv[1]
year_selected = sys.argv[2]

print(f"Processing data for country: {country} and year: {year_selected}")

# Set environment variables for config.py to read
os.environ["year_selected"] = str(year_selected)
os.environ["country"] = country

from config import (
    country,
    cyclone_seasons,
    gis_path,
    graphs_path,
    output_path,
    viirs_path,
    year_selected,
)


def download_viirs_data(year_selected, country, viirs_path, cyclone_seasons):
    """
    Downloads VIIRS daily data files for a specified country and year based on defined cyclone season periods.

    Parameters:
    - year_selected (int): The year for which data is being downloaded.
    - country (str): The country code for which data is needed.
    - viirs_path (str): The local directory path to save downloaded files.
    - cyclone_seasons (dict): Dictionary of cyclone seasons per country, specifying start and end months.

    This function constructs a URL from the VIIRS data source and scrapes available data files matching
    the specified cyclone season. For each matching file, it attempts to download and save the CSV
    to the specified path, logging successes and any download errors.
    """

    # Set URLs from the data source (VIIRS)
    data_url = f"https://eogdata.mines.edu/wwwdata/viirs_products/vbd/v23/{country}/final/daily/"
    response = requests.get(data_url, verify=False)
    html = response.text
    print(viirs_path)

    csv_files = []

    if country in cyclone_seasons:
        if isinstance(cyclone_seasons[country], list):
            for season in cyclone_seasons[country]:
                start_month = season["start_month"]
                end_month = season["end_month"]

                if start_month <= end_month:
                    months_pattern = f"({'|'.join(f'{month:02d}' for month in range(start_month, end_month + 1))})"
                    pattern = rf'href="(VBD_npp_d{year_selected}{months_pattern}(0[1-9]|[12][0-9]|3[01])_{country}_noaa_ops_v23\.csv\.gz)"'
                    csv_files.extend(re.findall(pattern, html))
                else:
                    months_pattern_current_year = f"({'|'.join(f'{month:02d}' for month in range(start_month, 13))})"
                    months_pattern_next_year = f"({'|'.join(f'{month:02d}' for month in range(1, end_month + 1))})"

                    pattern_current_year = rf'href="(VBD_npp_d{year_selected}{months_pattern_current_year}(0[1-9]|[12][0-9]|3[01])_{country}_noaa_ops_v23\.csv\.gz)"'
                    pattern_next_year = rf'href="(VBD_npp_d{year_selected + 1}{months_pattern_next_year}(0[1-9]|[12][0-9]|3[01])_{country}_noaa_ops_v23\.csv\.gz)"'

                    csv_files_current_year = re.findall(pattern_current_year, html)
                    csv_files_next_year = re.findall(pattern_next_year, html)
                    csv_files.extend(csv_files_current_year + csv_files_next_year)
        else:
            start_month = cyclone_seasons[country]["start_month"]
            end_month = cyclone_seasons[country]["end_month"]

            if start_month <= end_month:
                months_pattern = f"({'|'.join(f'{month:02d}' for month in range(start_month, end_month + 1))})"
                pattern = rf'href="(VBD_npp_d{year_selected}{months_pattern}(0[1-9]|[12][0-9]|3[01])_{country}_noaa_ops_v23\.csv\.gz)"'
                csv_files = re.findall(pattern, html)
            else:
                months_pattern_current_year = (
                    f"({'|'.join(f'{month:02d}' for month in range(start_month, 13))})"
                )
                months_pattern_next_year = (
                    f"({'|'.join(f'{month:02d}' for month in range(1, end_month + 1))})"
                )

                pattern_current_year = rf'href="(VBD_npp_d{year_selected}{months_pattern_current_year}(0[1-9]|[12][0-9]|3[01])_{country}_noaa_ops_v23\.csv\.gz)"'
                pattern_next_year = rf'href="(VBD_npp_d{year_selected + 1}{months_pattern_next_year}(0[1-9]|[12][0-9]|3[01])_{country}_noaa_ops_v23\.csv\.gz)"'

                csv_files_current_year = re.findall(pattern_current_year, html)
                csv_files_next_year = re.findall(pattern_next_year, html)
                csv_files = csv_files_current_year + csv_files_next_year

    for csv_file in csv_files:
        logging.debug(f"Found file: {csv_file[0]}")
        csv_url = data_url + csv_file[0]
        response = requests.get(csv_url, verify=False)

        if response.status_code == 200:
            csv_file_path = os.path.join(viirs_path, csv_file[0])
            os.makedirs(os.path.dirname(csv_file_path), exist_ok=True)

            with open(csv_file_path, "wb") as f:
                f.write(response.content)
            logging.info(f"Downloaded and saved: {csv_file_path}")
        else:
            logging.error(
                f"Failed to download {csv_url}. Status code: {response.status_code}"
            )


# Step 2: Merge VIIRS data
def merge_viirs_data(viirs_path, year_selected, country, output_path):
    """
    Merges downloaded VIIRS data files for a specified country and year into a single DataFrame and saves the result.

    Parameters:
    - viirs_path (str): Directory path containing the downloaded VIIRS data files.
    - year_selected (int): The year of data to be merged.
    - country (str): The country code to filter files.
    - output_path (str): Directory path to save the merged output file.

    This function checks for files in the specified directory that match the provided year and country pattern.
    It reads each file, concatenates them into a single DataFrame, and saves the merged result as a CSV.
    """

    df_append = pd.DataFrame()
    list_df = []

    # Create a regex pattern to match filenames with the selected year and country
    file_pattern = f"VBD_npp_d{year_selected}.*_{country}_noaa_ops_v23\\.csv\\.gz"

    # Check if the directory exists
    if os.path.exists(viirs_path):
        viirs_files = os.listdir(viirs_path)
        try:
            for file in viirs_files:
                # Check if the file matches the pattern
                if re.match(file_pattern, file):
                    full_file_path = os.path.join(viirs_path, file)
                    data = pd.read_csv(full_file_path, compression="gzip")
                    list_df.append(data)

            if list_df:  # If there are matching files
                # Merge all VIIRS data into one dataframe
                df_append = pd.concat(list_df)
                df_append.to_csv(
                    os.path.join(
                        output_path, f"df_append_{country}_{year_selected}.csv"
                    )
                )
                print(df_append.head())  # Print the head of the dataframe
            else:
                print(
                    f"No files found for country: {country} and year: {year_selected}"
                )

        except FileNotFoundError as e:
            print(e)

    else:
        print(f"The directory {viirs_path} does not exist.")

    return df_append


# Step 3: Download and process cyclone data
def download_and_process_cyclone_data(
    gis_path, cyclone_seasons, country, year_selected
):
    """
    Downloads and processes IBTrACS cyclone data for a specified country and year, filtering it by cyclone season.

    Parameters:
    - gis_path (str): Path for storing GIS data, including shapefiles.
    - cyclone_seasons (dict): Dictionary with cyclone season start and end months for each country.
    - country (str): Country code for which cyclone data is being processed.
    - year_selected (int): Year for the data processing and filtering.

    This function downloads the IBTrACS cyclone (pts) shapefile data, extracts the ZIP, and filters records to the specified
    country's cyclone season for the chosen year. The filtered data is saved as a new shapefile and returned as a
    GeoDataFrame. An error is raised if the cyclone season or ZIP file link is missing.
    """

    # URL of the IBTrACS webpage
    url = "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r00/access/shapefile/"

    # Path to the downloaded zip file
    tracks_file_name = "IBTrACS.since1980.list.v04r00.points.zip"
    shapefile_path = os.path.join(gis_path, "IBTrACS.since1980.list.v04r00.points.shp")

    # Download the HTML page
    response = requests.get(url)
    if response.status_code != 200:
        raise Exception(f"Failed to download page: status code {response.status_code}")

    # Parse the HTML page to find the ZIP file link
    soup = BeautifulSoup(response.content, "html.parser")
    zip_link = None
    for a in soup.find_all("a", href=True):
        if tracks_file_name in a["href"]:
            zip_link = url + a["href"]
            break

    if not zip_link:
        raise Exception("ZIP file link not found on the page.")

    # Download the ZIP file
    print("downloading data")
    zip_response = requests.get(zip_link)
    if zip_response.status_code == 200:
        tracks_file_path = os.path.join(gis_path, tracks_file_name)
        with open(tracks_file_path, "wb") as f:
            f.write(zip_response.content)
    else:
        raise Exception(
            f"Failed to download ZIP file: status code {zip_response.status_code}"
        )

    # Ensure the downloaded file is a valid ZIP file
    if zipfile.is_zipfile(tracks_file_path):
        # Unzip the file inside the shapefile directory
        with zipfile.ZipFile(tracks_file_path, "r") as zip_ref:
            zip_ref.extractall(gis_path)
    else:
        raise Exception("The downloaded file is not a valid ZIP file.")

    gdf = gpd.read_file(shapefile_path)

    # Convert ISO_TIME to datetime and extract year and month
    gdf["datetime"] = pd.to_datetime(gdf["ISO_TIME"], errors="coerce")

    # Get the cyclone season for the selected country
    if country not in cyclone_seasons:
        raise ValueError(f"Country '{country}' is not defined in the cyclone seasons.")
    season_start_month = cyclone_seasons[country]["start_month"]
    season_end_month = cyclone_seasons[country]["end_month"]

    # Define a function to filter for a specific cyclone season
    def filter_for_season(gdf, start_month, end_month, year_selected):
        def is_within_season(row):
            month = row["month"]
            year = row["year"]
            # Check if the month falls within the cyclone season period
            if start_month <= end_month:
                # For seasons within the same year
                return year == year_selected and start_month <= month <= end_month
            else:
                # For seasons spanning two years
                return (year == year_selected and month >= start_month) or (
                    year == year_selected + 1 and month <= end_month
                )

        return gdf[gdf.apply(is_within_season, axis=1)]

    # Apply cyclone season filter and create the GeoDataFrame
    filtered_gdf = filter_for_season(
        gdf, season_start_month, season_end_month, year_selected
    )
    filtered_gdf["row_id"] = filtered_gdf.index + 1
    filtered_gdf.reset_index(drop=True, inplace=True)
    filtered_gdf.set_index("row_id", inplace=True)

    filtered_gdf = filtered_gdf.set_crs("EPSG:4326", allow_override=True)

    # Drop 'datetime' column before saving to avoid issues with shapefile format
    filtered_gdf.drop(columns=["datetime"], inplace=True)

    # Define the path for saving the filtered shapefile
    filtered_tracks_file_path = os.path.join(gis_path, f"IBTrACS_{year_selected}.shp")

    print("Saving to shapefile.")
    # Save the filtered shapefile
    filtered_gdf.to_file(filtered_tracks_file_path)
    print("Done.")
    return filtered_gdf

    # Read the filtered shapefile
    if os.path.exists(filtered_tracks_file_path):
        read_filtered_tracks = gpd.read_file(filtered_tracks_file_path)
        return read_filtered_tracks
    else:
        raise FileNotFoundError(
            f"Filtered tracks file does not exist: {filtered_tracks_file_path}"
        )


# Function to get the shapefiles from GIS directory
def get_shapefiles_from_gis(gis_path):
    """
    Retrieves specific shapefiles (country's EEZ, wrddsf, wrdph) from a specified GIS directory.

    Parameters:
    - gis_path (str): Path to the directory containing GIS shapefiles.

    This function scans the directory for shapefiles, loading the EEZ shapefile for the specified country,
    as well as `wrddsf` and `wrdph` files if they are present. Each shapefile is read into a GeoDataFrame
    and returned, or `None` if the file is not found.
    """

    gis_files = [file for file in os.listdir(gis_path) if file.endswith(".shp")]
    read_eez, wrddsf, wrdph = None, None, None

    for file in gis_files:
        full_file_path = os.path.join(gis_path, file)
        if f"{country}_eez.shp" in file and not file.startswith("."):
            # read_eez = gpd.read_file(full_file_path)
            read_eez = gpd.read_file(full_file_path).set_crs(
                "EPSG:4326", allow_override=True
            )
            print(read_eez)
        elif "wrddsf.shp" in file:
            wrddsf = gpd.read_file(full_file_path)
        elif "wrdph.shp" in file:
            wrdph = gpd.read_file(full_file_path)

    return read_eez, wrddsf, wrdph


# Function to read the filtered IBTrACS shapefile
def read_filtered_tracks(gis_path, year_selected):
    """
    Reads the filtered IBTrACS cyclone shapefile for a specified year from the GIS directory.

    Parameters:
    - gis_path (str): Path to the GIS directory containing the filtered shapefile.
    - year_selected (int): Year of the cyclone data to read.

    This function checks for the existence of the filtered shapefile (`IBTrACS_{year_selected}.shp`),
    loading it as a GeoDataFrame if found. If the file does not exist, it raises a `FileNotFoundError`.
    """

    filtered_tracks_file_path = os.path.join(gis_path, f"IBTrACS_{year_selected}.shp")
    if os.path.exists(filtered_tracks_file_path):
        read_filtered_tracks = gpd.read_file(filtered_tracks_file_path)
        return read_filtered_tracks
    else:
        raise FileNotFoundError(
            f"Filtered tracks file does not exist: {filtered_tracks_file_path}"
        )


# Function to post-process the VIIRS data
def post_process_viirs_data(df_append, output_path):
    """
    Post-processes the VIIRS data by cleaning, transforming, and saving it.

    Parameters:
    df_append (pd.DataFrame): Raw VIIRS data.
    output_path (str): Path to save the processed data.
    """
    df_append = df_append.dropna(subset=["Date_Mscan"])
    df_append = df_append.drop_duplicates()
    df_all_sf = gpd.GeoDataFrame(
        df_append.set_geometry(
            gpd.points_from_xy(df_append["Lon_DNB"], df_append["Lat_DNB"]),
            crs="EPSG:4326",
        )
    )
    df_all_sf.rename({"Date_Mscan": "ISO_TIME"}, axis=1, inplace=True)

    t = df_all_sf.reset_index(drop=True)
    t["ISO_TIME"] = pd.to_datetime(t["ISO_TIME"])
    t["date_only"] = t["ISO_TIME"].dt.date
    t["date_only"] = pd.to_datetime(t["date_only"])
    return t


# Function to initiate post-processing of IBTrACS data
def create_lin11d(lin11, year_selected, country, cyclone_seasons):
    """
    Filters cyclone track data for a specified country, year, and defined cyclone season.

    Parameters:
    - lin11 (DataFrame): Data containing cyclone track records with an `ISO_TIME` column.
    - year_selected (int): The primary year to filter the cyclone data.
    - country (str): Country code used to look up the cyclone season.
    - cyclone_seasons (dict): Dictionary with start and end months for each country's cyclone season.

    This function converts `ISO_TIME` to a datetime format, then filters records to include only those
    within the cyclone season (either within the same year or spanning to the next year). It returns
    a filtered DataFrame with an additional `date_only` column for the date portion of `ISO_TIME`.
    """

    season = cyclone_seasons[country]
    start_month = season["start_month"]
    end_month = season["end_month"]
    end_year = year_selected + 1 if start_month > end_month else year_selected

    print(f"Filtering for country: {country}, Year: {year_selected}")
    print(f"Start month: {start_month}, End month: {end_month}, End year: {end_year}")
    print(lin11)
    print("ISO_TIME dtype before conversion:", lin11["year"].dtype)

    lin11["ISO_TIME"] = pd.to_datetime(lin11["ISO_TIME"], errors="coerce")
    print("ISO_TIME dtype after conversion:", lin11["ISO_TIME"].dtype)
    print("lin11 after datetime conversion:\n", lin11.head())

    lin11d = lin11[
        ((lin11["year"] == year_selected) & (lin11["month"] >= start_month))
        | ((lin11["year"] == end_year) & (lin11["month"] <= end_month))
    ]

    lin11d["ISO_TIME"] = pd.to_datetime(lin11d["ISO_TIME"])

    print(f"Rows after filtering: {lin11d.shape[0]}")

    lin11d["date_only"] = lin11d["ISO_TIME"].dt.date
    lin11d["date_only"] = pd.to_datetime(lin11d["date_only"])
    print(lin11d)
    print("lin11 after datetime conversion:\n", lin11.head())
    return lin11d


# Function to post-process the IBTrACS data
def post_process_typhoon_tracks(
    filtered_tracks, cyclone_seasons, year_selected, country, read_eez, output_path
):
    """
    Post-processes typhoon tracks data by filtering and preparing it for analysis within a specified region (EEZ).

    Parameters:
    - filtered_tracks (GeoDataFrame): Typhoon track data to be processed.
    - cyclone_seasons (dict): Dictionary specifying cyclone season start and end months for each country.
    - year_selected (int): Year of interest for filtering.
    - country (str): Country code used to look up cyclone season details.
    - read_eez (GeoDataFrame): EEZ boundary used for spatial clipping.
    - output_path (str): Path for saving the processed output, if needed.

    This function removes columns from `filtered_tracks` with more than 70% missing values, converts `ISO_TIME` to datetime,
    filters records by cyclone season, and spatially clips the data to the specified EEZ region. The function returns
    the filtered DataFrame (`lin11d`) and the spatially clipped GeoDataFrame (`lin11b`).
    """

    lin11 = filtered_tracks.loc[:, filtered_tracks.isna().mean() < 0.7]
    print(f"Initial filtered_tracks shape: {filtered_tracks.shape}")
    print(f"Shape after removing columns with >70% missing values: {lin11.shape}")

    lin11["ISO_TIME"] = pd.to_datetime(lin11["ISO_TIME"])
    print(f"Number of rows in lin11 after datetime conversion: {lin11.shape[0]}")

    lin11d = create_lin11d(lin11, year_selected, country, cyclone_seasons)
    lin11d.to_csv(os.path.join(output_path, f"lin11d_{country}_{year_selected}.csv"))
    lin11d["date_only"] = pd.to_datetime(lin11d["date_only"])

    print(f"Number of rows in lin11d: {lin11d.shape[0]}")

    lin11b = gpd.clip(lin11d, read_eez)
    print(f"Number of rows in lin11b: {lin11b.shape[0]}")

    return lin11d, lin11b


def get_start_date(year_selected, start_month):
    """
    Generates a start date based on the specified year and month.

    Parameters:
    - year_selected (int): The year for the start date.
    - start_month (int): The month for the start date.

    This function returns a `date` object representing the first day of the specified month and year.
    """

    start_date = pd.to_datetime(f"{year_selected}-{start_month:02d}-01").date()
    print(f"Dynamic start_date: {start_date}")
    return start_date


# Post-process the data into the selected country
def process_data_for_country(
    country, year_selected, t, lin11d, read_eez, cyclone_seasons, output_path
):
    """
    Processes cyclone track data for a specified country and year, filtering data by cyclone season and region (EEZ).

    Parameters:
    - country (str): Country code for which data is processed.
    - year_selected (int): The target year for data processing.
    - t (GeoDataFrame): Original cyclone track data for the given country and year.
    - lin11d (DataFrame): Cyclone data filtered by month and year.
    - read_eez (GeoDataFrame): EEZ boundary used for spatial clipping.
    - cyclone_seasons (dict): Dictionary defining cyclone season start and end months for each country.
    - output_path (str): Path to save processed files.

    This function filters data based on the cyclone season and spatially clips it to the EEZ. It creates a DataFrame
    of filtered points (`td`) and returns unique dates from `td`, along with the spatially filtered and seasonally filtered data.
    """

    start_month = cyclone_seasons[country]["start_month"]
    end_month = cyclone_seasons[country]["end_month"]
    start_date = get_start_date(year_selected, start_month)
    end_year = year_selected + 1 if start_month > end_month else year_selected

    df_all_b = gpd.clip(t, read_eez)
    print(f"Number of rows in df_all_b_1: {df_all_b.shape[0]}")
    df_all_b["ISO_TIME"] = pd.to_datetime(df_all_b["ISO_TIME"], utc=False)
    df_all_b["date_only"] = df_all_b["ISO_TIME"].dt.date
    df_all_b.to_csv(
        os.path.join(output_path, f"df_all_b_{country}_{year_selected}.csv"),
        index=False,
    )

    # Filtering data within the cyclone season
    all_filtered = pd.DataFrame()
    for year in range(year_selected, end_year + 1):
        for month in range(
            start_month if year == year_selected else 1,
            end_month + 1 if year == end_year else 13,
        ):
            filtered_cyclone_points = filter_cyclone_points(lin11d, read_eez, month)
            all_filtered = pd.concat(
                [all_filtered, filtered_cyclone_points], ignore_index=True
            )

    td = df_all_b[df_all_b["date_only"] >= start_date]

    if "date_only" not in td.columns:
        td["date_only"] = td["ISO_TIME"].dt.date

    td.to_csv(
        os.path.join(output_path, f"td_{country}_{year_selected}.csv"), index=False
    )
    print(f"Number of rows in td: {td.shape[0]}")

    # Get unique dates in the 'date_only' column of td
    unique_dates_td = td["date_only"].unique()

    return unique_dates_td, td, all_filtered


# Function to post-process boats and typhoons -> basically get the statistics of boats given the typhoon presence
def post_process_boats_and_typhoons(
    lin11d, td, read_eez, year_selected, country, output_path
):
    """Post-processing the boats and typhoons in preparation for the generation of fishing grounds."""

    # Get the bounding box of the EEZ
    bbox2 = read_eez.total_bounds
    print(f"Bounding Box Coordinates: {bbox2}")
    bbox_geom2 = box(*bbox2)  # Create a bounding box geometry
    print(f"Bounding Box Geometry: {bbox_geom2}")

    # Clip the data using the bounding box
    print(f"Number of rows in lin11d: {lin11d.shape[0]}")
    lin11d_clipped = lin11d[lin11d.intersects(bbox_geom2)]
    lin11d_clipped.to_csv(
        os.path.join(output_path, f"lin1dd_clipped_{country}_{year_selected}.csv")
    )
    print(f"Number of rows in lin11d_clipped: {lin11d_clipped.shape[0]}")

    lin11d_clipped["ISO_TIME"] = pd.to_datetime(lin11d_clipped["date_only"]).dt.date
    unique_dates = lin11d_clipped["date_only"].astype(str).unique()
    print(f"Number of rows in unique_dates: {unique_dates.shape[0]}")
    # Getting the clipped boats without typhoon experience
    td["date_only"] = pd.to_datetime(td["date_only"]).dt.date

    unique_dates = pd.to_datetime(unique_dates).date
    print(f"Number of rows in unique_dates: {len(unique_dates)}")

    boats_no_typhoons = td[~td["date_only"].isin(unique_dates)]
    boats_no_typhoons.to_csv(
        os.path.join(output_path, f"{country}_{year_selected}_boats_no_ty.csv")
    )

    # Getting the clipped boats with typhoon experience
    boats_typhoons = td[td["date_only"].isin(unique_dates)]
    boats_typhoons.to_csv(
        os.path.join(output_path, f"{country}_{year_selected}_boats_ty.csv")
    )

    print(f"Number of boats without typhoon occurrence: {boats_no_typhoons.shape[0]}")
    print(f"Number of boats with typhoon occurrence: {boats_typhoons.shape[0]}")

    # Generating statistics of monthly number of boats with and without typhoon experience
    boats_no_typhoons["date_only"] = pd.to_datetime(boats_no_typhoons["date_only"])
    boats_per_month = (
        boats_no_typhoons.groupby(boats_no_typhoons["date_only"].dt.to_period("M"))
        .size()
        .reset_index()
    )
    boats_per_month.columns = ["Month", "Boats_Count_No_ty"]
    boats_per_month.to_csv(
        os.path.join(output_path, f"{country}_{year_selected}_sum_boats_no_ty.csv")
    )

    boats_typhoons["date_only"] = pd.to_datetime(boats_typhoons["date_only"])
    boats_ty_per_month = (
        boats_typhoons.groupby(boats_typhoons["date_only"].dt.to_period("M"))
        .size()
        .reset_index()
    )
    boats_ty_per_month.columns = ["Month", "Boats_Count_With_ty"]
    boats_ty_per_month.to_csv(
        os.path.join(output_path, f"{country}_{year_selected}_sum_boats_with_ty.csv")
    )

    # Count of boats per dateonly (no_typhoons happened)
    boats_per_date = boats_no_typhoons["date_only"].value_counts().reset_index()
    boats_per_date.columns = ["date_only", "count"]

    # Count of boats per dateonly (typhoons happened)
    boats_per_date_ty = boats_typhoons["date_only"].value_counts().reset_index()
    boats_per_date_ty.columns = ["date_only", "count"]

    return (
        lin11d_clipped,
        boats_no_typhoons,
        boats_typhoons,
        boats_per_month,
        boats_ty_per_month,
        boats_per_date,
        boats_per_date_ty,
    )


# Function to determine fishing grounds
def determine_fishing_grounds(boats_no_typhoons, year_selected, country):
    """
    Identifies fishing grounds based on the density of fishing boats detected in the absence of typhoons, using Kernel Density Estimation (KDE).

    Parameters:
    - boats_no_typhoons (DataFrame): Data containing fishing boat locations (latitude and longitude) when no typhoons occurred.
    - year_selected (int): Year of data analysis.
    - country (str): Country code used for naming outputs.

    This function filters out negative longitude values and applies KDE to fishing boat locations to identify high-density areas.
    Polygons representing fishing grounds are saved as GeoJSON files and merged to create a map of identified fishing grounds.
    The function returns the merged GeoDataFrame, clipped GeoDataFrame, and the path to the saved map image.
    """

    # Filter out negative longitude values
    boats_no_typhoons_filtered = boats_no_typhoons[boats_no_typhoons["Lon_DNB"] > 0]

    # Setting the long and lat from the boats_no_typhoons dataframe
    x_coords = boats_no_typhoons_filtered["Lon_DNB"].values
    y_coords = boats_no_typhoons_filtered["Lat_DNB"].values

    # Perform kernel density estimation
    kde = stats.gaussian_kde([x_coords, y_coords])

    # Define the grid over which to evaluate the KDE
    x_grid, y_grid = np.mgrid[
        x_coords.min() : x_coords.max() : 100j, y_coords.min() : y_coords.max() : 100j
    ]

    # Evaluate the KDE on the grid
    kde_values = kde(np.vstack([x_grid.ravel(), y_grid.ravel()]))

    # Reshape the KDE values back to the grid shape
    kde_values = kde_values.reshape(x_grid.shape)

    # Set the density threshold to identify highest density points -> main fishing grounds, contour form, using 50% threshold
    density_threshold = np.percentile(kde_values, 90)

    # Find the contour lines
    contour_lines = plt.contour(x_grid, y_grid, kde_values, levels=[density_threshold])

    # Initialize a list to hold polygons
    polygons = []

    # Loop through each contour path and extract the vertices
    for contour_path in contour_lines.collections[0].get_paths():
        polygon_vertices = contour_path.vertices
        polygons.append(Polygon(polygon_vertices))

    # Validate and repair geometries
    valid_polygons = [make_valid(p) for p in polygons]

    # Convert the polygons to GeoJSON format
    polygon_features = [
        geojson.Feature(geometry=shape(p), properties={"contour_id": str(i)})
        for i, p in enumerate(valid_polygons)
    ]

    feature_collection = geojson.FeatureCollection(polygon_features)

    # Convert the GeoJSON FeatureCollection to a JSON string
    feature_collection_json = geojson.dumps(feature_collection, indent=2)

    # Save the GeoJSON to a file
    geojson_file = f"{country}_dense_area_polygons_{year_selected}.geojson"
    with open(geojson_file, "w") as f:
        f.write(feature_collection_json)

    # Initialize a list to hold Shapely polygon objects
    shapely_polygons = [shape(p) for p in valid_polygons]

    # Create a list to hold GeoJSON features for individual polygons
    merged_features = []

    # Initialize a variable to track the contour ID
    contour_id = 0

    # Create a GeoJSON feature for each original polygon
    for i, polygon in enumerate(shapely_polygons):
        feature = geojson.Feature(
            geometry=polygon, properties={"contour_id": contour_id}
        )
        merged_features.append(feature)
        contour_id += 1

    # Create a dictionary to track which polygons have been merged
    merged_dict = {i: False for i in range(len(shapely_polygons))}

    # Merge adjacent polygons and update the GeoJSON features
    i = 0
    while i < len(merged_features):
        if merged_dict[i]:
            i += 1
            continue

        j = i + 1
        while j < len(merged_features):
            if merged_dict[j]:
                j += 1
                continue

            # Check if the current polygons intersect
            if shapely_polygons[i].intersects(shapely_polygons[j]):
                # Merge the polygons and update contour_id for both i and j
                try:
                    merged_geom = shapely_polygons[i].union(shapely_polygons[j])
                    merged_features[i] = geojson.Feature(
                        geometry=merged_geom, properties={"contour_id": contour_id}
                    )
                    merged_dict[j] = True
                except TopologicalError as e:
                    print(f"Error merging polygons {i} and {j}: {e}")
            j += 1

        contour_id += 1
        i += 1

    # Create a FeatureCollection containing the updated features
    merged_feature_collection = geojson.FeatureCollection(
        [feature for i, feature in enumerate(merged_features) if not merged_dict[i]]
    )

    # Add a new property 'unique_id' with unique IDs, starting from 0
    for i, feature in enumerate(merged_feature_collection["features"]):
        feature["properties"]["unique_id"] = i

    # Convert the FeatureCollection to a JSON string
    merged_geojson_string = geojson.dumps(merged_feature_collection, indent=2)

    # Now, you can drop the 'contour_id' property and set 'unique_id' as 'contour_id'
    for feature in merged_feature_collection["features"]:
        if "contour_id" in feature["properties"]:
            feature["properties"]["contour_id"] = feature["properties"]["unique_id"]
            del feature["properties"]["unique_id"]

    # If you want to rename the GeoJSON variable to reflect the changes, you can do so
    merged_feature_collection = geojson.FeatureCollection(
        merged_feature_collection["features"]
    )

    # Convert the modified FeatureCollection to a JSON string
    merged_geojson_string = geojson.dumps(merged_feature_collection, indent=2)

    # Save the GeoJSON to a file
    merged_geojson_file = (
        f"{country}_merged_dense_area_polygons_{year_selected}.geojson"
    )
    with open(merged_geojson_file, "w") as f:
        f.write(merged_geojson_string)

    print(f"Merged GeoJSON polygons saved as '{merged_geojson_file}'")

    # Load the merged polygons from the GeoJSON file
    merged_gdf = gpd.read_file(merged_geojson_file)

    # Create a GeoDataFrame for the original DataFrame
    original_gdf = gpd.GeoDataFrame(
        boats_no_typhoons,
        geometry=gpd.points_from_xy(
            boats_no_typhoons["Lon_DNB"], boats_no_typhoons["Lat_DNB"]
        ),
        crs="EPSG:4326",
    )

    # Perform a spatial join to clip the original DataFrame based on the merged polygons
    clipped_gdf = gpd.sjoin(original_gdf, merged_gdf, op="within")

    # Save the clipped data as a new CSV file
    clipped_csv_file = "clipped_original_data.csv"
    clipped_gdf.to_csv(
        os.path.join(output_path, f"{clipped_csv_file}_{country}_{year_selected}.csv")
    )

    print(f"Clipped data saved as '{clipped_csv_file}'")

    # Create GeoDataFrame for the scatter points
    gdf_scatter = gpd.GeoDataFrame(
        geometry=[Point(x, y) for x, y in zip(x_coords, y_coords)]
    )
    gdf_scatter.set_crs(epsg=4326, inplace=True)

    # Simulate GeoDataFrame for clipped_gdf
    clipped_gdf.set_crs(epsg=4326, inplace=True)

    # Plot the data
    fig, ax = plt.subplots(figsize=(10, 10))

    gdf_scatter.plot(
        ax=ax, markersize=5, color="blue", alpha=0.5, label="Fishing Boats Detected"
    )
    clipped_gdf.plot(ax=ax, color="purple", label="Fishing Grounds")
    merged_gdf.plot(ax=ax, facecolor="none", edgecolor="black", label="KDE Contour")

    minx, miny, maxx, maxy = gdf_scatter.total_bounds
    ax.set_xlim(minx, maxx)
    ax.set_ylim(miny, maxy)

    # Add OpenStreetMap basemap
    ctx.add_basemap(
        ax,
        crs=gdf_scatter.crs.to_string(),
        attribution="Map data © OpenStreetMap contributors",
    )

    plt.legend()
    plt.xlabel("Longitude")
    plt.ylabel("Latitude")
    plt.title(f"Fishing Grounds in {year_selected}")
    # plt.axis('equal')
    map_path = f"{country}_{year_selected}_map.png"
    plt.savefig(map_path)
    plt.close()
    print(f"Map saved to {map_path}")

    print(f"Clipped data saved as '{clipped_csv_file}'")
    # Plot the original data points, KDE contour, and the merged dense area polygons
    return merged_gdf, clipped_gdf, map_path
    # return merged_gdf, clipped_gdf


# Function to clip boats with typhoon occurrence using the main fishing grounds
def clip_boats_with_typhoon_occurrence(
    boats_typhoons, boats_no_typhoons, merged_gdf, year_selected, country
):
    """
    Clips fishing boat locations that experienced typhoon events to the main fishing grounds and computes boat counts for each typhoon occurrence date.

    Parameters:
    - boats_typhoons (DataFrame): Data containing fishing boat locations with typhoon occurrences.
    - boats_no_typhoons (DataFrame): Data of fishing boats without typhoon occurrences.
    - merged_gdf (GeoDataFrame): Main fishing grounds defined by KDE-derived contours.
    - year_selected (int): Year of data analysis.
    - country (str): Country code used for naming outputs.

    This function performs spatial clipping of boats with typhoon occurrences using main fishing ground polygons.
    It calculates daily and monthly averages of boat counts with and without typhoon occurrences, saving results to CSV files and returning the clipped GeoDataFrame, daily boat counts, and merged boat data.
    """

    # Create a GeoDataFrame for the original DataFrame: Boats with typhoon experience
    typhoons_gdf = gpd.GeoDataFrame(
        boats_typhoons,
        geometry=gpd.points_from_xy(
            boats_typhoons["Lon_DNB"], boats_typhoons["Lat_DNB"]
        ),
        crs="EPSG:4326",
    )

    # Perform a spatial join to clip the original DataFrame based on the merged polygons
    clipped_ty_gdf = gpd.sjoin(typhoons_gdf, merged_gdf, op="within")

    # Save the clipped data as a new CSV file -> clipped boats typhoon with contour id
    clipped_ty_gdf.to_csv(
        os.path.join(output_path, f"clipped_ty_gdf_{country}_{year_selected}.csv"),
        index=False,
    )

    # Calculate the total number of boats during typhoon occurrence (per date)
    boats_fishing_grounds = boats_typhoons["date_only"].value_counts().reset_index()
    boats_fishing_grounds.columns = ["date_only", "boats_fishing"]
    boats_fishing_grounds = boats_fishing_grounds.sort_values(by="date_only")
    boats_fishing_grounds.to_csv(
        os.path.join(
            output_path, f"boats_fishing_grounds_{country}_{year_selected}.csv"
        ),
        index=False,
    )

    # Calculate the average number of boats during typhoon occurrence
    boatsfg_per_month = (
        boats_fishing_grounds.groupby(
            boats_fishing_grounds["date_only"].dt.to_period("M")
        )["boats_fishing"]
        .mean()
        .reset_index(name="monthly_ave")
    )
    boatsfg_per_month.to_csv(
        os.path.join(output_path, f"mean_boatsfg_ty_{country}_{year_selected}.csv"),
        index=False,
    )

    # Calculate the total number of boats without typhoon occurrence (per date)
    boats_fishing_grounds_noty = (
        boats_no_typhoons["date_only"].value_counts().reset_index()
    )
    boats_fishing_grounds_noty.columns = ["date_only", "boats_fishing"]
    boats_fishing_grounds_noty = boats_fishing_grounds_noty.sort_values(by="date_only")
    boats_fishing_grounds_noty.to_csv(
        os.path.join(
            output_path, f"boats_fishing_grounds_noty_{country}_{year_selected}.csv"
        ),
        index=False,
    )

    # Calculate the average number of boats without typhoon occurrence
    boatsfg_per_month_noty = (
        boats_fishing_grounds_noty.groupby(
            boats_fishing_grounds_noty["date_only"].dt.to_period("M")
        )["boats_fishing"]
        .mean()
        .reset_index(name="monthly_ave")
    )
    boatsfg_per_month_noty.to_csv(
        os.path.join(output_path, f"mean_boatsfg_noty{country}_{year_selected}.csv"),
        index=False,
    )

    merge_boats_num = pd.concat(
        [boats_fishing_grounds_noty, boats_fishing_grounds], ignore_index=True
    )
    merge_boats_num = merge_boats_num.sort_values(by="date_only")
    merge_boats_num.to_csv(
        os.path.join(output_path, f"merge_boats_num_{country}_{year_selected}.csv"),
        index=False,
    )

    print(merge_boats_num)
    return clipped_ty_gdf, boats_fishing_grounds, merge_boats_num


def compute_clipped_boats(
    clipped_ty_gdf, boats_fishing_grounds, year_selected, country
):
    """
    Compute the number of clipped boats per fishing ground and the total number of boats per typhoon date.

    Parameters:
    - clipped_ty_gdf: GeoDataFrame containing boats clipped with typhoon occurrence.
    - boats_fishing_grounds: DataFrame containing the total number of boats per date of typhoon occurrence.
    - year_selected: The selected year for the analysis.
    - country: The country code for the analysis.

    Returns:
    - pivot_table: DataFrame containing the pivot table with clipped boat counts per fishing ground and total boats per date.
    """

    # Convert the 'date' column to a datetime object
    clipped_ty_gdf["date_only"] = pd.to_datetime(clipped_ty_gdf["date_only"])

    # Extract the date only from the datetime column
    clipped_ty_gdf["date_only"] = clipped_ty_gdf["date_only"].dt.date

    # Group by 'contour_id' and 'date_only', and then count rows in each group
    grouped_counts = (
        clipped_ty_gdf.groupby(["contour_id", "date_only"])
        .size()
        .reset_index(name="row_count")
    )

    grouped_counts["date_only"] = pd.to_datetime(grouped_counts["date_only"])

    # Convert 'date_only' column in boats_fishing_grounds to datetime
    boats_fishing_grounds["date_only"] = pd.to_datetime(
        boats_fishing_grounds["date_only"]
    )

    # Merge the grouped counts with boats_fishing_grounds
    grouped_counts = pd.merge(
        grouped_counts,
        boats_fishing_grounds[["date_only", "boats_fishing"]],
        on="date_only",
        how="left",
    )

    # Create a pivot table with 'date_only' as index and 'contour_id' as columns
    pivot_table = grouped_counts.pivot(
        index="date_only", columns=["contour_id"], values="row_count"
    )

    # Add the total number of boats per date
    pivot_table["boats_fishing"] = grouped_counts.groupby("date_only")[
        "boats_fishing"
    ].first()

    # Reset the index of the pivot table
    pivot_table = pivot_table.reset_index()

    # Save the pivot table as a CSV file
    pivot_table.to_csv(
        os.path.join(output_path, f"count_grounds_{country}_{year_selected}.csv"),
        index=False,
    )
    print(pivot_table)
    return pivot_table


def compute_clipped_boats_no_typhoon(
    clipped_gdf, boats_no_typhoons, year_selected, country
):
    """
    Compute the number of clipped boats per fishing ground without typhoon occurrence, and the total number of boats per date of typhoon occurrence.

    Parameters:
    - clipped_gdf: GeoDataFrame containing boats without typhoon occurrence.
    - boats_no_typhoons: DataFrame containing the number of boats per date without typhoon occurrence.
    - year_selected: The selected year for the analysis.
    - country: The country code for the analysis.

    Returns:
    - pivot_table2: DataFrame containing the pivot table with clipped boat counts per fishing ground and total boats per date.
    """

    # Convert the 'date' column to a datetime object
    clipped_gdf["date_only"] = pd.to_datetime(clipped_gdf["date_only"])

    # Extract the date only from the datetime column
    clipped_gdf["date_only"] = clipped_gdf["date_only"].dt.date

    # Group by 'contour_id' and 'date_only', and then count rows in each group
    grouped_counts2 = (
        clipped_gdf.groupby(["contour_id", "date_only"])
        .size()
        .reset_index(name="row_count")
    )

    # Convert 'date_only' column in grouped_counts2 to datetime
    grouped_counts2["date_only"] = pd.to_datetime(grouped_counts2["date_only"])

    # Calculate the total number of boats without typhoon occurrence (per date)
    boats_fishing_grounds_no_ty = (
        boats_no_typhoons["date_only"].value_counts().reset_index()
    )
    boats_fishing_grounds_no_ty.columns = ["date_only", "boats_fishing"]
    boats_fishing_grounds_no_ty = boats_fishing_grounds_no_ty.sort_values(
        by="date_only"
    )

    # Convert 'date_only' column in boats_fishing_grounds_no_ty to datetime
    boats_fishing_grounds_no_ty["date_only"] = pd.to_datetime(
        boats_fishing_grounds_no_ty["date_only"]
    )

    # Merge the grouped counts with boats_fishing_grounds_no_ty
    grouped_counts2 = pd.merge(
        grouped_counts2,
        boats_fishing_grounds_no_ty[["date_only", "boats_fishing"]],
        on="date_only",
        how="left",
    )

    # Create a pivot table with 'date_only' as index and 'contour_id' as columns
    pivot_table2 = grouped_counts2.pivot(
        index="date_only", columns=["contour_id"], values="row_count"
    )

    # Add the total number of boats per date
    pivot_table2["boats_fishing"] = grouped_counts2.groupby("date_only")[
        "boats_fishing"
    ].first()

    # Reset the index of the pivot table
    pivot_table2 = pivot_table2.reset_index()

    # Save the pivot table as a CSV file
    pivot_table2.to_csv(
        os.path.join(output_path, f"count_grounds_no_ty_{country}_{year_selected}.csv"),
        index=False,
    )
    print(pivot_table2)
    return pivot_table2


def calculate_centroids(merged_gdf):
    """
    Calculates the centroids of Polygon and MultiPolygon geometries in a GeoDataFrame.

    Parameters:
    - merged_gdf (GeoDataFrame): GeoDataFrame containing Polygon and MultiPolygon geometries.

    This function computes the centroid for each geometry, adding `lat` and `lon` columns for the centroid coordinates.
    The resulting GeoDataFrame, including centroid coordinates, is saved to 'centers.csv' and returned.
    """

    read_poly = merged_gdf.copy()

    # Function to compute centroids for Polygon or MultiPolygon geometries
    def compute_centroid(geom):
        if geom.geom_type == "Polygon":
            return geom.centroid
        elif geom.geom_type == "MultiPolygon":
            return (
                geom.representative_point()
            )  # Use a representative point for MultiPolygon
        else:
            raise ValueError(f"Unsupported geometry type: {geom.geom_type}")

    # Calculate the centroid for each geometry
    read_poly["centroid"] = read_poly.geometry.apply(compute_centroid)
    read_poly["lat"] = read_poly["centroid"].y
    read_poly["lon"] = read_poly["centroid"].x

    # Save to CSV
    read_poly.to_csv(
        os.path.join(output_path, f"centers_{country}_{year_selected}.csv"), index=False
    )

    return read_poly


def filter_cyclone_points(lin11d, read_eez, month):
    """
    Filter cyclone points that are within the EEZ and meet the criteria of being present for at least one day.

    Parameters:
    - lin11d: DataFrame containing cyclone points.
    - read_eez: GeoDataFrame containing the EEZ boundaries.
    - month: Integer representing the month for which to filter cyclone points.

    Returns:
    - filtered_points: DataFrame containing filtered cyclone points.
    """

    lin11d["ISO_TIME"] = pd.to_datetime(lin11d["ISO_TIME"], errors="coerce")
    lin11d["date_only"] = lin11d["ISO_TIME"].dt.date
    lin11d["date_only"] = pd.to_datetime(lin11d["date_only"])
    lin11d["month"] = pd.to_numeric(
        lin11d["month"], errors="coerce", downcast="integer"
    )

    # cyclone_points_month_df = lin11d[lin11d['date_only'].dt.month == month]
    cyclone_points_month_df = lin11d[lin11d["month"] == month]

    # Identify cyclone names that have points within the EEZ
    cyclone_names_inside_eez = set()
    for index, cyclone_point in cyclone_points_month_df.iterrows():
        cyclone_name = cyclone_point["NAME"]
        if any(read_eez.geometry.contains(cyclone_point.geometry)):
            cyclone_names_inside_eez.add(cyclone_name)

    cyclones_inside_eez = cyclone_points_month_df[
        cyclone_points_month_df["NAME"].isin(cyclone_names_inside_eez)
    ]
    points_inside_eez = gpd.sjoin(
        cyclones_inside_eez, read_eez, op="within", how="inner"
    )

    # Calculate entry and exit dates within the EEZ
    points_inside_eez["entered_eez_date"] = points_inside_eez.groupby("NAME")[
        "date_only"
    ].transform("min")
    points_inside_eez["within_eez_date"] = points_inside_eez.groupby("NAME")[
        "date_only"
    ].transform("max")

    # New criteria (a) = minimum of 1 day inside EEZ
    # Merge the processed dates back to cyclones_inside_eez
    cyclones_inside_eez2 = cyclones_inside_eez.merge(
        points_inside_eez[["NAME", "entered_eez_date", "within_eez_date"]],
        on="NAME",
        how="left",
    )
    cyclones_inside_eez2["days_inside_eez"] = (
        cyclones_inside_eez2["within_eez_date"]
        - cyclones_inside_eez2["entered_eez_date"]
    ).dt.days

    # Exclude cyclone points within EEZ for less than 1 day
    filtered_points = cyclones_inside_eez2[cyclones_inside_eez2["days_inside_eez"] >= 1]

    return filtered_points


def prepare_storm_speed_data(all_filtered, clipped_ty_gdf):
    """
    Prepare dataset for the generation of maximum storm speed per month.

    Parameters:
    - all_filtered: DataFrame containing filtered cyclone points from the cyclone season.
    - clipped_ty_gdf: GeoDataFrame containing boats within the typhoon period.

    Returns:
    - test_stmspeed: DataFrame combining filtered cyclones and boats within the typhoon period.
    """
    # Convert date columns to datetime format
    all_filtered["date_only"] = pd.to_datetime(all_filtered["date_only"])
    clipped_ty_gdf["date_only"] = pd.to_datetime(clipped_ty_gdf["date_only"])

    # Combine the filtered cyclones and the boats within the typhoon period
    test_stmspeed = pd.merge(all_filtered, clipped_ty_gdf, on="date_only")
    print(test_stmspeed.head())
    return test_stmspeed


def calculate_storm_speed(all_filtered, clipped_ty_gdf):
    """
    Calculates the mean and maximum storm speeds for dates of typhoon occurrences.

    Parameters:
    - all_filtered (DataFrame): Data containing storm speed and other attributes, with 'date_only' column.
    - clipped_ty_gdf (GeoDataFrame): Clipped data of boats with typhoon occurrences, containing 'date_only' column.

    This function merges storm speed data with typhoon occurrence dates, then calculates the daily mean storm speed.
    Monthly maximum storm speeds are also computed and saved to CSV files. The function returns DataFrames of daily mean
    and monthly maximum storm speeds.
    """

    all_filtered["date_only"] = pd.to_datetime(all_filtered["date_only"])
    clipped_ty_gdf["date_only"] = pd.to_datetime(clipped_ty_gdf["date_only"])

    test_stmspeed = pd.merge(all_filtered, clipped_ty_gdf, on="date_only")

    if test_stmspeed.empty:
        storm_spd_mean_df0 = pd.DataFrame(columns=["date_only", "stm_spd_mean", "NAME"])
        max_stmspd0 = pd.DataFrame(columns=["date_only", "storm_speed", "NAME"])
    else:
        # Group by date and calculate mean storm speed, keeping 'NAME'
        storm_spd_mean0 = (
            test_stmspeed.groupby(["date_only", "NAME"])["STORM_SPD"].mean().round(1)
        )
        storm_spd_mean_df0 = storm_spd_mean0.reset_index()
        storm_spd_mean_df0.columns = ["date_only", "NAME", "stm_spd_mean"]

        # Ensure 'date_only' remains a datetime object
        storm_spd_mean_df0["date_only"] = pd.to_datetime(
            storm_spd_mean_df0["date_only"]
        ).dt.date
        storm_spd_mean_df0["date_only"] = pd.to_datetime(
            storm_spd_mean_df0["date_only"]
        )

        # Find the maximum storm speed for each month
        result0 = storm_spd_mean_df0.groupby(
            storm_spd_mean_df0["date_only"].dt.to_period("M")
        ).apply(lambda x: x.loc[x["stm_spd_mean"].idxmax()])
        result0.reset_index(drop=True, inplace=True)
        result0["storm_speed"] = result0["stm_spd_mean"]

        # Select the relevant columns
        max_stmspd_cols0 = ["date_only", "storm_speed", "NAME"]
        max_stmspd0 = result0[max_stmspd_cols0]

    storm_spd_mean_df0.to_csv(
        os.path.join(output_path, f"storm_spd_mean_df0{country}_{year_selected}.csv"),
        index=False,
    )
    max_stmspd0.to_csv(
        os.path.join(output_path, f"max_stmspd0_{country}_{year_selected}.csv"),
        index=False,
    )

    print(max_stmspd0)
    return storm_spd_mean_df0, max_stmspd0


def haversine_distance(lat1, lon1, lat2, lon2):
    """
    Calculate the Haversine distance between two geographical points.

    Parameters:
    - lat1, lon1: Latitude and longitude of the first point.
    - lat2, lon2: Latitude and longitude of the second point.

    Returns:
    - Distance in kilometers between the two points.
    """
    start_coords = (lat1, lon1)
    end_coords = (lat2, lon2)
    return geodesic(start_coords, end_coords).kilometers


def calculate_min_distance(storm_spd_mean_df0, lin11d, clipped_ty_gdf, read_poly):
    """
    Compute the minimum distance between cyclones and fishing grounds for each date.

    Parameters:
    - storm_spd_mean_df0: DataFrame containing storm speed data with 'date_only' column.
    - lin11d: DataFrame containing cyclone points with 'date_only' column.
    - clipped_ty_gdf: DataFrame containing clipped typhoon data with 'date_only' column.
    - read_poly: GeoDataFrame containing centroids of fishing grounds with 'lat' and 'lon' columns.

    Returns:
    - pivot_table3: DataFrame containing the minimum distance per date and contour_id.
    """

    # Convert date columns to datetime format
    storm_spd_mean_df0["date_only"] = pd.to_datetime(storm_spd_mean_df0["date_only"])
    lin11d["date_only"] = pd.to_datetime(lin11d["date_only"])
    clipped_ty_gdf["date_only"] = pd.to_datetime(clipped_ty_gdf["date_only"])

    # Check if the DataFrames are not empty before performing merge operations
    if not storm_spd_mean_df0.empty and not lin11d.empty:
        # Merge storm speed data with cyclone data
        # typhoon_criteria = pd.merge(storm_spd_mean_df0, lin11d, on='date_only')
        typhoon_criteria = pd.merge(
            storm_spd_mean_df0, lin11d, on=["date_only", "NAME"]
        )

        # Check if typhoon_criteria and read_poly are not empty before merging
        if not typhoon_criteria.empty and not read_poly.empty:
            # Perform one-to-many merge between centroids and cyclones
            daily_boats_typhoons2 = pd.merge(
                read_poly.assign(key=1),
                typhoon_criteria.assign(key=1),
                on="key",
                how="outer",
            ).drop(columns="key")

            # Calculating the minimum distance per date
            def haversine_distance(lat, lon, LAT, LON):
                start_coords = (
                    lat,
                    lon,
                )  # Latitude and longitude for the first set of coordinates
                end_coords = (
                    LAT,
                    LON,
                )  # Latitude and longitude for the second set of coordinates
                return geodesic(start_coords, end_coords).kilometers

            # Create the "distance" column
            daily_boats_typhoons2["distance"] = daily_boats_typhoons2.apply(
                lambda row: haversine_distance(
                    row["lat"], row["lon"], row["LAT"], row["LON"]
                ),
                axis=1,
            ).round(1)

            # Generate the monthly minimum distance of cyclones from centroids
            # boats_centroid_near = daily_boats_typhoons2.groupby(daily_boats_typhoons2['date_only'].dt.to_period('M')).apply(lambda x: x.loc[x['distance'].idxmin()])
            boats_centroid_near = daily_boats_typhoons2.groupby(
                [daily_boats_typhoons2["date_only"].dt.to_period("M"), "NAME"]
            ).apply(lambda x: x.loc[x["distance"].idxmin()])
            boats_centroid_near.reset_index(drop=True, inplace=True)

            # cols_boats_centroid_near = ['date_only', 'distance']
            cols_boats_centroid_near = ["date_only", "NAME", "distance"]
            min_dist_boats_centroid = boats_centroid_near[cols_boats_centroid_near]

            # Group by 'date_only' and 'contour_id'
            # grouped = daily_boats_typhoons2.groupby(['date_only', 'contour_id'])
            grouped = daily_boats_typhoons2.groupby(["date_only", "contour_id", "NAME"])

            # Calculate the minimum distance for each group
            result = grouped["distance"].min()

            # Pivot the data to create a pivot table
            pivot_table2 = result.reset_index().pivot(
                index=["date_only", "NAME"], columns="contour_id", values="distance"
            )
            pivot_table2 = pivot_table2.reset_index()

            pivot_table3 = pivot_table2
        else:
            # If typhoon_criteria or read_poly are empty, create empty DataFrames
            daily_boats_typhoons2 = pd.DataFrame(
                columns=["lat", "lon", "LAT", "LON", "date_only", "NAME", "distance"]
            )
            pivot_table2 = pd.DataFrame(columns=["date_only"])
            pivot_table3 = pivot_table2
    else:
        # If storm_spd_mean_df0 or lin11d are empty, create empty DataFrames
        typhoon_criteria = pd.DataFrame(
            columns=["date_only", "LAT", "LON", "STORM_SPD", "NAME"]
        )
        daily_boats_typhoons2 = pd.DataFrame(
            columns=["lat", "lon", "LAT", "LON", "date_only", "NAME", "distance"]
        )
        pivot_table2 = pd.DataFrame(columns=["date_only"])
        pivot_table3 = pivot_table2

    print(pivot_table3)
    return pivot_table3


# New function to finalize data for ingestion
def finalize_data_for_ingestion(
    test_stmspeed, storm_spd_mean_df0, pivot_table, pivot_table3, country, year_selected
):
    """
    Calculate the maximum storm speed per date and merge with other dataframes.

    Parameters:
    - test_stmspeed: DataFrame containing storm speed data with 'date_only' and 'STORM_SPD' columns.
    - storm_spd_mean_df0: DataFrame containing storm speed mean data with 'date_only' column.
    - pivot_table2: DataFrame containing distance data for further merging.
    - pivot_table: DataFrame containing ground data for further merging.
    - country: Country code for naming the output CSV file.
    - year_selected: Selected year for naming the output CSV file.

    Returns:
    - pivot_table2: Updated DataFrame with maximum storm speed and additional data.
    """

    # Convert date columns to datetime format
    print(test_stmspeed)
    test_stmspeed["date_only"] = pd.to_datetime(test_stmspeed["date_only"])
    storm_spd_mean_df0["date_only"] = pd.to_datetime(storm_spd_mean_df0["date_only"])

    # Check if test_stmspeed and storm_spd_mean_df0 are not empty before performing operations
    if not test_stmspeed.empty and not storm_spd_mean_df0.empty:
        # Calculating the max storm speed per date
        storm_spd_max = (
            test_stmspeed.groupby(["date_only", "NAME"])["STORM_SPD"]
            .max()
            .reset_index()
        )
        storm_spd_max.columns = ["date_only", "NAME", "stm_spd_max"]
        storm_spd_max["date_only"] = pd.to_datetime(storm_spd_max["date_only"])

        # Merge with storm_spd_mean_df0 on both 'date_only' and 'NAME' to retain the storm name
        storm_spd_max = pd.merge(
            storm_spd_max, storm_spd_mean_df0, on=["date_only", "NAME"]
        )

        # Check if pivot_table2 and pivot_table are not empty before merging
        if not pivot_table3.empty and not pivot_table.empty:
            # Combine dataframes
            pivot_table3 = pd.merge(
                storm_spd_max, pivot_table3, on=["date_only", "NAME"]
            )
            pivot_table3 = pd.merge(pivot_table3, pivot_table, on="date_only")

            # Get the current column names
            column_names = pivot_table3.columns.tolist()

            # Identify the columns to be renamed (skipping 'date_only', 'NAME', 'stm_spd_max', 'stm_spd_mean')
            columns_to_rename = column_names[4:-1]

            # Create a dictionary to rename columns dynamically with prefixes
            new_column_names = {}

            # Add prefixes for the first half of columns
            for i, column in enumerate(
                columns_to_rename[: len(columns_to_rename) // 2]
            ):
                new_column_names[column] = f"distance_{i}"

            # Add prefixes for the second half of columns
            for i, column in enumerate(
                columns_to_rename[len(columns_to_rename) // 2 :]
            ):
                new_column_names[column] = f"ground_{i}"

            # Update column names
            pivot_table_final = pivot_table3.rename(columns=new_column_names)

            # Fill NaN values with 0
            pivot_table_final = pivot_table_final.fillna(0)

            # Identify all columns that start with 'distance_' dynamically
            distance_columns = [
                col for col in pivot_table_final.columns if col.startswith("distance_")
            ]

            # Calculate the sum of all 'distance_' columns for each row
            pivot_table_final["total_distance"] = pivot_table_final[
                distance_columns
            ].sum(axis=1)

            # Filter to keep only the row with minimum 'total_distance' for each date
            pivot_table_final = pivot_table_final.loc[
                pivot_table_final.groupby("date_only")["total_distance"].idxmin()
            ]

            # Drop the 'total_distance' column
            pivot_table_final = pivot_table_final.drop(columns=["total_distance"])

            # Save to CSV
            pivot_table_final.to_csv(
                f"{country}_logdatadf_py_new_{year_selected}_all.csv", index=False
            )

            # Display the resulting dataframe
            print(pivot_table_final)
        else:
            print("pivot_table2 or pivot_table is empty. Cannot merge.")
            pivot_table_final = pd.DataFrame()
    else:
        print(
            "test_stmspeed or storm_spd_mean_df0 is empty. Cannot perform calculations."
        )

    return pivot_table_final


# Combining all
def main():
    try:
        # Step 1: Download VIIRS data
        print("Step 1: Download VIIRS data")
        download_viirs_data(year_selected, country, viirs_path, cyclone_seasons)

        # Step 2: Merge VIIRS data
        print("Step 2: Merge VIIRS data")
        df_append = merge_viirs_data(viirs_path, year_selected, country, output_path)

        # Step 3: Download and process cyclone data
        print("Step 3: Download and process cyclone data")
        filtered_tracks = download_and_process_cyclone_data(
            gis_path, cyclone_seasons, country, year_selected
        )
        # filtered_tracks = read_filtered_tracks(gis_path, year_selected)

        print("Step 4: Get shapefiles from GIS")
        read_eez, wrddsf, wrdph = get_shapefiles_from_gis(gis_path)

        print("Step 5: Post-process VIIRS data")
        t = post_process_viirs_data(df_append, output_path)

        print("Step 6: Post-process typhoon tracks")
        lin11d, lin11b = post_process_typhoon_tracks(
            filtered_tracks,
            cyclone_seasons,
            year_selected,
            country,
            read_eez,
            output_path,
        )

        print("Step 7: Process data for country")
        unique_dates_td, td, all_filtered = process_data_for_country(
            country, year_selected, t, lin11d, read_eez, cyclone_seasons, output_path
        )

        print("Step 8: Post-process boats and typhoons")
        (
            lin11d_clipped,
            boats_no_typhoons,
            boats_typhoons,
            boats_per_month,
            boats_ty_per_month,
            boats_per_date,
            boats_per_date_ty,
        ) = post_process_boats_and_typhoons(
            lin11d, td, read_eez, year_selected, country, output_path
        )

        print("Step 9: Determine fishing grounds")
        merged_gdf, clipped_gdf, map_path = determine_fishing_grounds(
            boats_no_typhoons, year_selected, country
        )

        print("Step 10: Clip boats with typhoon occurrence")
        clipped_ty_gdf, boats_fishing_grounds, merge_boats_num = (
            clip_boats_with_typhoon_occurrence(
                boats_typhoons, boats_no_typhoons, merged_gdf, year_selected, country
            )
        )

        print("Step 11: Calculate centroids")
        read_poly = calculate_centroids(merged_gdf)

        print("Step 12: Compute clipped boats")
        pivot_table = compute_clipped_boats(
            clipped_ty_gdf, boats_fishing_grounds, year_selected, country
        )

        print("Step 13: Compute clipped boats no typhoon")
        pivot_table2 = compute_clipped_boats_no_typhoon(
            clipped_gdf, boats_no_typhoons, year_selected, country
        )

        print("Step 14: Prepare storm speed data")
        test_stmspeed = prepare_storm_speed_data(all_filtered, clipped_ty_gdf)

        print("Step 15: Calculate storm speed")
        storm_spd_mean_df0, max_stmspd0 = calculate_storm_speed(
            all_filtered, clipped_ty_gdf
        )

        print("Step 16: Calculate minimum distance")
        pivot_table3 = calculate_min_distance(
            storm_spd_mean_df0, lin11d, clipped_ty_gdf, read_poly
        )

        print("Step 17: Finalize data for ingestion")
        pivot_table_final = finalize_data_for_ingestion(
            test_stmspeed,
            storm_spd_mean_df0,
            pivot_table,
            pivot_table3,
            country,
            year_selected,
        )

        print("All steps completed successfully")

    except Exception as e:
        print(f"An error occurred: {e}")


if __name__ == "__main__":
    main()
