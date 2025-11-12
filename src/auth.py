import os
import sys

import requests
from dotenv import load_dotenv

from src.logger import get_logger

logger = get_logger(__name__)


def get_config_path():
    """
    Get the path to the .app_config file, handling both development
    and PyInstaller environments.
    """
    if getattr(sys, "frozen", False):
        # If the application is running as a bundle (PyInstaller)
        base_path = sys._MEIPASS
        return os.path.join(base_path, ".app_config")
    else:
        # Development environment
        return ".app_config"


# Load environment variables from config file
config_path = get_config_path()
load_dotenv(config_path)


def get_access_token():
    try:
        username = os.getenv("EOG_USERNAME")
        password = os.getenv("EOG_PASSWORD")
        if not username or not password:
            raise ValueError("Username or password environment variables not set")

        params = {
            "client_id": os.getenv("EOG_CLIENT_ID", "eogdata_oidc"),
            "client_secret": os.getenv("EOG_CLIENT_SECRET", ""),
            "username": username,
            "password": password,
            "grant_type": "password",
        }
        token_url = (
            "https://eogauth-new.mines.edu/realms/eog/protocol/openid-connect/token"
        )
        response = requests.post(token_url, data=params)
        response.raise_for_status()
        access_token_dict = response.json()
        return access_token_dict.get("access_token")
    except Exception as e:
        logger.exception(f"An unexpected error occurred: {e}")
    return None
