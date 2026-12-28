"""Echo's own reader for spaCy's small English model: the same words and word types as spaCy, without spaCy's program
files (Windows blocks one of them on many PCs, and then Echo had no voice at all)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app import config
from app.services.kokoro.g2p import spacy_model_dir

MADE_BY_SPACY = json.loads((Path(__file__).parent / "data" / "word_types_from_spacy.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def model():
    folder = spacy_model_dir(config.KOKORO_DIR)
    if not folder:
        pytest.skip("voices not set up (run scripts/download_models.py)")
    return folder


@pytest.fixture(scope="module")
def tagger(model):
    from app.services.kokoro.word_types import WordTypes

    return WordTypes(model)


@pytest.mark.parametrize("case", MADE_BY_SPACY, ids=lambda c: c["text"][:30])
def test_same_words_and_types_as_spacy(tagger, case):
    assert [[w.text, w.whitespace_, w.tag_] for w in tagger(case["text"])] == case["words"]


def test_nothing_to_read(tagger):
    assert tagger("") == []


def test_voice_never_loads_spacys_program_files(model):
    code = ("import sys\n"
            "for n in ('spacy', 'thinc', 'blis', 'srsly', 'preshed', 'cymem', 'murmurhash'): sys.modules[n] = None\n"
            "from app.services.kokoro.g2p import Phonemizer\n"
            f"p = Phonemizer({model!r})\n"
            "past, future = (next(t.phonemes for t in p.tokens(s) if t.text == 'read')\n"
            "                for s in ('I have read it.', 'I will read it.'))\n"
            "assert past != future and past and future\n"
            "assert p.tokens('Say [this](+1) now.')\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=Path(__file__).parent.parent)
    assert done.returncode == 0, done.stderr[-800:]
