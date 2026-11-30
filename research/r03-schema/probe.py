"""Read-only wire checks against the existing disposable v0.10.1 stack."""
import hashlib
import json

from verify import BM, parse_json, request


def graphql(query, variables=None):
    payload = json.dumps({"query": query, "variables": variables or {}}).encode()
    status, body = request(BM + "/graphql", data=payload)
    document = parse_json(body)
    if status != 200 or document.get("errors"):
        raise AssertionError((status, document))
    return document["data"]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def main():
    schema_query = """
    query Contract($name: String!) {
      __type(name: $name) {
        name kind
        fields { name args { name type { kind name ofType { kind name } } } type { kind name ofType { kind name } } }
        inputFields { name type { kind name ofType { kind name } } }
        enumValues { name }
      }
    }
    """
    types = (
        "Query", "TorrentQuery", "TorrentContentQuery", "TorrentContentSearchQueryInput",
        "TorrentContentSearchResult", "Torrent", "TorrentFile", "TorrentFilesQueryInput",
        "TorrentFilesQueryResult",
    )
    schema = {name: graphql(schema_query, {"name": name})["__type"] for name in types}
    assert all(schema.values()), schema.keys()
    print("SCHEMA_PROJECTION_SHA256=" + digest(schema), flush=True)
    search = """
    query SearchPage($input: TorrentContentSearchQueryInput!) {
      torrentContent { search(input: $input) { hasNextPage items {
        id torrent { infoHash tagNames hasFilesInfo filesCount files { index path } }
      } } }
    }
    """
    rows = []
    for offset, expected_count, expected_next in [(0, 1, True), (1, 1, False), (2, 0, False)]:
        page = graphql(search, {"input": {
            "queryString": "Barsoom", "limit": 1, "offset": offset,
            "totalCount": False, "hasNextPage": True, "orderBy": [{"field": "info_hash"}],
        }})["torrentContent"]["search"]
        assert len(page["items"]) == expected_count and page["hasNextPage"] is expected_next, page
        rows.extend(page["items"])
        print(f"SEARCH offset={offset} rows={expected_count} hasNextPage={str(expected_next).lower()}", flush=True)
    assert len({row["id"] for row in rows}) == 2
    assert len({row["torrent"]["infoHash"] for row in rows}) == 2
    files = """
    query Files($input: TorrentFilesQueryInput!) {
      torrent { files(input: $input) { hasNextPage items { infoHash index path } } }
    }
    """
    for row in rows:
        torrent = row["torrent"]
        assert torrent["tagNames"] == [], torrent
        assert torrent["hasFilesInfo"] is False and not torrent["files"], torrent
        page = graphql(files, {"input": {
            "infoHashes": [torrent["infoHash"]], "limit": 1, "offset": 0, "hasNextPage": True,
        }})["torrent"]["files"]
        assert page["items"] == [] and page["hasNextPage"] is False, page
    print("PASS content pagination, deduplication, tag read and file-empty controls", flush=True)


if __name__ == "__main__":
    main()
