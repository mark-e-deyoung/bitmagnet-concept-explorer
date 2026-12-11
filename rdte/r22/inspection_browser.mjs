import assert from "node:assert/strict";
import { chromium } from "@playwright/test";
const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||"/usr/bin/google-chrome",headless:true,args:["--no-sandbox"]});
try{
 const page=await browser.newPage({viewport:{width:1280,height:1000},httpCredentials:{username:process.env.BCE_AUTH_USER,password:process.env.BCE_AUTH_PASSWORD}});
 const posts=[],leaks=[],errors=[];
 page.on("request",r=>{if(r.method()==="POST"&&r.url().includes("/api/v1/inspection/sample"))posts.push(r.url());if(r.postData()?.includes("fixture-authority")||r.url().includes("fixture-authority"))leaks.push(r.url())});
 page.on("pageerror",e=>errors.push(String(e)));
 await page.goto("http://127.0.0.1:3086/inspect");
 await page.getByRole("button",{name:"Query cached and live manifest"}).click();
 await page.waitForFunction(()=>document.querySelector("#status").textContent.includes("Verified manifest ready"));
 assert.equal(await page.locator("#rows tr").count(),3);
 assert.match(await page.locator("#cache-state").textContent(),/CAPPED/);
 assert.equal(posts.length,0);
 assert.equal(await page.locator("#sample").isDisabled(),true);
 await page.getByLabel("File from verified manifest").selectOption("1");
 await page.getByLabel("I intend this bounded acquisition, including required piece overhead.").check();
 const requestID=page.locator("#request-id");
 for(const invalid of ["../unsafe", "bad id", "Thai-ตัวอย่าง", "-prefix"]){
  await requestID.fill(invalid);
  await page.getByRole("button",{name:"Acquire and verify sample"}).click();
  await page.waitForFunction(()=>document.querySelector("#status").textContent.startsWith("Invalid request ID."));
  assert.equal(posts.length,0,"invalid request identity must be refused before HTTP acquisition");
 }
 await requestID.fill("fixture-safe-ui-1");
 await page.getByRole("button",{name:"Acquire and verify sample"}).click();
 await page.waitForFunction(()=>document.querySelector("#status").textContent==="Verified sample ready.");
 assert.equal(await page.locator("#content").textContent(),"day,value\n1,10\n2,20\n3,15\n");
 assert.match(await page.locator("#receipt").textContent(),/25 verified bytes.*16384 B/);
 const evidence=await page.locator("#sample-evidence").innerText();
 for(const field of ["Request ID","Sample ID","Target infohash","Manifest SHA-256","Admitted epoch","File index","Verified range","Required piece bytes","Content SHA-256","Verification"])assert.ok(evidence.includes(field),"missing causal field: "+field);
 assert.ok(evidence.includes("fixture-safe-ui-1"),"request ID must survive into verified human evidence");
 assert.ok(evidence.includes("INSPECTED_RANGE_ONLY"),"evidence must not imply complete artifact");
 assert.ok(evidence.includes("16384"),"piece closure must be visible");
 await page.getByLabel("Display").selectOption("hex");
 assert.match(await page.locator("#content").textContent(),/64 61 79 2c 76 61 6c 75 65/);
 assert.equal(posts.length,1);assert.equal(leaks.length,0);assert.equal(errors.length,0);
 await page.screenshot({path:"evidence/inspection-desktop.png",fullPage:true});
 await page.setViewportSize({width:390,height:844});
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true);
 await page.screenshot({path:"evidence/inspection-mobile.png",fullPage:true});
 console.log("R22_BROWSER "+JSON.stringify({cached_rows:1,live_rows:3,invalid_id_refusals:4,invalid_id_posts:0,explicit_posts:1,causal_evidence_fields:10,text:true,hex:true,mobile_no_overflow:true,token_in_url_or_body:0,page_errors:0}));
}finally{await browser.close()}
