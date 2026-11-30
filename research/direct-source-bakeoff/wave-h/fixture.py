"""Authored synthetic cases; not an independently adjudicated linguistic corpus."""
import unicodedata
DOCS = [
("th1","ภาษาไทยเป็นภาษาที่ใช้ในประเทศไทย"),("th2","เรียนภาษาไทยทุกวัน"),
("th3","หนังสือมีลิขสิทธิ์"),("th4","หนังสือที่เป็นสาธารณสมบัติ"),
("de1","Ein Café und ein gemeinfreies Werk"),("de2","Cafe\u0301 im Archiv"),
("de3","CAFE im Archiv"),("en1","public domain archive"),
("en2","public records in a private domain"),("ja1","著作権の資料"),
("ja2","著作物を読む"),("zh1","公共领域的文献"),("zh2","公共服务和研究领域"),
("mix","ภาษาไทย / public domain"),("split","abc bcd"),("join","abcd"),
("quote",'literal a"b marker'),("compat","ＡＢＣ"),
]
QUERIES = [
("th","ภาษาไทย",["th1","th2","mix"]),("th","ไทย",["th1","th2","mix"]),
("th","ลิขสิทธิ์",["th3"]),("th","สาธารณสมบัติ",["th4"]),
("de","Café",["de1","de2"]),("de","gemeinfrei",["de1"]),
("en","public domain",["en1","mix"]),("ja","著作権",["ja1"]),
("ja","権",["ja1"]),("zh","公共领域",["zh1"]),
("en","abcd",["join"]),("en",'a"b',["quote"]),
("en","ABC",[]),("en","impossible sentinel",[]),
]
def nfc(s): return unicodedata.normalize("NFC",s)
def oracle(docs, term): return sorted(i for i,t in docs if nfc(term) in nfc(t))
def check_fixture():
    for locale, term, ids in QUERIES:
        assert oracle(DOCS,term)==sorted(ids),(locale,term,oracle(DOCS,term),ids)
