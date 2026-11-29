package main
import ("encoding/json";"os";"testing")
func load(t *testing.T)Fixture{t.Helper();b,e:=os.ReadFile("fixture.json");if e!=nil{t.Fatal(e)};var f Fixture;if e=json.Unmarshal(b,&f);e!=nil{t.Fatal(e)};return f}
func TestDeterminism(t *testing.T){f:=load(t);for _,mode:=range []string{"literal","alias"}{a,e:=Evaluate(f,mode);if e!=nil{t.Fatal(e)};b,e:=Evaluate(f,mode);if e!=nil{t.Fatal(e)};x,_:=json.Marshal(a);y,_:=json.Marshal(b);if string(x)!=string(y){t.Fatal("nondeterministic output")}}}
func TestAliasImprovesRecall(t *testing.T){f:=load(t);a,_:=Evaluate(f,"literal");b,_:=Evaluate(f,"alias");if b.RecallAt3<=a.RecallAt3{t.Fatalf("no improvement %.3f vs %.3f",b.RecallAt3,a.RecallAt3)};if b.FalseEquivalences!=0{t.Fatalf("false equivalences: %d",b.FalseEquivalences)}}
func TestRejectUnqualifiedFixture(t *testing.T){f:=load(t);f.Provenance="unverified";if _,e:=Evaluate(f,"alias");e==nil{t.Fatal("accepted unqualified fixture")}}
func TestPeerNodeNotEquivalent(t *testing.T){f:=load(t);got:=retrieve(f,Case{Language:"en",Query:"dht node"},"alias");if len(got)==0||got[0]!="node"{t.Fatalf("node not first: %v",got)};if contains(got,"peer"){t.Fatalf("conflation: %v",got)}}
