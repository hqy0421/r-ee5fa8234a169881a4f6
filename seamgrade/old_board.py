"""Compatibility import for seamgrade.old_board."""
from .grade.old_board import *
from .grade.old_board import (
    BoardRecord,
    MergeOptions,
    MergeResult,
    RecheckItem,
    correspond,
    load_board,
    merge_old_board,
    merge_old_board_file,
    parse_board,
    parse_csv_text,
    render_report,
)
