import sys,json
terms=dict(zip(["public domain","gemeinfrei","สาธารณสมบัติ","著作権","公共领域","impossible sentinel"],["en","de","th","ja","zh",None]))
seen=set()
for line in open(sys.argv[1],encoding="utf-8"):
    if not line.startswith("{"): continue
    row=json.loads(line)
    if "term" not in row: continue
    term=row["term"]; lang=terms[term]
    assert term not in seen
    seen.add(term)
    ids=row.pop("ids")
    assert len(ids)==len(set(ids))
    expected={f"{lang}-{i:03d}" for i in range(200)} if lang else set()
    hits=len(set(ids)&expected)
    print(json.dumps({**row,"returned":len(ids),"relevant":hits,"expected":len(expected),"precision":hits/len(ids) if ids else None,"recall":hits/len(expected) if expected else None,"negative_pass":not ids if not expected else None},ensure_ascii=False))
assert seen==set(terms)
