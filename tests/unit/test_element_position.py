"""Module intended to store tests of element_position.py"""

import os


def test_element_position():
    """Check if locations for some elements are same

    Only the main-grid addWidget calls are compared: nested layouts
    (e.g. the schema group box, issue #141) have their own coordinate
    space and may legitimately repeat the main grid positions."""
    elements_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..",
        "..",
        "ui_elements",
        "elements_position.py",
    )
    with open(elements_path, "r", encoding="utf-8") as file:
        content = file.readlines()
        positions = {}
        errors = []
        for line in content:
            if "self.grid.addWidget" in line:
                pattern = line[line.index(",") + 2 :][:-2]
                if pattern not in positions:
                    positions.update({pattern: line})
                else:
                    errors.append(f"position duplicates in line: {line}\n")
    assert not errors, f'There is some errors {"".join(errors)}'
