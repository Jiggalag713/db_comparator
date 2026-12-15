"""Module intended to work with system entities:
creating directories, logging, etc"""

import logging
import platform

from configuration.directories import Directories

LOGGING_LEVEL = logging.DEBUG


class SystemConfig:
    """Class intended to work with system tasks, like
    creating directories, logging, etc"""

    def __init__(self):
        self.operating_system: str = self.define_os()
        self.directories = Directories(self.operating_system)
        self.path_to_logs: str = self.directories.service_dir + "DbComparator.log"
        self.logging_level = LOGGING_LEVEL
        self.logger: logging.Logger = self.get_logger()

    @staticmethod
    def define_os() -> str:
        """Method returns name of operating system"""
        if "Win" in platform.system():
            return "Windows"
        return "Linux"

    def get_logger(self) -> logging.Logger:
        """Method returns logger. Handlers are added only once —
        repeated Variables() creation must not duplicate log lines"""
        logger = logging.getLogger("db_comparator")
        logger.setLevel(level=self.logging_level)
        if logger.handlers:
            return logger
        formatter = logging.Formatter("%(asctime)s [%(levelname)s] - %(message)s")
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)
        file_handler = logging.FileHandler(self.path_to_logs)
        file_handler.setLevel(self.logging_level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
        logger.debug("File handler added successfully")
        logger.info("Logger successfully initialized")
        return logger
