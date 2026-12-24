"""Optional tagger adapter. Install the pinned tools separately from offline replay."""

from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import stat
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from .tulip import NOUNS, PLURALS, TulipRefusal


def verify_and_extract_nltk_archive(archive_path, expected_digest, dest_dir):
    if not isinstance(expected_digest, str) or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", expected_digest):
        raise TulipRefusal("drift", "missing or invalid archive SHA-256")
    try:
        raw = Path(archive_path).read_bytes()
    except (OSError, TypeError) as error:
        raise TulipRefusal("drift", "archive could not be read") from error
    if sha256(raw).hexdigest() != expected_digest.removeprefix("sha256:"):
        raise TulipRefusal("drift", "archive SHA-256 mismatch")
    dest = Path(dest_dir)
    try:
        with ZipFile(BytesIO(raw)) as archive:
            names = set()
            for member in archive.infolist():
                name = PurePosixPath(member.filename)
                target = dest.joinpath(*name.parts)
                if (not name.parts or name.is_absolute() or ".." in name.parts
                        or "\\" in member.filename or ":" in member.filename
                        or stat.S_ISLNK(member.external_attr >> 16) or name in names
                        or not target.resolve().is_relative_to(dest.resolve())):
                    raise TulipRefusal("drift", "invalid pinned archive member")
                names.add(name)
            archive.extractall(dest)
    except BadZipFile as error:
        raise TulipRefusal("drift", "invalid pinned NLTK zip") from error


def prepare(source, lexicon, n, tool_cfg, archives):
    """Return token rows and lexicon words suitable for the stdlib engine."""
    for package in ("nltk", "inflect"):
        try:
            installed = version(package)
        except PackageNotFoundError:
            installed = None
        if installed != tool_cfg[package]:
            raise TulipRefusal("drift", f"{package} does not match the tool pin")
    with TemporaryDirectory() as temp:
        for role in ("tokenizer", "tagger", "lemmatizer"):
            pin = tool_cfg[role]
            verify_and_extract_nltk_archive(archives.get(role), pin.get("digest"),
                                            Path(temp) / Path(pin["data"]).parent)
        return _prepare_verified(source, lexicon, n, temp)


def _prepare_verified(source, lexicon, n, data_dir):
    import inflect
    import nltk
    from nltk.corpus.reader import WordNetCorpusReader
    from nltk.stem import PorterStemmer
    from nltk.tokenize.destructive import NLTKWordTokenizer
    from nltk.tokenize.punkt import PunktSentenceTokenizer
    from nltk.tag.perceptron import PerceptronTagger

    # Bind every model to the verified extraction directory, never the host NLTK cache.
    from nltk.data import FileSystemPathPointer
    import pickle

    data = Path(data_dir)
    with (data / "tokenizers/punkt/english.pickle").open("rb") as stream:
        sentences = pickle.load(stream)
    if not isinstance(sentences, PunktSentenceTokenizer):
        raise TulipRefusal("drift", "unexpected Punkt model")
    tagger = PerceptronTagger(load=False)
    tagger.load(str(data / "taggers/averaged_perceptron_tagger/averaged_perceptron_tagger.pickle"))
    wordnet = WordNetCorpusReader(FileSystemPathPointer(str(data / "corpora/wordnet")), None)
    treebank = NLTKWordTokenizer()
    stem = PorterStemmer().stem
    pluralize = inflect.engine().plural
    lex_words = [word for sentence in sentences.tokenize(lexicon)
                 for word in nltk.word_tokenize(sentence, preserve_line=True)]
    lex = sorted(set(w for w, tag in tagger.tag(sorted(lex_words, key=str.lower)) if tag in NOUNS))
    spans = [(i + a, i + b) for i, j in sentences.span_tokenize(source)
             for a, b in treebank.span_tokenize(source[i:j])]
    tagged = iter(tagger.tag([source[a:b].lower() for a, b in spans if source[a:b].isalpha()]))
    if not 1 <= n < len(lex):
        raise TulipRefusal("bad_key", "offset outside the lexicon")
    entries = set(lex)
    tokens = []
    for a, b in spans:
        row = {"start": a, "end": b, "tag": None}
        if source[a:b].isalpha():
            word, tag = next(tagged)
            row["tag"] = tag
            if tag in PLURALS:
                lemmas = wordnet._morphy(word, "n")
                lemma = min(lemmas, key=len) if lemmas else word
                base = lemma if lemma.endswith("e") else stem(word)
                entries.add(base)
                ordered = sorted(entries)
                selected = ordered[min(ordered.index(base) + n, len(ordered) - 1)]
                row.update(lemma=base, plurals={selected: pluralize(selected)})
            elif tag in NOUNS:
                entries.add(word)
        tokens.append(row)
    return tokens, lex
