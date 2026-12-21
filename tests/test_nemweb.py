import io
import os
import zipfile

from aemo_lakehouse import nemweb

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")

LISTING = """
<html><body><pre>
<a href="/Reports/CURRENT/DispatchIS_Reports/PUBLIC_DISPATCHIS_202612210855_0000000555205800.zip">PUBLIC_DISPATCHIS_202612210855_0000000555205800.zip</a>
<a href="/Reports/CURRENT/DispatchIS_Reports/PUBLIC_DISPATCHIS_202612210850_0000000555205190.zip">PUBLIC_DISPATCHIS_202612210850_0000000555205190.zip</a>
<a href="/Reports/CURRENT/DispatchIS_Reports/PUBLIC_DISPATCHIS_202612210850_0000000555205190.zip">duplicate link</a>
<a href="/Reports/CURRENT/">[To Parent Directory]</a>
</pre></body></html>
"""


def _sample_csv() -> bytes:
    with open(os.path.join(FIXTURES, "sample_dispatchis.CSV"), "rb") as fh:
        return fh.read()


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


class FakeResponse:
    def __init__(self, content: bytes):
        self.content = content
        self.text = content.decode("utf-8", errors="replace")

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, routes: dict[str, bytes]):
        self.routes = routes
        self.calls: list[str] = []

    def get(self, url, timeout=None):
        self.calls.append(url)
        return FakeResponse(self.routes[url])


def test_list_zip_files_dedupes_sorts_and_makes_absolute_urls():
    files = nemweb.list_zip_files(LISTING, nemweb.CURRENT_DISPATCHIS)
    assert [f.stamp for f in files] == ["202612210850", "202612210855"]
    assert files[0].url == (
        "https://nemweb.com.au/Reports/CURRENT/DispatchIS_Reports/"
        "PUBLIC_DISPATCHIS_202612210850_0000000555205190.zip"
    )


def test_nested_zip_is_unpacked():
    inner = _zip({"PUBLIC_DISPATCHIS_202612010005_0000000550000001.CSV": b"C,x\n"})
    outer = _zip({"PUBLIC_DISPATCHIS_202612010005_0000000550000001.zip": inner})
    members = list(nemweb.iter_csv_members(outer))
    assert members == [("PUBLIC_DISPATCHIS_202612010005_0000000550000001.CSV", b"C,x\n")]


def test_download_is_idempotent(tmp_path):
    files = nemweb.list_zip_files(LISTING, nemweb.CURRENT_DISPATCHIS)
    routes = {f.url: _zip({f.name[:-4] + ".CSV": _sample_csv()}) for f in files}
    session = FakeSession(routes)

    first = nemweb.download_new_files(session, files, str(tmp_path), pause_seconds=0)
    assert len(first) == 2
    assert first[0].endswith(os.path.join("20261221", files[0].name[:-4] + ".CSV"))

    second = nemweb.download_new_files(session, files, str(tmp_path), pause_seconds=0)
    assert second == []
    assert len(session.calls) == 2  # nothing fetched the second time


def test_max_files_limits_downloads(tmp_path):
    files = nemweb.list_zip_files(LISTING, nemweb.CURRENT_DISPATCHIS)
    routes = {f.url: _zip({f.name[:-4] + ".CSV": _sample_csv()}) for f in files}
    written = nemweb.download_new_files(
        FakeSession(routes), files, str(tmp_path), max_files=1, pause_seconds=0
    )
    assert len(written) == 1


def test_file_that_rolled_off_is_skipped(tmp_path):
    files = nemweb.list_zip_files(LISTING, nemweb.CURRENT_DISPATCHIS)

    class GoneThenOk(FakeSession):
        def get(self, url, timeout=None):
            self.calls.append(url)
            if url == files[0].url:
                r = FakeResponse(b"")
                r.status_code = 404
                return r
            return FakeResponse(_zip({files[1].name[:-4] + ".CSV": _sample_csv()}))

    written = nemweb.download_new_files(GoneThenOk({}), files, str(tmp_path), pause_seconds=0)
    assert len(written) == 1
