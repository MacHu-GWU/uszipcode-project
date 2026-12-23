# -*- coding: utf-8 -*-

"""
The one place that joins the functionality (the modules of this folder) with the
Fields (``fields/``, ``fields/history/``), the crawlers (``crawlers/``) and the second
sources to verify them (``references/``).
"""

import sys

from . import crawlers, fields, references
from .cli import main
from .fields import history

sys.exit(main(sys.argv[1:], fields.FIELDS, crawlers.CRAWLERS, packages=(fields, history, crawlers, references),
              history_fields=history.HISTORY_FIELDS, references=references.REFERENCES))
