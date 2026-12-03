"""Every constant, in one place. Import from here; never repeat a value."""

G_TARGET = 24
MAX_SIDE = 2000
FONT_SIZE = 22
SLOT_W = 56
LINE_W = 2
MARGIN = 40
TEMPLATE_W, TEMPLATE_H = 20, 28
CONF_DROP = 0.30
CONF_FLAG = 0.60
AMBIG_MARGIN = 0.08
ON_LINE_TOL = 0.45 * G_TARGET
MERGE_GAP = 0.30 * G_TARGET
COL_TOL = 0.40 * G_TARGET
HOLD_RATIO = 1.5
MAX_FRET = 24

# Instruments by line count: open-string MIDI and names, string 1 (top line) first.
INSTRUMENTS = {
    6: {"name": "guitar", "label": "Guitar", "tuning": [64, 59, 55, 50, 45, 40],
        "string_names": ["high E", "B", "G", "D", "A", "low E"]},
    4: {"name": "bass", "label": "Bass", "tuning": [43, 38, 33, 28],
        "string_names": ["G", "D", "A", "E"]},
    5: {"name": "bass", "label": "5-string bass", "tuning": [43, 38, 33, 28, 23],
        "string_names": ["G", "D", "A", "E", "low B"]},
}

PITCH_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth"]
NUMBER_WORDS = {4: "four", 5: "five", 6: "six"}


def pitch_name(midi: int) -> str:
    return f"{PITCH_NAMES[midi % 12]}{midi // 12 - 1}"
