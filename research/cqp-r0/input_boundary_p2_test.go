package main

import (
	"bytes"
	"encoding/json"
	"reflect"
	"testing"
)

// Independent public synthetic boundary controls. No accepted semantic source.
func TestP2StrictWireIdentity(t *testing.T) {
	f := loaded(t)
	raw, err := json.Marshal(f)
	if err != nil { t.Fatal(err) }
	cases := []struct{name string; raw []byte}{
		{"case-alias",bytes.Replace(raw,[]byte(`"intent_id":`),[]byte(`"Intent_ID":`),1)},
		{"case-collision",append(append([]byte(nil),raw[:len(raw)-1]...),[]byte(`,"Intent_ID":"other-intent"}`)... )},
		{"nested-case-collision",bytes.Replace(raw,[]byte(`"external_consent":true`),[]byte(`"external_consent":true,"External_Consent":false`),1)},
		{"invalid-utf8",bytes.Replace(raw,[]byte(`"term":"`),[]byte{'"','t','e','r','m','"',':','"',0xff},1)},
	}
	for _, c := range cases {
		t.Run(c.name,func(t *testing.T){
			if bytes.Equal(raw,c.raw) {t.Fatal("counterexample not injected")}
			var v Intent
			if err := parseStrict(c.raw,&v); err == nil { t.Error("noncanonical or lossy wire input accepted") }
		})
	}
	var v Intent
	if err := parseStrict(raw,&v);err != nil {t.Fatal("canonical input rejected",err)}
}
func TestP2CompileDoesNotMutateCaller(t *testing.T) {
	f := loaded(t)
	// Intentionally unnormalized values and ordering, all within the public fixture contract.
	f.Clauses[0].Forms[0].Term = "  "+f.Clauses[0].Forms[0].Term+"  "
	f.Clauses[0].Forms[0].Language = "DE"
	f.Clauses[0].Forms[0],f.Clauses[0].Forms[2]=f.Clauses[0].Forms[2],f.Clauses[0].Forms[0]
	f.Targets[0],f.Targets[1]=f.Targets[1],f.Targets[0]
	raw,_:=json.Marshal(f)
	var want Intent
	if err:=json.Unmarshal(raw,&want);err!=nil {t.Fatal(err)}
	a,err:=Compile(f)
	if err!=nil {t.Fatal(err)}
	if !reflect.DeepEqual(f,want) {t.Error("Compile changed caller-owned slices or lexical forms")}
	b,err:=Compile(f)
	if err!=nil {t.Fatal(err)}
	if !reflect.DeepEqual(a,b)||a.ExecutionAuthorized||a.CPEPromotion {t.Fatal("nonrepeatable or authority-bearing preview")}
}
