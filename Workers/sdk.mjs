import { Codex } from "@openai/codex-sdk";
import { readFileSync } from "node:fs";
const {prompt,images,exe}=JSON.parse(readFileSync(0,"utf8"));
const abort=new AbortController();
process.once("SIGTERM",()=>abort.abort());
const cli=new Codex({codexPathOverride:exe,env:process.env,
 config:{features:{shell_tool:false,unified_exec:false,plugins:false,apps:false,computer_use:false,multi_agent:false,multi_agent_v2:false},project_doc_max_bytes:0},
 configOverrides:["mcp_servers={}","hooks={}"]});
const thread=cli.startThread({sandboxMode:"read-only",skipGitRepoCheck:true,workingDirectory:process.cwd(),webSearchMode:"disabled",approvalPolicy:"never",networkAccessEnabled:false});
const {events}=await thread.runStreamed([{type:"text",text:prompt},...images.map(path=>({type:"local_image",path}))],{signal:abort.signal});
let final="";
for await(const event of events){
 if(event.type==="item.completed" && event.item.type==="agent_message") final=event.item.text;
 if(event.type==="turn.failed" || event.type==="error") throw Error("SDK failed");
}
process.stdout.write(JSON.stringify(JSON.parse(final)));
