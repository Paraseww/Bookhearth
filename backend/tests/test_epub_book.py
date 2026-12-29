import zipfile

import pytest

from app.services import epub_book
from app.services.epub_book import EpubError, read_epub
from tests.epub_samples import make_epub

NOT_READABLE = "This file is not a readable EPUB."
DRM = "This EPUB is copy-protected (DRM), so Bookhearth can't read it."
PAGE = "<html><body><p>Hello there.</p></body></html>"


def build(tmp_path, **kwargs):
    kwargs.setdefault("files", {"a.xhtml": PAGE})
    kwargs.setdefault("spine", list(kwargs["files"]))
    return make_epub(tmp_path / "b.epub", **kwargs)


def test_reads_title_and_author(tmp_path):
    book = read_epub(build(tmp_path, title="Pride and Prejudice", creators=("Jane Austen",)))
    assert book.title == "Pride and Prejudice"
    assert book.author == "Jane Austen"
    assert book.language == "en"
    assert [s.markdown for s in book.sections] == ["Hello there."]


def test_two_creators_joined(tmp_path):
    assert read_epub(build(tmp_path, creators=("A", "B"))).author == "A, B"


def test_no_creator_gives_empty_author(tmp_path):
    assert read_epub(build(tmp_path, creators=())).author == ""


def test_not_a_zip_is_not_readable(tmp_path):
    path = tmp_path / "x.epub"
    path.write_bytes(b"this is not a zip")
    with pytest.raises(EpubError) as err:
        read_epub(str(path))
    assert err.value.message == NOT_READABLE


def test_zip_without_container_or_opf_is_not_readable(tmp_path):
    path = tmp_path / "x.epub"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("hello.txt", "hi")
    with pytest.raises(EpubError) as err:
        read_epub(str(path))
    assert err.value.message == NOT_READABLE
    # container exists but the OPF it names does not
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="missing.opf"/></rootfiles></container>')
    with pytest.raises(EpubError) as err:
        read_epub(str(path))
    assert err.value.message == NOT_READABLE


def test_missing_mimetype_ok_when_container_exists(tmp_path):
    assert read_epub(build(tmp_path, mimetype=False)).title == "Sample"


ENC_TEMPLATE = (
    '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
    'xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
    '<enc:EncryptedData><enc:EncryptionMethod Algorithm="{alg}"/>'
    '<enc:CipherData><enc:CipherReference URI="{uri}"/></enc:CipherData></enc:EncryptedData></encryption>'
)


def test_drm_encryption_refused(tmp_path):
    enc = ENC_TEMPLATE.format(alg="http://www.w3.org/2001/04/xmlenc#aes128-cbc", uri="OEBPS/a.xhtml")
    with pytest.raises(EpubError) as err:
        read_epub(build(tmp_path, extra={"META-INF/encryption.xml": enc.encode()}))
    assert err.value.message == DRM


def test_font_with_unknown_algorithm_is_drm(tmp_path):
    enc = ENC_TEMPLATE.format(alg="http://www.w3.org/2001/04/xmlenc#aes128-cbc", uri="OEBPS/f.otf")
    with pytest.raises(EpubError) as err:
        read_epub(build(tmp_path, extra={"META-INF/encryption.xml": enc.encode()}))
    assert err.value.message == DRM


def test_adobe_rights_refused(tmp_path):
    with pytest.raises(EpubError) as err:
        read_epub(build(tmp_path, extra={"META-INF/rights.xml": b"<rights/>"}))
    assert err.value.message == DRM


@pytest.mark.parametrize("alg", ["http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"])
def test_font_obfuscation_allowed(tmp_path, alg):
    enc = ENC_TEMPLATE.format(alg=alg, uri="OEBPS/fonts/f.ttf")
    assert read_epub(build(tmp_path, extra={"META-INF/encryption.xml": enc.encode()})).title == "Sample"


@pytest.mark.parametrize("name", ["../evil.xhtml", "/abs.xhtml"])
def test_unsafe_names_refused(tmp_path, name):
    with pytest.raises(EpubError) as err:
        read_epub(build(tmp_path, extra={name: b"x"}))
    assert err.value.message == NOT_READABLE


def test_too_many_entries_refused(tmp_path):
    extra = {f"e/{i}.txt": b"" for i in range(5001)}
    with pytest.raises(EpubError) as err:
        read_epub(build(tmp_path, extra=extra))
    assert err.value.message == NOT_READABLE


def test_too_big_unpacked_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(epub_book, "MAX_UNPACKED", 100)
    with pytest.raises(EpubError) as err:
        read_epub(build(tmp_path, files={"a.xhtml": PAGE + "x" * 500}))
    assert err.value.message == NOT_READABLE


def test_hrefs_with_spaces_and_folders_resolve(tmp_path):
    path = build(tmp_path, files={"Text/Chapter 1.xhtml": PAGE, "Text/b.xhtml": PAGE})
    package = epub_book.open_epub(path)
    assert package.opf_dir == "OEBPS/"
    assert package.spine == ["OEBPS/Text/Chapter 1.xhtml", "OEBPS/Text/b.xhtml"]
    assert package.manifest["item0"].href == "OEBPS/Text/Chapter 1.xhtml"
    assert package.manifest["item0"].media_type == "application/xhtml+xml"
    assert b"Hello there" in package.read(package.spine[0])
    assert package.toc_id is None


def test_corrupt_deflate_stream_is_not_readable(tmp_path):
    path = build(tmp_path)
    data = bytearray(open(path, "rb").read())
    start = data.index(b"META-INF/container.xml") + len("META-INF/container.xml")
    for i in range(start + 4, start + 24):
        data[i] ^= 0xFF
    bad = tmp_path / "bad.epub"
    bad.write_bytes(bytes(data))
    with pytest.raises(EpubError) as err:
        read_epub(str(bad))
    assert err.value.message == NOT_READABLE


def test_stray_error_is_logged_and_shown_as_not_readable(tmp_path, monkeypatch, caplog):
    from app.services import epub_book

    path = make_epub(tmp_path / "s.epub", files={"c.xhtml": "<html><body><p>hi</p></body></html>"}, spine=["c.xhtml"])

    def boom(*a, **k):
        raise KeyError("bug")

    monkeypatch.setattr(epub_book, "_contents", boom)
    with caplog.at_level("ERROR", logger="echo.epub"), pytest.raises(epub_book.EpubError) as e:
        epub_book.read_epub(path)
    assert e.value.message == epub_book.NOT_READABLE
    assert "s.epub" in caplog.text and "KeyError" in caplog.text


def test_oversized_spine_file_is_skipped(tmp_path, monkeypatch):
    big = "<html><body><p>" + "word " * 200 + "</p></body></html>"
    monkeypatch.setattr(epub_book, "MAX_DOC_BYTES", 500)
    book = read_epub(build(tmp_path, files={"big.xhtml": big, "a.xhtml": PAGE}))
    assert [s.markdown for s in book.sections] == ["Hello there."]


def test_only_oversized_spine_file_has_no_text(tmp_path, monkeypatch):
    big = "<html><body><p>" + "word " * 200 + "</p></body></html>"
    monkeypatch.setattr(epub_book, "MAX_DOC_BYTES", 500)
    with pytest.raises(EpubError) as err:
        read_epub(build(tmp_path, files={"big.xhtml": big}))
    assert err.value.message == "This EPUB has no text Bookhearth can read."


def test_oversized_nav_falls_back_to_spine(tmp_path, monkeypatch):
    nav = '<html><body><nav epub:type="toc"><ol><li><a href="a.xhtml">T</a></li></ol></nav>' + "<!--" + "x" * 800 + "--></body></html>"
    monkeypatch.setattr(epub_book, "MAX_DOC_BYTES", 600)
    book = read_epub(build(tmp_path, nav=nav))
    assert len(book.sections) == 1
