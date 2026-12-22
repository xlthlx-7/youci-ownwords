import {ParagraphSettings} from './learning/ParagraphSettings';
import {ReviewSettings} from './review/GroupControls';
import {SemanticPreference} from './review/SemanticPreference';
import {useState} from 'react';
import {useAccount} from './account-context';
import {useQuery} from '@tanstack/react-query';
import {api} from './api';
import {wordApi} from './word-api';
import {PageTitle,ErrorBox} from './UI';
export function Settings(){
 const [logoutError,setLogoutError]=useState<unknown>(null);
 const account=useAccount();const canManage=!account.enabled||account.user?.is_admin;
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const banks=useQuery({queryKey:['wordbanks'],queryFn:wordApi.banks});
 async function disconnect(){if(account.enabled){await account.logout();return}const response=await fetch('/mobile/logout',{method:'POST'});if(response.ok)location.assign('/mobile/login')}
 return <><PageTitle title="设置" description="让练习更顺手，其余的放在这里。"/>{account.enabled&&<div className="settings-group"><h2>我的账号</h2><div className="account-info"><div><strong>{account.user?.username}</strong><p>{account.user?.is_admin?'AI 次数不限':account.usage?`今日 AI 可用 ${account.usage.remaining} 次`:'公共 AI 额度'}<button className="text-link" onClick={account.refresh}> · 刷新</button></p></div><button className="secondary" onClick={()=>void account.logout().catch(setLogoutError)}>退出登录</button></div><ErrorBox error={logoutError}/><a className="text-link" href="#settings/password">修改密码</a>{account.user?.is_admin&&<a className="text-link" href="#settings/accounts">账号与邀请</a>}</div>}<div className="settings-group"><h2>学习内容</h2><div className="settings-list"><a href="#wordbanks"><strong>词库管理</strong><small>选择预设词库，添加自己的词汇和词组</small></a>
 {system.data?.capabilities?.scene_library_v32&&<a href="#settings/content"><strong>内容管理</strong><small>批量整理表达、调整场景和管理标签</small></a>}
 </div></div>
 {system.data?.capabilities?.learning_groups&&<ParagraphSettings/>}
 {system.data?.capabilities?.review_groups&&<ReviewSettings/>}
 {system.data?.capabilities?.link_review&&<SemanticPreference/>}
 <div className="settings-group"><h2>语音与服务</h2><div className="settings-list"><a href="#diagnostics"><strong>录音与转写验证</strong><small>试录、回听，检查转写是否正常</small></a>{canManage&&<a href="#settings/services"><strong>AI 与语音服务</strong><small>文本 AI：{system.data?.text_ai.configured?'已配置':'未配置'} · 语音：{system.data?.transcription.configured?system.data.transcription.provider==='local'?'本地识别':'云端识别':'未配置'}</small><p className="footnote">管理服务地址、模型与密钥，保存后生效。</p></a>}{!canManage&&<div><strong>公共 AI 服务</strong><small>{system.data?.text_ai.configured?'已就绪，由管理员提供':'尚未配置，请联系管理员'}</small></div>}</div></div><ErrorBox error={system.error||banks.error}/><div className="settings-group"><h2>手机使用</h2><div className="settings-list"><div><strong>添加到主屏幕</strong><small>在 iPhone Safari 打开电脑的 HTTPS 地址，点分享 → 添加到主屏幕。</small><p className="footnote">{system.data?.mobile_network==='server'?'通过个人服务器连接，手机无需与电脑保持同一网络。':system.data?.mobile_network==='tailscale'?'电脑保持开机联网，两端 Tailscale 保持连接，外出也可使用。':'电脑保持开机，并与手机连接同一 Wi-Fi。'}录音时请留在当前页面；锁屏或切换应用会结束录音，并尝试保留已录内容。</p></div>{system.data?.mobile_access&&!account.enabled&&<div><button className="secondary" onClick={()=>void disconnect()}>断开连接</button></div>}</div></div><div className="settings-group"><h2>数据与应用</h2><div className="settings-list"><div><strong>本地数据与备份</strong><small>学习资料保存在运行服务的设备。</small><p className="footnote">{system.data?.mobile_network==='server'?'服务器每天自动备份学习资料。':'备份命令：npm run backup。备份包含数据库和录音文件。'}</p></div><div><strong>有词 · OwnWords</strong><small>把自己的故事，练成自己的英文</small></div></div></div></>;
}
