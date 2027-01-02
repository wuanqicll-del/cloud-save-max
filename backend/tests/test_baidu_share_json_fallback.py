"""Synthetic Baidu pages. No account or network needed."""
import json
import unittest
from unittest.mock import Mock

from requests.cookies import RequestsCookieJar

from app.extensions.adapters.baidu_adapter import BaiduAdapter


source = {"uk": 10, "shareid": "12", "file_list": [{"fs_id": 2, "server_filename": "样片.mkv"}]}
nested = {"share_uk": "18", "shareid": "12", "file_list": {"list": source["file_list"]}}
data = json.dumps(source)
wrap = '<script id="share-data" type="application/json">{}</script>'.format
inline = wrap(data)
legacy = "<script>locals.mset(" + data + ");</script>"
cases = [
    ("legacy-setData", "yunData.setData(" + data + ");", source),
    ("legacy-mset", legacy, source),
    ("inline", inline, source),
    ("share-uk-nested", wrap(json.dumps(nested)), nested),
    ("no-data", "<html>Unavailable</html>", {}),
    ("invalid-json", wrap('{"file_list":invalid}'), {}),
    ("unrelated", wrap('{"file_list":[]}'), {}),
    ("javascript", inline.replace("application/json", "text/javascript"), {}),
    ("precedence", wrap(json.dumps(nested)) + legacy, source),
    ("multiple", wrap("null") + wrap("{}") + inline, source),
    ("external", inline.replace("id=", "src="), {}),
    ("text-json", inline.replace("application/json", "text/json"), source),
    ("legacy-malformed", "<script>locals.mset({oops});</script>" + inline, source),
    ("invalid-file", inline.replace("fs_id", "invalid"), {}),
    ("mime", inline.replace("application/json", "APPLICATION/JSON; charset=utf-8"), source),
    ("comment", "<!-- " + inline + " -->", {}),
    ("non-script", inline.replace("script", "code"), {}),
    ("no-uk", inline.replace('"uk"', '"user"'), {}),
    ("invalid-shareid", inline.replace('"12"', '"oops"'), {}),
    ("broken-followed-by-valid", wrap("[") + inline, source),
    ("empty", wrap('{"uk":1,"shareid":12,"file_list":[]}'), {"uk":1,"shareid":12,"file_list":[]}),
    ("multiline", wrap(json.dumps(source, ensure_ascii=False, indent=2)), source),
    ("truncated", inline.split("</script>")[0], {}),
    ("stray-text", wrap("null") + data, {}),
    ("empty-legacy", "locals.mset({});" + inline, source),
    ("zero-code", 'locals.mset({"errno":"0"});' + inline, source),
    ("empty-files", "yunData.setData({\"file_list\":[]});" + inline, source),
    ("empty-inline", wrap('{"uk":1,"shareid":12,"file_list":[]}') + inline, source),
    ("explicit-error", 'locals.mset({"errno":-9});' + inline, {"errno": -9}),
]


class SharePageTest(unittest.TestCase):
    def test_page_formats(self):
        for label, html, expected in cases:
            with self.subTest(label):
                response = Mock(text=html, cookies=RequestsCookieJar())
                response.cookies.set("sample", "updated")
                client = Mock()
                client._request.return_value = response
                client._session.cookies = RequestsCookieJar()
                self.assertEqual(BaiduAdapter._api_shared_paths(client, "offline"), expected)
                self.assertEqual(client._session.cookies.get("sample"), "updated")
                client._request.assert_called_once_with("GET", "offline", params=None)
