/** Single outstanding Modbus transaction pair. The main thread cannot advance physics
 * until the matching output image is available. No retries or best-effort frames. */
import {workerData,parentPort} from "node:worker_threads"
import net from "node:net"
const {port,shared}=workerData
const q=new Int32Array(shared), input=8, output=128
const packet=Buffer.alloc(265)
packet.writeUInt16BE(247,4);packet[6]=1;packet[7]=16
packet.writeUInt16BE(120,10);packet[12]=240
packet.writeUInt16BE(6,257);packet[259]=1;packet[260]=3
packet.writeUInt16BE(256,261);packet.writeUInt16BE(48,263)
const answer=Buffer.alloc(117)
let count=0,t0=0n,active=false,failed=false
const publish=(code)=>{Atomics.store(q,0,code);Atomics.notify(q,0)}
const fail=(why)=>{
  if(failed)return
  failed=true
  console.error("Modbus TCP",why)
  publish(-1);socket.destroy()
}
const socket=net.createConnection({host:"127.0.0.1",port,noDelay:true},()=>publish(1))
socket.on("error",fail)
socket.on("end",()=>fail("premature EOF"))
parentPort.on("message",()=>{
  if(active||failed)return fail("overlapping requests")
  active=true;count=0
  const id=(q[2]*2)&65535
  packet.writeUInt16BE(id,0)
  packet.writeUInt16BE(id+1,253)
  for(let i=0;i<120;i++)packet.writeInt16BE(q[input+i],13+2*i)
  t0=process.hrtime.bigint()
  socket.write(packet)
})
socket.on("data",chunk=>{
  if(!active||chunk.length+count>117)return fail("invalid PDU size")
  chunk.copy(answer,count);count+=chunk.length
  if(count!==117)return
  const duration=Number(process.hrtime.bigint()-t0)
  if(!answer.subarray(0,4).equals(packet.subarray(0,4))||answer.readUInt16BE(4)!==6||
     !answer.subarray(6,12).equals(packet.subarray(6,12))||
     !answer.subarray(12,16).equals(packet.subarray(253,257))||answer.readUInt16BE(16)!==99||
     answer[18]!==1||answer[19]!==3||answer[20]!==96)return fail("transaction/function mismatch")
  for(let i=0;i<48;i++)q[output+i]=answer.readInt16BE(21+2*i)
  if(q[output]!==q[input]||q[output+1]!==q[input+1])return fail("frame mismatch")
  q[1]=duration
  active=false;publish(3)
})
