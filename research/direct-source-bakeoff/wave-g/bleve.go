// Public synthetic research only. Exact-substring retrieval, not semantic equivalence.
package main

import (
 "encoding/json"
 "fmt"
 "log"
 "os"
 "path/filepath"
 "sort"
 "strings"
 "time"

 "github.com/blevesearch/bleve/v2"
)

type Document struct { ID string `json:"id"`; Body string `json:"body"` }
type Query struct { Term string; Want []string }
type Cohort struct { Name string; Docs []Document; Queries []Query }
func grams(s string) []string {
 r:=[]rune(s); seen:=map[string]bool{}; var out []string
 for i:=0;i+3<=len(r);i++ { g:=string(r[i:i+3]); if !seen[g] { seen[g]=true;out=append(out,g) } }
 return out
}
func check(err error) { if err!=nil { log.Fatal(err) } }
func same(a,b []string) bool { if len(a)!=len(b) {return false};for i:=range a {if a[i]!=b[i] {return false}};return true }
func frozen(path string) Cohort {
 f,e:=os.Open(path);check(e);defer f.Close()
 var docs []Document;check(json.NewDecoder(f).Decode(&docs))
 c:=Cohort{Name:"frozen-r4",Docs:docs}
 for _,v:=range []struct{term,lang string}{{"public domain","en"},{"gemeinfrei","de"},{"สาธารณสมบัติ","th"},{"著作権","ja"},{"公共领域","zh"},{"impossible sentinel",""}} {
  q:=Query{Term:v.term}
  if v.lang!="" {for i:=0;i<200;i++ {q.Want=append(q.Want,fmt.Sprintf("%s-%03d",v.lang,i))}}
  c.Queries=append(c.Queries,q)
 }
 return c
}
func held() Cohort {
 return Cohort{Name:"authored-control",Docs:[]Document{
  {"th-1","หนังสือที่เป็นสาธารณสมบัติและเอกสารเก่า"},
  {"th-2","สาธารณสมบัติ คือผลงานที่ใช้ได้"},
  {"th-3","หนังสือมีลิขสิทธิ์และเอกสารเก่า"},
  {"th-4","สมบัติสาธารณะ ไม่ใช่คำเดียวกัน"},
  {"en-1","a public domain archive of documents"},
  {"en-2","public records in a private domain"},
  {"de-1","Ein gemeinfreies Werk im Archiv"},
  {"de-2","Das Werk ist gemeinfrei."},
  {"ja-1","著作権の資料を読む"},
  {"ja-2","著作物について"},
  {"zh-1","公共领域的文献"},
  {"zh-2","公共服务和研究领域"},
  {"mix-1","archive: สาธารณสมบัติ / public domain"},
  {"noise-1","unrelated synthetic control"},
  {"split-1","abc bcd"},
  {"split-2","abcd"},
 },Queries:[]Query{
  {"สาธารณสมบัติ",[]string{"th-1","th-2","mix-1"}},
  {"ลิขสิทธิ์",[]string{"th-3"}},
  {"public domain",[]string{"en-1","mix-1"}},
  {"gemeinfrei",[]string{"de-1","de-2"}},
  {"著作権",[]string{"ja-1"}},
  {"公共领域",[]string{"zh-1"}},
  {"abcd",[]string{"split-2"}},
  {"impossible sentinel",nil},
 }}
}
func run(c Cohort,arm string) {
 dir,e:=os.MkdirTemp("","bleve-waveg-");check(e);defer os.RemoveAll(dir)
 p:=filepath.Join(dir,"index")
 m:=bleve.NewIndexMapping()
 if arm=="trigram-verified" {
  dm:=bleve.NewDocumentMapping()
  fm:=bleve.NewTextFieldMapping();fm.Analyzer="keyword"
  dm.AddFieldMappingsAt("grams",fm)
  m.DefaultMapping=dm
 }
 start:=time.Now();idx,e:=bleve.New(p,m);check(e);defer idx.Close()
 bodies:=map[string]string{};batch:=idx.NewBatch()
 for _,d:=range c.Docs { if _,ok:=bodies[d.ID];ok {log.Fatal("duplicate document ID")};bodies[d.ID]=d.Body
  data:=map[string]interface{}{"body":d.Body}
  if arm=="trigram-verified" {data["grams"]=grams(d.Body)}
  check(batch.Index(d.ID,data))
 }
 check(idx.Batch(batch)); buildUS:=time.Since(start).Microseconds()
 n,e:=idx.DocCount();check(e);if n!=uint64(len(c.Docs)) {log.Fatal("doc count")}
 for _,q:=range c.Queries {
  // Independent raw-text scan must agree with the fixed authored ID oracle.
  var direct []string
  for id,body:=range bodies {if strings.Contains(body,q.Term){direct=append(direct,id)}}
  sort.Strings(direct);sort.Strings(q.Want)
  if !same(direct,q.Want) {log.Fatalf("oracle disagreement: %s want=%v scan=%v",q.Term,q.Want,direct)}
  var req *bleve.SearchRequest
  if arm=="trigram-verified" {
   g:=grams(q.Term)
   if len(g)==0 {
    // Explicit short-literal scan fallback; no claim of indexed speed.
    req=bleve.NewSearchRequestOptions(bleve.NewMatchAllQuery(),len(c.Docs),0,false)
   } else {
    conj:=bleve.NewConjunctionQuery()
    for _,v:=range g {t:=bleve.NewTermQuery(v);t.SetField("grams");conj.AddQuery(t)}
    req=bleve.NewSearchRequestOptions(conj,len(c.Docs),0,false)
   }
  } else {
   t:=bleve.NewMatchPhraseQuery(q.Term);t.SetField("body")
   req=bleve.NewSearchRequestOptions(t,len(c.Docs),0,false)
  }
  start=time.Now();res,e:=idx.Search(req);check(e)
  ids:=make([]string,0);seen:=map[string]bool{}
  for _,hit:=range res.Hits {
   body,ok:=bodies[hit.ID];if !ok||seen[hit.ID] {log.Fatal("invalid result identity")}
   seen[hit.ID]=true
   if arm=="default"||strings.Contains(body,q.Term) {ids=append(ids,hit.ID)}
  }
  elapsed:=time.Since(start).Microseconds();sort.Strings(ids)
  wanted:=map[string]bool{};for _,id:=range q.Want{wanted[id]=true}
  tp:=0;for _,id:=range ids{if wanted[id]{tp++}}
  row:=map[string]interface{}{"cohort":c.Name,"arm":arm,"term":q.Term,"expected":len(q.Want),"returned":len(ids),"relevant":tp,"candidate_count":len(res.Hits),"exact":same(ids,q.Want),"search_us":elapsed,"ids":ids}
  out,e:=json.Marshal(row);check(e);fmt.Println(string(out))
  if arm=="trigram-verified"&&!same(ids,q.Want){log.Fatal("verified literal control failure")}
 }
 var size int64
 check(filepath.Walk(p,func(_ string,info os.FileInfo,err error)error{if err==nil&&!info.IsDir(){size+=info.Size()};return err}))
 out,e:=json.Marshal(map[string]interface{}{"cohort":c.Name,"arm":arm,"documents":len(c.Docs),"build_us":buildUS,"index_bytes_open":size});check(e);fmt.Println(string(out))
}
func main(){if len(os.Args)!=2{log.Fatal("usage: waveg corpus.json")};for _,c:=range []Cohort{frozen(os.Args[1]),held()}{for _,arm:=range []string{"default","trigram-verified"}{run(c,arm)}}}
