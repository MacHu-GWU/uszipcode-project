# -*- coding: utf-8 -*-

"""
How a finished file takes the place of the old one. The pipeline writes every file as
``<name>.part`` and renames it at the end, so a run that stops never leaves half a file.
"""

import os
import time

from .core import PipelineError

WAITS_S = (0.1, 0.2, 0.5, 1, 2, 4)  # before the second attempt, the third, ...

sleep = time.sleep


def replace(part: str, path: str) -> None:
    """
    Rename ``part`` to ``path``. Windows refuses this while another program has one of the two open. A virus
    scanner closes a new file again within a moment, so try for some seconds; a person has to close Excel.
    """
    for wait in (*WAITS_S, None):
        try:
            os.replace(part, path)
            return
        except PermissionError:
            if wait is None:
                raise PipelineError("cannot replace %s: close programs that have it open (Excel, DB Browser) and run again"
                                    % path) from None
            sleep(wait)
