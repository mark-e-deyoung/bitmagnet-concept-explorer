"""Measure ICU word-sequence retrieval separately from literal retrieval."""
import functools,json,subprocess,sys
from fixture import DOCS,QUERIES,nfc,check_fixture
check_fixture()
binary=sys.argv[1]
@functools.lru_cache(maxsize=512)
def tokens(locale,text):
    return tuple(subprocess.check_output([binary,locale,nfc(text)],text=True,encoding="utf-8",timeout=5).splitlines())
def contains(hay,needle):
    return bool(needle) and any(hay[i:i+len(needle)]==needle for i in range(len(hay)-len(needle)+1))
assert tokens("th","  ... ")==()
assert tokens("en","abc bcd")==("abc","bcd")
assert not contains(tokens("en","abc bcd"),tokens("en","abcd"))
assert contains(tokens("de","Cafe\u0301"),tokens("de","Café"))
count=0; exact=0
for locale,term,want in QUERIES:
    q=tokens(locale,term)
    hit=sorted(i for i,t in DOCS if contains(tokens(locale,t),q))
    want=sorted(want)
    row={"locale":locale,"query":term,"tokens":q,"literal_expected":want,"word_hits":hit,"exact_literal":hit==want,"false_positives":sorted(set(hit)-set(want)),"misses":sorted(set(want)-set(hit))}
    print(json.dumps(row,ensure_ascii=False),flush=True);count+=1;exact+=hit==want
print(json.dumps({"queries":count,"exact_literal_sets":exact,"quality_is_measurement_not_admission":True,"unicode_normalization":"NFC","icu_word_controls":"PASS"}))
