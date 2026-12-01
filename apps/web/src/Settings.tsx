import {useQuery} from '@tanstack/react-query';
import {api} from './api';
import {wordApi} from './word-api';
import {PageTitle,ErrorBox} from './UI';
export function Settings(){
 const system=useQuery({queryKey:['system'],queryFn:api.system});
 const banks=useQuery({queryKey:['wordbanks'],queryFn:wordApi.banks});
 return <><PageTitle title="设置" description="让练习更顺手，其余的放在这里。"/><div className="settings-group"><h2>学习内容</h2><div className="settings-list"><a href="#settings/wordbanks"><strong>词库管理</strong><small>选择预设词库，添加自己的词汇和词组</small></a></div></div>
 <div className="settings-group"><h2>语音与服务</h2><div className="settings-list"><a href="#diagnostics"><strong>录音与转写验证</strong><small>试录、回听，检查转写是否正常</small></a><div><strong>AI 与语音服务</strong><small>文本 AI：{system.data?.text_ai.configured?'已配置':'未配置'} · 语音：{system.data?.transcription.configured?system.data.transcription.provider==='local'?'本地识别':'云端识别':'未配置'}</small><p className="footnote">服务配置保存在电脑上的 .env 文件，修改后重启应用生效。此页不显示密钥。</p></div></div></div><ErrorBox error={system.error||banks.error}/><div className="settings-group"><h2>数据与应用</h2><div className="settings-list"><div><strong>本地数据与备份</strong><small>学习资料保存在运行服务的电脑。</small><p className="footnote">备份命令：npm run backup。备份包含数据库和录音文件。</p></div><div><strong>有词 · OwnWords</strong><small>把自己的故事，练成自己的英文</small></div></div></div></>;
}
