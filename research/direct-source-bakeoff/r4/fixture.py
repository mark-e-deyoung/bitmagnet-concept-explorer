import json,sys
samples=[("en","public domain","This archive contains public domain books and freely reusable historical records."),
("de","gemeinfrei","Dieses Archiv enthält gemeinfrei veröffentlichte Bücher und historische Dokumente."),
("th","สาธารณสมบัติ","หอจดหมายเหตุนี้มีหนังสือที่เป็นสาธารณสมบัติและเอกสารประวัติศาสตร์"),
("ja","著作権","この資料館には著作権に関する歴史資料があります。"),
("zh","公共领域","这个档案馆包含公共领域的历史文献。")]
docs=[{"id":f"{lang}-{i:03d}","body":body+f" record{i:03d}"} for lang,_,body in samples for i in range(200)]
with open(sys.argv[1],"w",encoding="utf-8") as f: json.dump(docs,f,ensure_ascii=False,sort_keys=True)
