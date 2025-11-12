import subprocess

from src.logger import get_logger

logger = get_logger(__name__)


def run_r_model(r_exec_path, script_path, country, year, root_path=""):
    logger.info(f"Running R script: {script_path} {country} {year}.")
    logger.info(
        "Running this for the first time takes a while since it installs the required packages."  # noqa E501
    )
    try:
        command = [r_exec_path, script_path, country, year]
        if root_path:
            command.append(root_path)
        logger.info(f"Running command: {' '.join(command)}")
        with subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        ) as process:
            try:
                for line in process.stdout:
                    logger.info(line.strip())  # Print each line as it is produced

                for line in process.stderr:
                    logger.error(
                        line.strip()
                    )  # Print each error line as it is produced

                process.wait()  # Wait for the process to complete

                if process.returncode != 0:
                    raise subprocess.CalledProcessError(
                        process.returncode, process.args
                    )
            except KeyboardInterrupt:
                logger.info("Keyboard interrupt received, terminating the process...")
                process.terminate()
                process.wait()
                logger.info("Process terminated.")
    except Exception as e:
        logger.exception(f"An error occurred: {e}", stack_info=True)


if __name__ == "__main__":
    r_exec_path = "Rscript"
    script_path = "R_model.R"
    country = "fji"
    year = "2020"
    run_r_model(r_exec_path, script_path, country, year)
