import test from 'node:test';
import assert from 'node:assert/strict';
import {hostnameFromStatus,assertUnusedServe} from './tailscale.mjs';
test('uses the connected device DNS name, not an arbitrary URL or peer hostname',()=>{
 assert.equal(hostnameFromStatus({BackendState:'Running',Self:{DNSName:'My-Mac.tail123.ts.net.',Online:true}}),'my-mac.tail123.ts.net');
 for(const DNSName of ['https://mac.tail.ts.net','mac.tail.ts.net/','evil.test','x..ts.net','-bad.tail.ts.net'])assert.throws(()=>hostnameFromStatus({BackendState:'Running',Self:{DNSName}}));
 for(const BackendState of ['Stopped','NeedsLogin','NeedsMachineAuth'])assert.throws(()=>hostnameFromStatus({BackendState,Self:{DNSName:'mac.tail.ts.net'}}));
 assert.throws(()=>hostnameFromStatus({BackendState:'Running',Self:{DNSName:'mac.tail.ts.net',Online:false}}));
});
test('refuses existing private or public mappings, rather than overwriting them',()=>{
 for(const config of [null,{}, {TCP:{},Web:{},AllowFunnel:{}}])assert.doesNotThrow(()=>assertUnusedServe(config));
 for(const config of [[],true,{TCP:{443:{HTTPS:true}}},{AllowFunnel:{'mac.tail.ts.net:443':true}},{Web:{'other.tail.ts.net:443':{}}}])assert.throws(()=>assertUnusedServe(config));
});
