import subprocess
import sys

# import config

if len(sys.argv) != 3:
    print("Usage: python3 run_r_model.py <country> <year_selected>")
    sys.exit(1)

country = sys.argv[1]
year_selected = sys.argv[2]

print(f"Processing data for country: {country} and year: {year_selected}")


def run_r_script(script_path, country, year):
    print(f"Running R script: {script_path} {country} {year}")
    try:
        # Run the R script with the country and year as arguments
        result = subprocess.run(
            ["Rscript", script_path, country, year], capture_output=True, text=True
        )
        if result.returncode == 0:
            print("R script output:\n", result.stdout)
        else:
            print(
                f"R script failed with error code {result.returncode}.\nError Output:\n{result.stderr}"  # noqa E501
            )
    except Exception as e:
        print(f"An exception occurred: {e}")


# Path to the R script
script_path = "R_model.R"
run_r_script(script_path, country, year_selected)
