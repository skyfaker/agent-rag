import React, {useRef, useState} from 'react'
import {createRoot} from 'react-dom/client'
import '../src/style.css'
import {WorkspaceDeleteDialog} from '../src/components/WorkspaceDeleteDialog'
import {ConversationTimeline} from '../src/components/ConversationTimeline'
import {ChatContainerRoot, ChatContainerContent} from '../src/components/prompt-kit/ChatContainer'
import {ScrollButton} from '../src/components/prompt-kit/ScrollButton'
const messages = Array.from({length:40}, (_,i)=>[{id:i*2+1,role:'user' as const,content:`第 ${i+1} 个问题：如何整理研究资料？`},{id:i*2+2,role:'assistant' as const,content:'这是隔离测试中的回答摘要。资料按主题分类，建立索引后即可检索。'.repeat(8)}]).flat()
function Test(){
 const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[requests,setRequests]=useState(0),[done,setDone]=useState(false),[extra,setExtra]=useState('')
 const locked=useRef(false)
 return <><div style={{height:68,display:'flex',gap:20,alignItems:'center'}}><button onClick={()=>{setOpen(true);setError('')}}>打开测试删除弹窗</button><span>请求次数：{requests}</span><span>{done?'测试删除成功':''}</span><button onClick={()=>setExtra(x=>x+'新增流式内容。'.repeat(500))}>追加回答内容</button></div><section className="chat-page"><ChatContainerRoot className="conversation has-messages"><ChatContainerContent className="conversation-content"><div className="message-list">{messages.map(m=><div className={`chat-message ${m.role}`} id={`message-${m.id}`} key={m.id} style={{minHeight:m.role==='user'?50:240}}>{m.content}</div>)}<div>{extra}</div></div></ChatContainerContent><ConversationTimeline messages={messages}/><ScrollButton className="chat-scroll-button"/></ChatContainerRoot></section>{open&&<WorkspaceDeleteDialog workspace={{id:999,name:'QA 知识库'}} fileCount={3} busy={busy} error={error} onClose={()=>{if(!locked.current)setOpen(false)}} onConfirm={()=>{if(locked.current)return;locked.current=true;setBusy(true);setRequests(n=>n+1);setTimeout(()=>{setBusy(false);locked.current=false;if(requests===0)setError('模拟网络失败，请重试。');else{setDone(true);setOpen(false)}},1000)}}/>}</>
}
createRoot(document.getElementById('root')!).render(<Test/>);
