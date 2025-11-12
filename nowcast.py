# flake8: noqa: E501
import gzip
import math
import os
import re
import sys
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Dict, List

import contextily as ctx
import geopandas as gpd
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import pandas as pd
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from geopy.distance import geodesic
from matplotlib import patheffects
from shapely.geometry import Point, Polygon, box, shape

from config import cyclone_seasons, gis_path, output_path, root_path, viirs_path
from processor import get_shapefiles_from_gis, haversine_distance
from src.auth import get_access_token

# Remove the command line argument parsing since this will be called as a module
# if len(sys.argv) != 3:
#     print("Usage: python3 test_demo.py <country> <year_selected>")
#     sys.exit(1)

# country = sys.argv[1]
# year_selected = sys.argv[2]

# print(f"Processing data for country: {country} and year: {year_selected}")

# Set environment variables for config.py to read
# os.environ["year_selected"] = str(year_selected)
# os.environ["country"] = country


# Ensure the config file is correctly resolved
def get_config_path():
    if getattr(sys, "frozen", False):
        base_path = sys._MEIPASS
        return os.path.join(base_path, ".app_config")
    else:
        return ".app_config"


# Load environment variables
config_path = get_config_path()
load_dotenv(config_path)


def get_latest_viirs_date(base_url):
    """
    Fetch the latest date from the VIIRS daily data source.

    Parameters:
    - base_url (str): URL of the VIIRS daily data source.

    Returns:
    - latest_date (datetime): The latest date available in the VIIRS data.
    """
    token = get_access_token()
    headers = {"Authorization": f"Bearer {token}"}

    response = requests.get(base_url, headers=headers)

    if response.status_code != 200:
        raise Exception(
            f"Failed to access VIIRS data source: status code {response.status_code}"
        )

    soup = BeautifulSoup(response.content, "html.parser")
    dates = []

    for link in soup.find_all("a", href=True):
        href = link["href"]
        match = re.search(r"VBD_npp_d(\d{8})_phl_noaa_ops_v23\.csv(?:\.gz)?", href)
        if match:
            date_str = match.group(1)
            try:
                date = datetime.strptime(date_str, "%Y%m%d")
                dates.append(date)
            except ValueError as e:
                print("❌ Date parsing error:", e)

    if not dates:
        raise ValueError("🚨 No valid VIIRS dates found in the source.")

    latest_date = max(dates)
    print("🟢 Latest VIIRS date available:", latest_date)
    return latest_date


def get_available_viirs_dates(base_url, country):
    """Returns a set of dates for which VIIRS files exist on the server."""
    token = get_access_token()
    headers = {"Authorization": f"Bearer {token}"}
    response = requests.get(base_url, headers=headers)

    if response.status_code != 200:
        raise Exception("❌ Failed to access VIIRS data source")

    soup = BeautifulSoup(response.content, "html.parser")
    available_dates = set()

    for link in soup.find_all("a", href=True):
        href = link["href"]
        match = re.search(
            rf"VBD_npp_d(\d{{8}})_{country}_noaa_ops_v23\.csv(?:\.gz)?", href
        )
        if match:
            date_str = match.group(1)
            available_dates.add(datetime.strptime(date_str, "%Y%m%d").date())

    return available_dates


def process_cyclone_data(country, read_eez, output_path, local_zip_path=None):
    """
    Simplifies cyclone data processing:
    - Downloads IBTrACS data.
    - Filters by country, year, and missing data threshold.
    - Clips to EEZ and calculates storm speed statistics.

    Parameters:
    - country (str): Country code (ISO3 format).
    - read_eez (GeoDataFrame): EEZ boundary GeoDataFrame.
    - output_path (str): Directory for saving outputs.

    Returns:
    - DataFrames for filtered data and storm speed statistics.
    """
    # Step 1: Download IBTrACS data
    tracks_file_name = "IBTrACS.last3years.list.v04r01.points.zip"
    if local_zip_path and os.path.exists(local_zip_path):
        print(f"Using local ZIP file from: {local_zip_path}")
        try:
            # Attempt to read the file using GeoPandas
            tracks_file_path = local_zip_path
            filtered_gdf_1 = gpd.read_file(tracks_file_path)
        except Exception as e:
            raise ValueError(
                f"Failed to read the uploaded file. Ensure it is a valid geospatial file (Shapefile, GeoJSON, etc.): {e}"
            )

    else:
        print(f"Downloading {tracks_file_name} from IBTrACS.")
        base_url = "https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/shapefile/"
        response = requests.get(base_url)
        if response.status_code != 200:
            raise Exception(
                f"Failed to access IBTrACS data source: status code {response.status_code}"
            )

        soup = BeautifulSoup(response.content, "html.parser")
        zip_link = None
        for a in soup.find_all("a", href=True):
            if tracks_file_name in a["href"]:
                zip_link = base_url + a["href"]
                break

        if not zip_link:
            raise Exception(
                f"ZIP file link for {tracks_file_name} not found on the page."
            )

        tracks_file_path = os.path.join(gis_path, tracks_file_name)
        zip_response = requests.get(zip_link)
        if zip_response.status_code == 200:
            with open(tracks_file_path, "wb") as f:
                f.write(zip_response.content)
        else:
            raise Exception(
                f"Failed to download ZIP file: status code {zip_response.status_code}"
            )

        if not zipfile.is_zipfile(tracks_file_path):
            raise Exception("The provided file is not a valid ZIP file.")

        with zipfile.ZipFile(tracks_file_path, "r") as zip_ref:
            zip_ref.extractall(gis_path)

        shapefile_path = os.path.join(
            gis_path, tracks_file_name.replace(".zip", ".shp")
        )
        filtered_gdf_1 = gpd.read_file(shapefile_path)

    filtered_gdf_1["datetime"] = pd.to_datetime(
        filtered_gdf_1["ISO_TIME"], errors="coerce"
    )
    # filtered_gdf_1 = filtered_gdf_1[filtered_gdf_1["datetime"] >= start_date]

    # Determine if IBTrACS or local input was used
    used_ibtracs = not (local_zip_path and os.path.exists(local_zip_path))

    # func for filtering the recent cyclones (current month)
    now = pd.Timestamp.now()

    if used_ibtracs:
        # IBTrACS filter: current month only
        # filtered_gdf_1 = filtered_gdf_1[
        #     (filtered_gdf_1["datetime"].dt.month == now.month)
        #     & (filtered_gdf_1["datetime"].dt.year == now.year)
        # ]
        # print(filtered_gdf_1)
        today = now.normalize()  # Strip time part if needed
        one_week_ago = today - pd.Timedelta(days=7)

        filtered_gdf_1 = filtered_gdf_1[
            (filtered_gdf_1["datetime"] >= one_week_ago)
            & (filtered_gdf_1["datetime"] <= today)
        ]
        print(filtered_gdf_1)
    else:
        # Local shapefile filter: now to 3 weeks in the future
        max_allowed = now + pd.Timedelta(days=21)
        filtered_gdf_1 = filtered_gdf_1[
            (filtered_gdf_1["datetime"] >= now)
            & (filtered_gdf_1["datetime"] <= max_allowed)
        ]

    # Validate the data
    required_columns = {"ISO_TIME", "STORM_SPD", "USA_WIND", "NAME", "geometry"}
    missing_columns = required_columns - set(filtered_gdf_1.columns)
    if missing_columns:
        raise ValueError(
            f"Uploaded data is missing required columns: {missing_columns}"
        )

    filtered_gdf_1["year"] = pd.to_datetime(
        filtered_gdf_1["ISO_TIME"], errors="coerce"
    ).dt.year
    filtered_gdf_1["month"] = pd.to_datetime(
        filtered_gdf_1["ISO_TIME"], errors="coerce"
    ).dt.month

    filtered_gdf_1["date_only"] = pd.to_datetime(
        filtered_gdf_1["ISO_TIME"], errors="coerce"
    )

    # if filtered_gdf_1.empty:
    #     raise ValueError(
    #         "🛑 No typhoon data qualified after filtering. Only typhoons within the current month and year are allowed."
    #     )
    if filtered_gdf_1.empty:
        if used_ibtracs:
            raise ValueError(
                "🛑 No typhoon data qualified from IBTrACS. Only cyclones within the current month are processed."
            )
        else:
            raise ValueError(
                "🛑 No typhoon entries fall within the valid period. Local shapefiles must include dates from today up to 3 weeks in the future."
            )
        return None

    filtered_gdf_1.drop(columns=["date_only"], inplace=True)

    # Filter columns with less than 70% missing data
    filtered_gdf_1 = filtered_gdf_1.loc[:, filtered_gdf_1.isna().mean() < 0.7]

    # gdf = filtered_gdf_1[
    #     (filtered_gdf_1["month"] >= 6) & (filtered_gdf_1["month"] <= 12)
    # ]

    gdf = filtered_gdf_1
    gdf["datetime"] = pd.to_datetime(gdf["ISO_TIME"], errors="coerce")
    gdf["date_only"] = gdf["datetime"].dt.date

    if gdf.empty:
        raise ValueError("No cyclones within the required pre-processing parameters.")
        print("No cyclones within the required pre-processing parameters.")
        return None

    # Step 3: Clip to EEZ
    eez = read_eez
    clipped_gdf = gpd.clip(gdf, eez)
    # print(clipped_gdf["NAME"].unique)

    clipped_gdf["datetime"] = pd.to_datetime(clipped_gdf["ISO_TIME"], errors="coerce")
    clipped_gdf["date_only"] = clipped_gdf["datetime"].dt.date

    # Step 4: Calculate storm speed statistics
    clipped_gdf["storm_speed"] = clipped_gdf["STORM_SPD"]

    # Calculate the minimum and maximum dates for each cyclone
    clipped_gdf["NAME"] = clipped_gdf["NAME"].fillna(
        "UNNAMED"
    )  # Handle missing names if needed

    # Spatially filter cyclone points within the EEZ
    cyclones_inside_eez = gpd.sjoin(clipped_gdf, eez, predicate="within", how="inner")

    # Group by cyclone NAME and calculate the entry and exit dates within the EEZ
    cyclone_duration_eez = cyclones_inside_eez.groupby("NAME").agg(
        start_dt=("datetime", "min"), end_dt=("datetime", "max")
    )

    # Calculate duration in hours (not days)
    cyclone_duration_eez["hours_inside_eez"] = (
        cyclone_duration_eez["end_dt"] - cyclone_duration_eez["start_dt"]
    ).dt.total_seconds() / 3600
    # print(cyclone_duration_eez)

    # Keep cyclones that span at least 24 hours inside EEZ
    valid_cyclones_eez = cyclone_duration_eez[
        cyclone_duration_eez["hours_inside_eez"] >= 24
    ].index

    filtered_gdf_1 = cyclones_inside_eez[
        cyclones_inside_eez["NAME"].isin(valid_cyclones_eez)
    ]

    # print(filtered_gdf_1["NAME"].unique)
    if filtered_gdf_1.empty:
        raise ValueError(
            "🌀 Typhoons found, but none intersect with the EEZ for at least 24hrs."
            "You may upload a new typhoon track or try again later."
        )
        print("Cyclones found within the season. Proceeding with processing.")
        return None

    daily_stats = (
        filtered_gdf_1.groupby(["date_only", "NAME"])
        .agg(
            stm_spd_mean=("storm_speed", "mean"),
            stm_spd_max=("storm_speed", "max"),
            USA_WIND=("USA_WIND", "max"),
        )
        .reset_index()
    )
    daily_stats["stm_spd_mean"] = daily_stats["stm_spd_mean"].round(1)
    daily_stats["stm_spd_max"] = daily_stats["stm_spd_max"].round(1)
    daily_stats["USA_WIND"] = daily_stats["USA_WIND"].round(1)
    print("📌 Columns in filtered_gdf_1:", filtered_gdf_1.columns.tolist())
    print("📌 daily_stats columns:", daily_stats.columns.tolist())

    # Save results
    daily_stats.to_csv(os.path.join(output_path, "storm_speed_stats.csv"), index=False)

    return gdf, daily_stats, filtered_gdf_1


def get_cyclone_free_dates_from_gdf(filtered_gdf_1, days_needed=31):
    """
    Given a filtered IBTrACS GeoDataFrame, returns 31 cyclone-free days prior to the latest cyclone date.

    Parameters:
    - filtered_gdf_1 (GeoDataFrame): Already-filtered IBTrACS dataframe with 'datetime' column.
    - days_needed (int): Number of cyclone-free days required.

    Returns:
    - List of date objects (clean days) or an empty list if insufficient.
    """

    if "datetime" not in filtered_gdf_1.columns or "NAME" not in filtered_gdf_1.columns:
        raise ValueError("GeoDataFrame must contain 'datetime' and 'NAME' columns.")

    if filtered_gdf_1.empty:
        print("⚠️ IBTrACS data is empty. Cannot compute clean baseline.")
        return []

    # Step 1: Collect all cyclone dates per storm
    filtered_gdf_1["date_only"] = filtered_gdf_1["datetime"].dt.date

    print("\n📄 IBTrACS Cyclone Dates Preview:")
    print(
        filtered_gdf_1[["NAME", "datetime"]]
        .sort_values("datetime")
        .to_string(index=False)
    )

    cyclone_date_set = set(filtered_gdf_1["date_only"])

    result = {}

    for name, group in filtered_gdf_1.groupby("NAME"):
        earliest_date = group["datetime"].min().date()
        print(f"\n📌 Cyclone {name} starts on {earliest_date}")
        cursor = earliest_date - timedelta(days=1)
        clean_days = []

        while len(clean_days) < days_needed:
            status = (
                "🟢 CYCLONE-FREE"
                if cursor not in cyclone_date_set
                else "🔴 CYCLONE DAY"
            )
            print(f"{cursor}: {status}")
            if cursor not in cyclone_date_set:
                clean_days.append(cursor)
            cursor -= timedelta(days=1)
            if cursor < date(2012, 1, 1):
                print("⚠️ Reached IBTrACS historical limit.")
                break

        if clean_days:
            result[name] = sorted(
                [
                    pd.to_datetime(d).date() if isinstance(d, str) else d
                    for d in clean_days
                ]
            )
            print(
                f"✅ {name}: {len(clean_days)} clean days from {result[name][0]} to {result[name][-1]}"
            )
        else:
            print(f"❌ No clean days found for {name}.")

    return result


def get_baseline_dates_from_viirs_latest(
    filtered_gdf_1, days_needed, viirs_base_url, country
):
    """
    If cyclone dates are in the future but within 21 days of the latest VIIRS date,
    compute baseline using the latest VIIRS data. Also checks if the days have available VIIRS data.
    Otherwise, use 30-days-before-cyclone logic.

    Future dates beyond 3 weeks are not supported.
    """
    # Get latest VIIRS date available online
    latest_viirs_date = get_latest_viirs_date(viirs_base_url)

    # Step 2: Get all dates available on VIIRS server
    available_viirs_dates = get_available_viirs_dates(viirs_base_url, country)

    result = {}

    for name, group in filtered_gdf_1.groupby("NAME"):
        start_dt = group["datetime"].min().date()

        if start_dt > latest_viirs_date.date():
            delta_days = (start_dt - latest_viirs_date.date()).days
            if delta_days > 21:
                print(
                    f"⏭️ Cyclone {name} is {delta_days} days after latest VIIRS date ({latest_viirs_date.date()}). Skipping."
                )
                continue
            print(
                f"📅 Cyclone {name} is in the future (within {delta_days} days). Using VIIRS date {latest_viirs_date.date()} as reference."
            )

            reference_date = latest_viirs_date.date()
        else:
            print(
                f"📅 Cyclone {name} is in the past. Using cyclone start date {start_dt} as reference."
            )
            reference_date = start_dt - timedelta(days=1)

        # Cyclone dates to exclude
        cyclone_date_set = set(filtered_gdf_1["datetime"].dt.date)

        # Collect clean dates before reference
        clean_days = []
        cursor = reference_date
        while len(clean_days) < days_needed:
            # if cursor not in cyclone_date_set:
            # checks if the available viirs date set are cyclone free as well
            if (cursor not in cyclone_date_set) and (cursor in available_viirs_dates):
                clean_days.append(cursor)
            cursor -= timedelta(days=1)
            if cursor < date(2012, 1, 1):
                print(f"⚠️ Reached IBTrACS historical limit for {name}")
                break

        if len(clean_days) < days_needed:
            print(f"⚠️ Only found {len(clean_days)} VIIRS-valid clean days for {name}")
        else:
            print(
                f"✅ {name}: {len(clean_days)} clean days from {clean_days[-1]} to {clean_days[0]}"
            )

        result[name] = sorted(clean_days)
        print(
            f"✅ {name}: {len(clean_days)} clean days from {clean_days[-1]} to {clean_days[0]}"
        )

    return result


def download_viirs_for_dates(
    viirs_base_url,
    clean_dates: List[date],
    country: str,
    viirs_path: str,
    overwrite: bool = False,
):
    """
    Downloads VIIRS daily CSV files for a given list of clean dates (cyclone-free),
    from the Mines.edu VIIRS VBD data archive.

    Parameters:
    - clean_dates (List[date]): List of date objects representing cyclone-free days.
    - country (str): ISO3 country code for which data is being downloaded.
    - viirs_path (str): Directory path to store downloaded CSV files.
    - overwrite (bool): If True, overwrite existing files.
    """
    token = get_access_token()
    headers = {"Authorization": f"Bearer {token}"}

    for date in clean_dates:
        yyyymmdd = date.strftime("%Y%m%d")
        # Try .csv.gz first
        file_name_gz = f"VBD_npp_d{yyyymmdd}_{country}_noaa_ops_v23.csv.gz"
        file_path_gz = os.path.join(viirs_path, file_name_gz)
        file_url_gz = viirs_base_url + file_name_gz

        # Use .csv version
        file_name_csv = f"VBD_npp_d{yyyymmdd}_{country}_noaa_ops_v23.csv"
        file_path_csv = os.path.join(viirs_path, file_name_csv)
        file_url_csv = viirs_base_url + file_name_csv

        if not overwrite and (
            os.path.exists(file_path_gz) or os.path.exists(file_path_csv)
        ):
            print(f"✔️ File already exists, skipping: {yyyymmdd}")
            continue

        response = requests.get(file_url_gz, headers=headers, verify=False)

        if response.status_code == 200:
            os.makedirs(viirs_path, exist_ok=True)
            with open(file_path_gz, "wb") as f:
                f.write(response.content)
            print(f"✅ Downloaded: {file_name_gz}")
        else:
            response = requests.get(file_url_csv, headers=headers, verify=False)
            if response.status_code == 200:
                os.makedirs(viirs_path, exist_ok=True)
                with open(file_path_csv, "wb") as f:
                    f.write(response.content)
                print(f"✅ Downloaded: {file_name_csv}")
            else:
                print(f"❌ File not found: {yyyymmdd} (Tried .csv.gz and .csv)")


def merge_and_process_viirs_data(
    viirs_path, read_eez, fg_df_latest, output_path, valid_dates
):
    """Load all VIIRS files from the corresponding cyclone directory. It also includes
    conversion into GeoDataFrame, clipping using the country's EEZ, and application of filter detections.
    Lastly, it provides a summary indicating the count of boats per fishing ground (contour_id) and the total count across all grounds.
    """
    all_dfs = []
    for root, _, files in os.walk(viirs_path):
        cyclone_name = os.path.basename(root)  # Get the folder name (e.g., 'EY')
        for file in files:
            if file.endswith(".csv") or file.endswith(".csv.gz"):
                df = pd.read_csv(os.path.join(root, file))
                df["NAME"] = cyclone_name  # Tag the dataframe with the cyclone name
                all_dfs.append(df)

    if not all_dfs:
        raise ValueError(f"No VIIRS CSV files found in: {viirs_path}")

    raw_df_merged = pd.concat(all_dfs, ignore_index=True)
    raw_df_merged = gpd.GeoDataFrame(
        raw_df_merged,
        geometry=gpd.points_from_xy(raw_df_merged["Lon_DNB"], raw_df_merged["Lat_DNB"]),
        crs="EPSG:4326",
    )

    df_merged = gpd.clip(raw_df_merged, read_eez)
    df_merged = df_merged.dropna(subset=["Date_Mscan"])
    df_merged = df_merged[df_merged["QF_Detect"].isin([1, 2, 3, 8, 10])]

    df_merged["Date_Mscan"] = pd.to_datetime(df_merged["Date_Mscan"])
    df_merged = df_merged[df_merged["Date_Mscan"].dt.date.isin(valid_dates)]

    df_merged = df_merged.drop_duplicates()
    df_merged["geometry"] = [
        Point(xy) for xy in zip(df_merged["Lon_DNB"], df_merged["Lat_DNB"])
    ]

    gdf_viirs = gpd.GeoDataFrame(df_merged, geometry="geometry", crs="EPSG:4326")
    gdf_viirs.rename(columns={"Date_Mscan": "ISO_TIME"}, inplace=True)
    gdf_viirs["ISO_TIME"] = pd.to_datetime(gdf_viirs["ISO_TIME"])
    gdf_viirs["date_only"] = pd.to_datetime(gdf_viirs["ISO_TIME"].dt.date)

    joined = gpd.sjoin(gdf_viirs, fg_df_latest, how="left", predicate="within")

    # Group by cyclone NAME, date, and contour_id
    summary = (
        joined.groupby(["NAME", "date_only", "contour_id"]).size().unstack(fill_value=0)
    )
    summary["boats_fishing"] = summary.sum(axis=1)
    summary.reset_index(inplace=True)

    summary.to_csv(os.path.join(output_path, "nowcast_ave_summary2.csv"), index=False)

    return summary


def process_per_cyclone(
    filtered_gdf_1,
    country,
    viirs_base_url,
    viirs_path,
    eez_gdf,
    fg_df_latest,
    output_path,
    days_needed=30,
    overwrite=False,
):
    """
    Process VIIRS data for each cyclone name individually, including downloading and summarizing per event.

    Parameters:
    - filtered_gdf_1: GeoDataFrame with 'NAME' and 'datetime' columns.
    - country: ISO3 country code (e.g., 'phl').
    - viirs_base_url: Base URL of VIIRS data source.
    - viirs_path: Local folder to save VIIRS data.
    - eez_gdf: GeoDataFrame of EEZ boundary.
    - fg_df_latest: GeoDataFrame of fishing ground contours.
    - output_path: Directory for final CSV summary.
    - days_needed: Number of clean days before each cyclone.
    - overwrite: Whether to re-download if file exists.
    """
    # clean_dates_dict = get_cyclone_free_dates_from_gdf(filtered_gdf_1, days_needed)
    summary = None
    clean_dates_dict = get_baseline_dates_from_viirs_latest(
        filtered_gdf_1, days_needed=30, viirs_base_url=viirs_base_url, country=country
    )

    if not clean_dates_dict:
        print("⚠️ All cyclones are too far in the future. No processing done.")
        return None  # Or return pd.DataFrame()

    for cyclone_name, clean_dates in clean_dates_dict.items():
        print(
            f"\n📥 Downloading VIIRS data for {cyclone_name} ({len(clean_dates)} dates)"
        )

        # if cyclone_name not in clean_dates_dict:
        #     print(f"⏭️ Skipping processing for {cyclone_name} — not enough VIIRS data.")
        #     return None

        # Convert to datetime.date if not already
        clean_dates = [pd.to_datetime(d).date() for d in clean_dates]

        # Create cyclone-specific subfolder
        cyclone_folder = os.path.join(viirs_path, cyclone_name)
        os.makedirs(cyclone_folder, exist_ok=True)

        download_viirs_for_dates(
            viirs_base_url=viirs_base_url,
            clean_dates=clean_dates,
            country=country,
            viirs_path=cyclone_folder,
            overwrite=overwrite,
        )

        cyclone_output_dir = os.path.join(output_path, cyclone_name)
        os.makedirs(cyclone_output_dir, exist_ok=True)

        summary = merge_and_process_viirs_data(
            viirs_path=cyclone_folder,
            read_eez=eez_gdf,
            fg_df_latest=fg_df_latest,
            output_path=os.path.join(output_path, cyclone_name),
            valid_dates=clean_dates,
        )

    return summary


def merge_all_summaries_and_save_averages(output_path):
    """Concatenate all summaries  of baseline averages
    per cyclone into one dataframe for ease of compilation.
    """
    all_summaries = []
    for folder in os.listdir(output_path):
        folder_path = os.path.join(output_path, folder)
        if os.path.isdir(folder_path):
            summary_file = os.path.join(folder_path, "nowcast_ave_summary2.csv")
            if os.path.exists(summary_file):
                df = pd.read_csv(summary_file)
                df["NAME"] = folder  # Cyclone name from folder
                all_summaries.append(df)

    merged = pd.concat(all_summaries, ignore_index=True)

    # Identify contour_id columns by excluding known metadata
    id_cols = ["NAME", "date_only", "boats_fishing"]
    fishing_cols = [col for col in merged.columns if col not in id_cols]

    # Group by NAME, then average per contour column
    base_averages = (
        merged.groupby("NAME")[fishing_cols + ["boats_fishing"]].mean().reset_index()
    )

    base_averages.columns = (
        ["NAME"] + [f"base_{col}" for col in fishing_cols] + ["base_boats_fishing"]
    )

    base_averages_path = os.path.join(output_path, "merged_summary_averages.csv")
    base_averages.to_csv(base_averages_path, index=False)

    return base_averages


def calculate_min_distance(
    daily_stats, gdf, centers_df_latest, year_selected, current_year
):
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
    daily_stats["date_only"] = pd.to_datetime(daily_stats["date_only"])
    gdf["date_only"] = pd.to_datetime(gdf["date_only"])

    # Determine the DataFrame to use based on the year
    fishing_centroids = (
        centers_df_latest if year_selected == current_year else centers_df_latest
    )

    # Define a helper function to process a single storm speed DataFrame
    def process_storm_speed(storm_spd_mean_df, fishing_centroids_copy):
        if not storm_spd_mean_df.empty:
            # Merge storm speed data with cyclone data
            typhoon_criteria = pd.merge(
                storm_spd_mean_df, gdf, on=["date_only", "NAME"]
            )
            print("this is typhoon criteria")
            print(typhoon_criteria)

            if not typhoon_criteria.empty and not fishing_centroids_copy.empty:
                # Perform one-to-many merge between centroids and cyclones
                daily_boats_typhoons2 = pd.merge(
                    fishing_centroids_copy.assign(key=1),
                    typhoon_criteria.assign(key=1),
                    on="key",
                    how="outer",
                ).drop(columns="key")

                # Calculate the minimum distance using the Haversine formula
                def haversine_distance(lat, lon, LAT, LON):
                    start_coords = (lat, lon)
                    end_coords = (LAT, LON)
                    return geodesic(start_coords, end_coords).kilometers

                # Add the "distance" column
                daily_boats_typhoons2["distance"] = daily_boats_typhoons2.apply(
                    lambda row: haversine_distance(
                        row["lat"], row["lon"], row["LAT"], row["LON"]
                    ),
                    axis=1,
                ).round(1)

                # Group by date and name, find the minimum distance
                grouped = daily_boats_typhoons2.groupby(
                    ["date_only", "contour_id", "NAME"]
                )
                result = grouped["distance"].min()

                # Create a pivot table
                pivot_table2 = result.reset_index().pivot(
                    index=["date_only", "NAME"], columns="contour_id", values="distance"
                )
                pivot_table2 = pivot_table2.reset_index()
                return pivot_table2

        # Return an empty DataFrame if the input DataFrame or merge conditions are empty
        return pd.DataFrame(columns=["date_only", "NAME"])

    # Process both DataFrames with independent copies
    fishing_centroids_copy = fishing_centroids.copy()
    pivot_table3 = process_storm_speed(daily_stats, fishing_centroids_copy)

    # Save the results
    pivot_table3.to_csv("pivot_table_test.csv", index=False)
    return pivot_table3


def merge_dfs(daily_stats, pivot_table3):

    daily_stats["date_only"] = pd.to_datetime(daily_stats["date_only"])
    pivot_table3["date_only"] = pd.to_datetime(pivot_table3["date_only"])

    merged_df = daily_stats.merge(pivot_table3, on=["NAME", "date_only"], how="left")
    print("🧪 Columns after merge:", merged_df.columns.tolist())

    columns_to_rename = merged_df.columns[5:]

    # Create a mapping for the last 5 columns
    column_mapping = {col: "distance_" + str(col) for col in columns_to_rename}

    # Rename the columns
    merged_df.rename(columns=column_mapping, inplace=True)

    return merged_df


def calculate_boat_count(row, coefficients):
    boat_counts = {}
    wind = row.get("USA_WIND", 0)
    stm_spd = row.get("stm_spd_mean", 0)

    for g in range(6):
        if f"g{g}" not in coefficients.columns or pd.isnull(coefficients[f"g{g}"][0]):
            continue

        intercept = coefficients.loc[
            coefficients["model"] == "intercept", f"g{g}"
        ].values[0]
        distance_coeff = coefficients.loc[
            coefficients["model"] == "distance", f"g{g}"
        ].values[0]
        stm_spd_coeff = coefficients.loc[
            coefficients["model"] == "stm_spd_mean", f"g{g}"
        ].values[0]
        wind_coeff = coefficients.loc[
            coefficients["model"] == "USA_WIND", f"g{g}"
        ].values[0]
        wind2 = coefficients.loc[coefficients["model"] == "wind2", f"g{g}"].values[0]
        wind3 = coefficients.loc[coefficients["model"] == "wind3", f"g{g}"].values[0]

        try:
            distance = row[f"distance_{g}"]
        except KeyError:
            distance = 0

        log_boats = (
            intercept
            + (distance_coeff or 0) * distance
            + (stm_spd_coeff or 0) * stm_spd
            + (wind_coeff or 0) * wind
            + (wind2 or 0) * (wind**2)
            + (wind3 or 0) * (wind**3)
        )
        boat_counts[f"predict_g{g}"] = round(math.exp(log_boats))

    return pd.Series(boat_counts)


def nowcast_table(
    merged_df, base_averages, output_path, country, current_year, coefficients
):
    """
    Compares actual boat counts during cyclones with average baseline from clean dates.

    Parameters:
    - merged_df: DataFrame with boat counts during cyclone days.
    - base_averages: Clean period summary with base averages (per cyclone).
    - output_path: Directory where final CSV will be saved.
    - country: ISO3 code (e.g., "phl").
    - current_year: Integer year (e.g., 2025).
    - coefficients: Dictionary of regression coefficients used in modeled count.

    Returns:
    - final_result: DataFrame with base_ prefixed columns and nowcast values.
    """
    print(merged_df)
    print(base_averages)

    print(base_averages.columns.tolist())
    for col in base_averages.columns:
        if col.startswith("base_") and col != "base_boats_fishing":
            base_averages[col] = base_averages[col].round().astype(int)

    pre_final_result = pd.merge(merged_df, base_averages, on="NAME", how="left")
    print(pre_final_result)

    result = merged_df.apply(calculate_boat_count, axis=1, coefficients=coefficients)

    final_result = pd.concat([pre_final_result, result], axis=1)

    final_result_path = os.path.join(
        output_path, f"{country}_logdatadf_py_new_{current_year}_all_prefiltered1.csv"
    )
    final_result.to_csv(final_result_path, index=False)

    return final_result


def filter_geojson(fg_df_latest):
    # Filter out features where contour_id == 2 and 5
    filtered_gdf_2 = fg_df_latest[~fg_df_latest["contour_id"].isin([2, 5])]

    unique_ids = sorted(
        filtered_gdf_2["contour_id"].unique()
    )  # Get sorted unique values
    id_mapping = {
        old_id: new_id for new_id, old_id in enumerate(unique_ids)
    }  # Create mapping
    filtered_gdf_2["contour_id"] = filtered_gdf_2["contour_id"].map(id_mapping)

    return filtered_gdf_2


def relabel_dataframe(final_result, country, current_year, output_path):
    # Extract predict indices (e.g., g0, g1, g3, etc.)
    predict_cols = [col for col in final_result.columns if col.startswith("predict_g")]
    predict_indices = [
        int(re.search(r"predict_g(\d+)", col).group(1)) for col in predict_cols
    ]

    # Build list of matching distance_ and base_ column names
    distance_cols = [f"distance_{i}" for i in predict_indices]
    base_cols = [f"base_{i}.0" for i in predict_indices]  # base has float-style suffix
    meta_cols = ["date_only", "NAME", "stm_spd_mean", "stm_spd_max", "USA_WIND"]

    columns_to_keep = meta_cols + distance_cols + base_cols + predict_cols
    columns_to_keep = [col for col in columns_to_keep if col in final_result.columns]
    df_filtered = final_result[columns_to_keep].copy()

    # Normalize and relabel distance_, base_, and predict_ columns to use g0 etc
    relabeled = {}
    for new_idx, i in enumerate(sorted(predict_indices)):
        # Rename matching columns to new sequential index
        if f"predict_g{i}" in df_filtered.columns:
            relabeled[f"predict_g{i}"] = f"predict_g{new_idx}"
        if f"distance_{i}" in df_filtered.columns:
            relabeled[f"distance_{i}"] = f"distance_{new_idx}"
        if f"base_{i}.0" in df_filtered.columns:
            relabeled[f"base_{i}.0"] = f"base_{new_idx}"

    df_renamed = df_filtered.rename(columns=relabeled)

    # Save and return
    df_renamed_result_path = os.path.join(
        output_path, f"{country}_logdatadf_py_new_{current_year}_test.csv"
    )
    df_renamed.to_csv(df_renamed_result_path, index=False)

    return df_renamed


def generate_map(read_eez, year_selected, country, filtered_gdf_1, fg_df_latest):
    # Plot the data
    fig, ax = plt.subplots(figsize=(10, 10))

    fg_df_latest.plot(ax=ax, edgecolor="black", facecolor="none")
    filtered_gdf_1.plot(ax=ax, markersize=5, color="red", alpha=0.5, label="Typhoons")

    minx, miny, maxx, maxy = read_eez.total_bounds
    ax.set_xlim(minx, maxx)
    ax.set_ylim(miny, maxy)

    # Add labels with halo effect for each fishing ground
    for idx, row in fg_df_latest.iterrows():
        x, y = (
            row.geometry.centroid.x,
            row.geometry.centroid.y,
        )  # Use centroid of each feature for label placement
        contour_id = row["contour_id"]  # Access contour_id for labeling

        # Add label with halo effect
        ax.annotate(
            text=contour_id,
            xy=(x, y),
            ha="center",
            color="white",  # Text color
            fontsize=8,
            path_effects=[
                patheffects.withStroke(linewidth=2, foreground="black")  # Halo effect
            ],
        )

    # Try to add OpenStreetMap basemap, with a fallback mechanism
    basemap_added = False
    try:
        ctx.add_basemap(
            ax,
            crs=filtered_gdf_1.crs.to_string(),
            attribution="Map data © OpenStreetMap contributors",
        )
        basemap_added = True
    except Exception as e:
        print(f"Failed to load OpenStreetMap basemap: {e}")
        print("Switching to CartoDB Positron basemap...")
        try:
            ctx.add_basemap(
                ax,
                crs=filtered_gdf_1.crs.to_string(),
                source=ctx.providers.CartoDB.Positron,
            )
        except Exception as e2:
            print(f"Failed to load Stamen Terrain basemap: {e2}")
            print("No basemap will be added.")
    # Custom legend entry for the dashed fishing grounds
    fishing_grounds_legend = mpatches.Patch(
        edgecolor="black", facecolor="none", label="Fishing Grounds"
    )

    # Add legend with custom entry for fishing grounds
    handles, labels = ax.get_legend_handles_labels()
    handles.append(fishing_grounds_legend)
    labels.append("Fishing Grounds (Dashed Outline)")
    ax.legend(
        handles=handles,
        loc="upper left",  # Position the legend in the upper right corner of the map
        borderaxespad=0.5,  # Space between legend and map edge
        frameon=True,  # Add a frame to make it more visible
        fontsize=10,
    )
    # plt.legend()
    plt.xlabel("Longitude")
    plt.ylabel("Latitude")
    plt.title(f"Fishing Grounds in {year_selected}")
    map_path = f"{country}_{year_selected}_nowcast_map.png"
    plt.savefig(map_path)
    plt.close()
    print(f"Map saved to {map_path}")

    # Return the results
    return map_path


@dataclass
class NowcastConfig:
    country: str
    year_selected: int
    viirs_path: str
    cyclone_seasons: Dict[str, Dict[str, int]]
    gis_path: str
    output_path: str
    graphs_path: str
    file_upload_path: str | None = None


def main(
    config: NowcastConfig,
    overwrite: bool,
    debug: bool = False,
    read_from_file=False,
    file_upload_path=None,
):
    """
    Main function for nowcast processing, similar to processor.py main function.

    Parameters:
    - config: NowcastConfig object containing all necessary parameters
    - overwrite: Whether to overwrite existing files
    - debug: Whether to run in debug mode
    - read_from_file: Whether to read from existing files

    Returns:
    - str: Path to the generated map image
    """
    try:
        country = config.country
        year_selected = config.year_selected
        current_year = pd.Timestamp.now().year

        # Set environment variables for config.py to read
        os.environ["year_selected"] = str(year_selected)
        os.environ["country"] = country

        viirs_base_url = (
            # "https://eogdata.mines.edu/wwwdata/viirs_products/vbd/v23/phl/final/daily/"
            "https://eogdata.mines.edu/wwwdata/viirs_products/vbd/v23/phl/complete/"
        )

        # Use the viirs_path from config instead of constructing it here
        viirs_path = config.viirs_path

        # Use file_upload_path from config or parameter
        local_zip_path = file_upload_path or config.file_upload_path

        if local_zip_path:
            print(f"Using uploaded shapefile: {local_zip_path}")
        else:
            print("No shapefile uploaded, will use IBTrACS data")
        latest_viirs_date = get_latest_viirs_date(viirs_base_url)
        start_date = latest_viirs_date + timedelta(days=1)

        # cubic model
        data_coefficients = {
            "model": [
                "intercept",
                "distance",
                "stm_spd_mean",
                "USA_WIND",
                "wind2",
                "wind3",
            ],
            "g0": [3.862524, -0.000233, -0.006981, -0.000301, 0.000157, -0.000001],
            "g1": [2.824298, 0.000638, 0.001755, -0.014819, 0.000173, -0.000001],
            "g2": [None, None, None, None, None, None],
            "g3": [4.140008, 0.001268, -0.020501, -0.014269, 0.000184, -0.000001],
            "g4": [4.216685, 0.000409, -0.002017, -0.010676, 0.000148, -0.000001],
            "g5": [None, None, None, None, None, None],
        }
        coefficients = pd.DataFrame(data_coefficients)

        (
            read_eez,
            _,
            _,
            centers_df_latest,
            _,
            no_ty_file_pivoted_avg_per_contour,
            fg_df_latest,
        ) = get_shapefiles_from_gis(gis_path, country)

        gdf, daily_stats, filtered_gdf_1 = process_cyclone_data(
            country, read_eez, output_path, local_zip_path
        )

        summary_df = process_per_cyclone(
            filtered_gdf_1=filtered_gdf_1,
            country=country,
            viirs_base_url=viirs_base_url,
            viirs_path=viirs_path,
            eez_gdf=read_eez,
            fg_df_latest=fg_df_latest,
            output_path=output_path,
            days_needed=30,
            overwrite=overwrite,
        )

        if summary_df is None:
            print("⏹️ No summary data generated. Exiting script.")
            return None

        base_averages = merge_all_summaries_and_save_averages(output_path)

        pivot_table3 = calculate_min_distance(
            daily_stats, gdf, centers_df_latest, year_selected, current_year
        )

        merged_df = merge_dfs(daily_stats, pivot_table3)

        # final_result = nowcast_table(merged_df, summary_df)
        final_result = nowcast_table(
            merged_df, base_averages, output_path, country, current_year, coefficients
        )

        df_final = relabel_dataframe(final_result, country, current_year, output_path)

        filtered_gdf_2 = filter_geojson(fg_df_latest)

        map_path = generate_map(
            read_eez, year_selected, country, filtered_gdf_1, filtered_gdf_2
        )

        return map_path

    except Exception as e:
        import traceback

        error_traceback = traceback.format_exc()
        print(f"Error in nowcast main function: {e}")
        print(f"Full traceback:\n{error_traceback}")
        raise


if __name__ == "__main__":
    # if len(sys.argv) != 3:
    #     print("Usage: python3 script.py <country> <year>")
    #     sys.exit(1)

    country = "phl"
    year_selected = 2025
    current_year = pd.Timestamp.now().year

    # Define paths
    root_path = os.path.dirname(os.path.abspath("__file__"))
    gis_path = os.path.join(root_path, "gis")
    output_path = os.path.join(root_path, "output")
    viirs_path = os.path.join(root_path, "viirs", f"{country}", f"{year_selected}")

    viirs_base_url = (
        # "https://eogdata.mines.edu/wwwdata/viirs_products/vbd/v23/phl/final/daily/"
        "https://eogdata.mines.edu/wwwdata/viirs_products/vbd/v23/phl/complete/"
    )
    local_zip_path = os.path.join(gis_path, "typhoon_track_points.shp")
    latest_viirs_date = get_latest_viirs_date(viirs_base_url)
    start_date = latest_viirs_date + timedelta(days=1)

    # cubic model
    data_coefficients = {
        "model": [
            "intercept",
            "distance",
            "stm_spd_mean",
            "USA_WIND",
            "wind2",
            "wind3",
        ],
        "g0": [3.862524, -0.000233, -0.006981, -0.000301, 0.000157, -0.000001],
        "g1": [2.824298, 0.000638, 0.001755, -0.014819, 0.000173, -0.000001],
        "g2": [None, None, None, None, None, None],
        "g3": [4.140008, 0.001268, -0.020501, -0.014269, 0.000184, -0.000001],
        "g4": [4.216685, 0.000409, -0.002017, -0.010676, 0.000148, -0.000001],
        "g5": [None, None, None, None, None, None],
    }
    coefficients = pd.DataFrame(data_coefficients)

    (
        read_eez,
        _,
        _,
        centers_df_latest,
        _,
        no_ty_file_pivoted_avg_per_contour,
        fg_df_latest,
    ) = get_shapefiles_from_gis(gis_path, country)

    gdf, daily_stats, filtered_gdf_1 = process_cyclone_data(
        country, read_eez, output_path, local_zip_path
    )

    summary_df = process_per_cyclone(
        filtered_gdf_1=filtered_gdf_1,
        country=country,
        viirs_base_url=viirs_base_url,
        viirs_path=viirs_path,
        eez_gdf=read_eez,
        fg_df_latest=fg_df_latest,
        output_path=output_path,
        days_needed=30,
        overwrite=False,
    )

    if summary_df is None:
        print("⏹️ No summary data generated. Exiting script.")
        sys.exit(0)

    base_averages = merge_all_summaries_and_save_averages(output_path)

    pivot_table3 = calculate_min_distance(
        daily_stats, gdf, centers_df_latest, year_selected, current_year
    )

    merged_df = merge_dfs(daily_stats, pivot_table3)

    # final_result = nowcast_table(merged_df, summary_df)
    final_result = nowcast_table(
        merged_df, base_averages, output_path, country, current_year, coefficients
    )

    df_final = relabel_dataframe(final_result, country, current_year, output_path)

    filtered_gdf_2 = filter_geojson(fg_df_latest)

    map_path = generate_map(
        read_eez, year_selected, country, filtered_gdf_1, filtered_gdf_2
    )
