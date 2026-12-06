package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"
	"sync"
	"testing"
)

func TestP3EscapedUnicodeScalars(t *testing.T) {
	f := loaded(t)
	needle := "wire-marker-p3"
	f.Clauses[0].Forms[0].Term = needle
	raw, err := json.Marshal(f)
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, encoded, want string
		bad bool
	}{
		{"high-alone", `\uD800`, "", true},
		{"low-alone", `\uDC00`, "", true},
		{"high-then-text", `\uDBFFx`, "", true},
		{"two-high", `\uD800\uDBFF`, "", true},
		{"reversed-pair", `\uDC00\uD800`, "", true},
		{"valid-pair", `\uD83D\uDE00`, "😀", false},
		{"minimum-pair", `\uD800\uDC00`, "\U00010000", false},
		{"maximum-pair", `\uDBFF\uDFFF`, "\U0010FFFF", false},
		{"escaped-backslash", `\\uD800`, `\uD800`, false},
		{"actual-replacement-scalar", `\uFFFD`, "\uFFFD", false},
		{"escaped-quote-and-pair", `\"\uD83D\uDE00`, "\"😀", false},
	} {
		t.Run(tc.name,func(t *testing.T){
			wire:=bytes.Replace(raw,[]byte(needle),[]byte(tc.encoded),1)
			if bytes.Equal(wire,raw) {t.Fatal("counterexample not injected")}
			var v Intent
			err:=parseStrict(wire,&v)
			if tc.bad {
				if err==nil {t.Error("unpaired surrogate silently accepted")}
				return
			}
			if err!=nil {t.Fatal(err)}
			if got:=v.Clauses[0].Forms[0].Term;got!=tc.want {t.Errorf("scalar changed: %q != %q",got,tc.want)}
		})
	}
}

func TestP3ConcurrentSharedInput(t *testing.T) {
	for _, blocked:=range []bool{false,true} {
		t.Run(fmt.Sprint("blocked=",blocked),func(t *testing.T){
			f:=loaded(t)
			f.Clauses[0].Forms[0].Term="  "+f.Clauses[0].Forms[0].Term+"  "
			f.Clauses[0].Forms[0].Language=strings.ToUpper(f.Clauses[0].Forms[0].Language)
			f.Targets[0],f.Targets[1]=f.Targets[1],f.Targets[0]
			f.Privacy.ExternalConsent=!blocked
			raw,_:=json.Marshal(f)
			want,err:=Compile(f)
			if err!=nil {t.Fatal(err)}
			start:=make(chan struct{})
			var wg sync.WaitGroup
			for i:=0;i<32;i++ {
				wg.Add(1)
				go func(){
					defer wg.Done()
					<-start
					for j:=0;j<20;j++ {
						got,err:=Compile(f)
						if err!=nil||!reflect.DeepEqual(got,want)||got.ExecutionAuthorized||got.CPEPromotion {
							t.Errorf("shared compile drift or authority: %v",err)
							return
						}
					}
				}()
			}
			close(start)
			wg.Wait()
			after,_:=json.Marshal(f)
			if !bytes.Equal(raw,after) {t.Fatal("shared input changed")}
			if blocked && len(want.Requests)!=0 {t.Fatal("blocked plan emitted requests")}
		})
	}
}
