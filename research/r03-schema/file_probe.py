"""Assert ordered file pages and tags on the synthetic fixture."""
import sys

from probe import graphql
from verify import until

HASH = "1111111111111111111111111111111111111111"
FILES = """
query Files($input: TorrentFilesQueryInput!) {
  torrent { files(input: $input) { hasNextPage items { infoHash index path } } }
}
"""
TAGS = """
query Tags($input: TorrentContentSearchQueryInput!) {
  torrentContent { search(input: $input) { items { torrent { tagNames } } } }
}
"""


def check(count):
    until("restarted pinned GraphQL", lambda: graphql("query { version }")["version"] == "v0.10.1")
    for offset in range(count + 1):
        page = graphql(FILES, {"input": {
            "infoHashes": [HASH], "limit": 1, "offset": offset, "hasNextPage": True,
            "cached": False, "orderBy": [{"field": "index"}],
        }})["torrent"]["files"]
        expected = [{"infoHash": HASH, "index": offset, "path": f"fictional-{offset}.txt"}] if offset < count else []
        assert page["items"] == expected and page["hasNextPage"] is (offset + 1 < count), page
    tag_rows = graphql(TAGS, {"input": {
        "infoHashes": [HASH], "limit": 1, "cached": False,
    }})["torrentContent"]["search"]["items"]
    assert tag_rows == [{"torrent": {"tagNames": ["r03-fictional"]}}], tag_rows
    print(f"PASS synthetic file offsets 0..{count}, terminal page, uniqueness and tag read", flush=True)


if __name__ == "__main__":
    check(int(sys.argv[1]))
