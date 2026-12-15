"""Keep an unconfigured checkout separate from any other workstation."""
import os
from pathlib import Path

from briefing.core import ROOT


def folders(root=ROOT):
    # Only an existing installation opts into the sibling workspace layout.
    legacy = (root / '.use-work-layout').is_file()
    private = root.parents[1] / 'work' / 'private' if legacy else root / '.local' / 'private'
    output = root.parent if legacy else root / '.local' / 'outputs'
    return (Path(os.environ.get('BRIEF_PRIVATE_HOME') or private).resolve(),
            Path(os.environ.get('BRIEF_OUTPUT_HOME') or output).resolve())
