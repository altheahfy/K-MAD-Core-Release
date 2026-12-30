'use strict';
// Distributed with Connection. The matching blocks in CONNECT_AI.md are generated below.
const version = 2;
const verification = {
  ja: '対象AIが tools/list → kmad_connection_check → kmad_draft_list を行い、Project・役割をこの会話の依頼と本人の画面に照合します。',
  en: 'The target AI runs tools/list → kmad_connection_check → kmad_draft_list and compares the Project and role with this conversation and the Operator’s screen.',
};
const desktopRestart = {
  ja: '対象MCPの再接続が使えず旧ブリッジの ROUTE_STALE が続く場合は、Coreに目的のProjectを開いたまま、対象Windowsアプリを Ctrl+Q で通常終了し、起動し直して同じ会話を開きます。×はウィンドウを閉じます。',
  en: 'If the client cannot reconnect just this MCP and the old bridge keeps returning ROUTE_STALE, leave the intended Project open in Core, quit the Windows app with Ctrl+Q, relaunch and reopen the same conversation. × closes the window.',
};
const openAiDesktopSetup = {
  ja: '同じCodexホストで同じCore設置先を使う場合、CodexとChatGPT Workはstdio設定を共用。既存設定を確認し、未設定のときだけ一度登録。Coreの担当と資格は対象AIごとに照合。',
  en: 'Codex and ChatGPT Work share the stdio entry on the same Codex host for the same Core installation. Reuse a matching entry or register it once if absent. Verify each AI’s own Core role and credential.',
};
const services = [
  {provider:'OpenAI', service:'ChatGPT', client:'Work / Windows', transport:'local', observation:null,
    prerequisite:openAiDesktopSetup,
    recovery:desktopRestart},
  {provider:'OpenAI', service:'Codex', client:'Desktop / Windows', transport:'local', observation:null,
    prerequisite:openAiDesktopSetup,
    recovery:desktopRestart},
  {provider:'Anthropic', service:'Claude Code', client:'本人が普段使う形態 / Usual client', transport:'local', observation:null,
    prerequisite:{ja:'普段の画面でstdio対応を確認。対話CLIを代替にする場合は本人と合意。',en:'Verify stdio in the usual client. Agree with the Operator before using the interactive CLI as a substitute.'},
    recovery:{ja:'実際のクライアントで対象MCPだけを更新。対話CLIで利用できる場合は対象MCPの Reconnect。',en:'Use the actual client’s refresh for this MCP. On interactive CLI, use Reconnect for the selected MCP when offered.'}},
  {provider:null, service:'Muse', client:'Custom Connector', transport:'https', observation:null,
    prerequisite:{ja:'非公開tailnet HTTPSへの到達とproviderの秘密欄を確認。',en:'Verify private tailnet HTTPS access and the provider’s secret field.'},
    recovery:{ja:'保存済みURL、共有HTTPS、Serveの順に照合し、対象AIで応答を確認。',en:'Check the saved URL, shared HTTPS and the Serve target, then verify the response in the target client.'}},
  {provider:null, service:'Tunnel対応AI / Tunnel-capable AI', client:'Remote MCP', transport:'tunnel', observation:null,
    prerequisite:{ja:'既存の専用Tunnelが対象AIで使えることを確認。',en:'Verify the target AI can use the dedicated Tunnel.'},
    recovery:{ja:'Tunnelの待機・再接続を確認し、対象AIでRemote MCPの応答を確認。',en:'Check Tunnel readiness and reconnection, then verify the Remote MCP response in the target client.'}},
];
const states = {
  setup:{ja:'設定済み。本人が対象AIの設定を確認。',en:'Configured. The Operator checks the target client’s setup.'},
  accepted:{ja:'受付済み。対象AIがツールの一覧を取得する。',en:'Accepted. The target AI obtains the tool list.'},
  reached:{ja:'到達済み。対象AIが認証付きでProject・役割を照合する。',en:'Reached. The target AI verifies the Project and role with authorization.'},
  verified:{ja:'確認時点で役割を照合済み。現在オンラインかは未確認。作業前に対象AIが再照合する。',en:'Role verified at the observed time. Current connectivity is unknown. The target AI checks again before work.'},
  noProject:{ja:'確認時点でProject未選択。本人が目的のProjectを開き、対象AIが再照合する。',en:'No Project was selected at check time. The Operator opens the intended Project and the target AI checks again.'},
  unconfirmed:{ja:'実応答未確認。対象AIが利用可能な方式と現在の状態を確認する。',en:'Live response unverified. The target AI checks available transport and current state.'},
};
const transportLabels = {local:'stdio', https:'HTTPS', tunnel:'Tunnel'};
const evidence = {ja:'改善後の実機観測は未確認', en:'Post-change client observation pending'};
function observationText(row,language) {
  const observation=row.observation;
  return observation ? [observation.date,observation.clientVersion,observation.scope[language]].join(' / ') : evidence[language];
}

function guideBlocks() {
  return {
    'connection-support': [
      '### 利用形態と確認の目印 / Client forms and verification',
      '対応表 v'+version+' / Support table v'+version,
      ...services.map(row => '- '+[row.provider,row.service,row.client,transportLabels[row.transport]].filter(Boolean).join(' / ')+'。'+row.prerequisite.ja+' '+observationText(row,'ja')+'。 / '+row.prerequisite.en+' '+observationText(row,'en')+'.'),
      ...Object.values(states).map(state => '- '+state.ja+' / '+state.en),
      verification.ja+' '+verification.en,
    ].join('\n'),
    'connection-recovery': [
      '### 利用形態別の復旧 / Recovery by client',
      '- ChatGPT Work / Codex Windows。'+desktopRestart.ja+' / '+desktopRestart.en,
      ...services.slice(2).map(row => '- '+row.service+'。'+row.recovery.ja+' / '+row.recovery.en),
      verification.ja+' '+verification.en,
    ].join('\n'),
  };
}

function generatedGuide(source) {
  for (const [id, content] of Object.entries(guideBlocks())) {
    const start = '<!-- generated:'+id+':start -->';
    const end = '<!-- generated:'+id+':end -->';
    const first = source.indexOf(start);
    const last = source.indexOf(end);
    if (first < 0 || last < first) throw Error('Missing guide block '+id);
    source = source.slice(0,first+start.length)+'\n'+content+'\n'+source.slice(last);
  }
  return source;
}

if (require.main === module) {
  const fs = require('node:fs');
  const path = require('node:path').resolve(__dirname,'../../CONNECT_AI.md');
  const source = fs.readFileSync(path,'utf8');
  const normalized = source.replaceAll('\r\n','\n');
  const updated = generatedGuide(normalized);
  if (process.argv[2] === '--write-guide') fs.writeFileSync(path, source.includes('\r\n') ? updated.replaceAll('\n','\r\n') : updated);
  else if (normalized !== updated) throw Error('Refresh CONNECT_AI.md with node electron-matrix-viewer/lib/connection-support.cjs --write-guide');
}
module.exports = {version, verification, services, states, transportLabels, observationText, generatedGuide};
