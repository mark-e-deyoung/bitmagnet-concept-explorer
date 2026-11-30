import pathlib, subprocess, time, json, hashlib, zipfile, sys, tempfile
jar=sys.argv[1]
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d)
    fixtures={"text.txt":"public domain gemeinfrei สาธารณสมบัติ", "page.html":"<html><body><article>public domain gemeinfrei สาธารณสมบัติ</article></body></html>", "data.csv":"label,value\npublic domain,gemeinfrei\n", "data.xml":"<root><label>public domain gemeinfrei</label></root>"}
    for name,body in fixtures.items(): (p/name).write_text(body,encoding="utf-8")
    doc=p/"document.docx"
    with zipfile.ZipFile(doc,"w") as z:
        z.writestr("[Content_Types].xml",'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>public domain gemeinfrei สาธารณสมบัติ</w:t></w:r></w:p></w:body></w:document>')
    results=[]
    for f in sorted(p.iterdir()):
        t=time.perf_counter()
        r=subprocess.run(["java","-Xmx256m","-jar",jar,"-t",str(f)],capture_output=True,timeout=30)
        out=r.stdout.decode("utf-8",errors="replace")
        results.append({"name":f.name,"bytes":f.stat().st_size,"sha256":hashlib.sha256(f.read_bytes()).hexdigest(),"exit":r.returncode,"ms":round((time.perf_counter()-t)*1000,2),"en":"public domain" in out,"de":"gemeinfrei" in out,"th":"สาธารณสมบัติ" in out,"stderr":r.stderr.decode("utf-8",errors="replace")[-1000:]})
    print(json.dumps(results,ensure_ascii=False,indent=2))
    assert all(r["exit"]==0 and r["en"] and r["de"] and (r["th"] if r["name"] in ("document.docx","page.html","text.txt") else True) for r in results)
