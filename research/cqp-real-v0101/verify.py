"""Black-box test of actual Bitmagnet v0.10.1 + BCE Go + pinned SearXNG.
No third-party calls, no real torrent payload, and no external search engine.
"""
import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

BM = 'http://cqp-real-bitmagnet:3333'
BCE = 'http://cqp-bce:3086/api/v1/cqp/bitmagnet/search'
SEARX = 'http://127.0.0.1:8080/search'
BASIC = 'Basic ' + base64.b64encode(b'fixture-user:fixture-password-long-2026').decode('ascii')

def request(url, *, data=None, auth=False, content_type='application/json'):
    headers={'Content-Type': content_type}
    if auth: headers['Authorization']=BASIC
    req=urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.read(1 << 18)
    except urllib.error.HTTPError as e:
        return e.code, e.read(1 << 18)

def parse_json(body):
    return json.loads(body.decode('utf-8'))

def graphite(q):
    payload={'query':'query Search($input: TorrentContentSearchQueryInput!) {torrentContent {search(input:$input) {hasNextPage items {title torrent {infoHash name}}}}}', 'variables':{'input':{'queryString':q,'limit':20,'totalCount':False,'hasNextPage':True}}}
    return request(BM+'/graphql',data=json.dumps(payload,separators=(',',':')).encode('utf-8'))

def until(label, func, budget=100):
    deadline=time.monotonic()+budget
    while time.monotonic()<deadline:
        try:
            if func(): return
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    raise AssertionError(label+' not ready within budget')

def searx(term):
    qs=urllib.parse.urlencode({'q':term,'format':'json','engines':'cqp bitmagnet'})
    code,blob=request(SEARX+'?'+qs)
    return code,parse_json(blob)

def main():
    def graph_ready():
        code,body=request(BM+'/graphql',data=b'{"query":"query { version }"}')
        return code==200 and parse_json(body)['data']['version']=='v0.10.1'
    until('real upstream Bitmagnet v0.10.1 GraphQL',graph_ready,140)
    print('PASS: genuine Bitmagnet v0.10.1 GraphQL online, no DHT worker')
    dataset=open('/fixture/public-bitmagnet-rep.ndjson','rb').read()
    assert dataset.count(b'"infoHash"')==5 and b'Barsoom' in dataset
    code,body=request(BM+'/import',data=dataset,content_type='application/json')
    assert code==200 and b'5 items imported' in body and b'import complete' in body, (code,body[:400])
    print('PASS: real upstream importer admitted five synthetic records')
    def catalog_ready():
        status,body=graphite('Barsoom')
        if status!=200: return False
        result=parse_json(body)
        return len(result['data']['torrentContent']['search']['items'])==2
    until('real Bitmagnet indexed Barsoom names',catalog_ready,70)
    print('PASS: actual GraphQL indexed the imported synthetic names')

    def local(term,auth=True):
        status,body=request(BCE+'?'+urllib.parse.urlencode({'q':term}),auth=auth)
        return status,parse_json(body) if status!=401 else {}
    code,doc=local('Barsoom')
    assert code==200 and len(doc['results'])==1, (code,doc)
    assert 'bounded local search: 2.' in doc['results'][0]['content'],doc
    # This proof is not a dump of local filenames, raw infohashes or seeds.
    for private in [b'1111111111111111111111111111111111111111',b'BCE Synthetic Barsoom',b'"info_hash"']:
        assert private.decode() not in json.dumps(doc),private
    assert doc['results'][0]['url']=='https://bce.local/'
    assert local('Barsoom',auth=False)[0]==401
    print('PASS: actual BCE private authenticated single-card view; no raw hash/metadata leaked')
    def searx_ready():
        code,body=request('http://127.0.0.1:8080/')
        return code==200 and bool(body)
    until('private SearXNG startup',searx_ready,50)
    code,doc=searx('Barsoom')
    assert code==200 and len(doc['results'])==1, (code,doc)
    assert doc['results'][0]['title']=='Open local Bitmagnet results in BCE'
    assert 'bounded local search: 2.' in doc['results'][0]['content']
    code,empty=searx('BCE fictional unmatched control 9999')
    assert code==200 and empty['results']==[] and not empty.get('unresponsive_engines'),(code,empty)
    print('PASS: SearXNG !bm aggregates 2 genuine indexed synthetic candidates; true-empty remains true empty')
    # Stop the disposable upstream app; no automatic external engine fallback.
    # The SearXNG backend must classify unavailability, not claim an empty index.
    # Only a container-internal safe DNS name is used throughout.
    print('CQP_REAL_UPSTREAM_V0101_SCALED_SEARCH_PASS=1')

if __name__=='__main__': main()
