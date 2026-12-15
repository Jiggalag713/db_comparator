"""Module intended to store some common methods"""

import re


def write_to_file(result, table, result_dir, logger):
    """Method intended to write results of comparison to file in HTML format"""
    safe_table = re.sub(r"[^\w.\- ]", "_", table)
    result_file = f"{result_dir}{safe_table}.html"
    if not result.empty:
        with open(result_file, "w", encoding="utf-8") as file:
            file.write(result.to_html())
            logger.warning(f"Comparing of tables {table} finished, tables differ...")
            logger.debug(f"Results saved to file {result_file}")
        return True
    return False
