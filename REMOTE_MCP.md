# Remote MCP — 操作と結果の詳細

接続対象AI自身が方式を判断します。Connection → 対象役割 → AI接続設定 → 新しいAIを接続するから個別設定へ進みます。必要節はAI指定のsection/digestを受渡し欄へ貼ってコピーできます。既存AIは登録済みAIの設定と接続状況 → 対象AI → 既存の接続設定を開く…で同じ登録を再利用します。個別画面では接続方式を選び、Remoteならさらに「利用する通信環境」でTunnel／HTTPSを選びます。正常な保存設定は再利用し、保存・停止・資格更新を繰り返しません。解除は独立した操作です。通常解除は一回の本人確認で資格失効とCore内対象設定の削除を行い、必要な共有HTTPSの一時停止・処理終了待ち・条件付き再開も含みます。外部Serve／provider設定は自動削除しません。失敗時だけ残存設定の整理を続け、停止中だった環境を勝手に起動しません。新しいチャットへの引継ぎは役割直下から行います。表示条件と通信異常と再開時の確認はCONNECT_AI.mdのroles／方式別節／recoveryを参照してください。

HTTPSは本人が「Core起動時のHTTPS状態復元」を有効にした場合、最後の明示起動／停止を次回Core起動で復元します。設定は初期OFFで、Tunnelとは別です。通常終了・設定一時停止は復元意思を消しません。保存URL・port・資格を再利用し、Serve／providerは変更しません。Core再起動後はconnection_checkで新しいsession／expectedを取得し、結果不明のwriteを自動再送しません。受付起動と実AI到達は別の確認です。

Museの初回案内は [日本語ガイド](CONNECT_AI.md) または [英語ガイド](CONNECT_AI.en.md) のHTTPS節を使います。Project名と担当役割を伝え、非公開tailnet内のHTTPSでリモートMCP（Streamable HTTP）に接続します。対象PCのTailscale参加先、ホスト名、Coreの対象URLを照合します。`same` は再利用、`absent` かつ対象が一意なら「Serve コマンドをコピー」で一行を取得します。競合や対象変化があれば中止します。設定後は状態を読み戻し、資格はMuseの「APIキー」などの認証専用欄に入力します。

## 普段の作業

O1はguide/status/list/read→propose→update→save→saved readback。proposeは非永続、updateはworking、saveはsaved checkpointです。Matrixの全交点を一括contentとして扱い、Cell数だけ本人の承認操作を反復しません。local UIと同じ保存物を開いて再開します。草案保存は正式採用ではありません。

O9は本人が採用済Projectを選択し、fresh expectedでcognitionを1回読みます。cognition.currentnessのCURRENTはMatrix定義とAssessmentのbindingが一致する意味です。Outcomeの根拠が現在も有効かはdecisionView.authority.basisの別判定で、CURRENTとREVIEW_REQUIREDは併存できます。Target実物を今調査した証明ではありません。definitionSourceは固定印に置き換えられ、元のパスは表示しません。大きな応答をclientが全量利用できたかは別の確認事項です。

役割に許可されたMatrix改訂、Assessment／Outcome案、Plan、Design、Implementation、Completionの資料作成・独立レビュー・読取りを使えます。tools/listとkmad_read_matrix_guideで現在の入力を確認します。readの9項目expectedと工程別expectedを混ぜず、直前の応答をそのまま渡します。書込み後はresultRefをread/resolveで読み、値・出所・digestを確認します。接続成功を後続工程の完了判定と混同しません。

## 大きな資料と処理結果

通常は一回のtool callです。3MiB要求を超える場合のみkmad_remote_inputで転送します。startはtool名・uploadId・totalBytes・sha256、appendは順序付き最大256KiB decoded base64、executeはcallIdです。auth/remoteを含めず業務arguments JSONを転送し、内側の書込みoperationIdとcallIdを一致させます。受領やsealは業務成功ではありません。stage入力の既存4MiB制限（認証情報を含む）は維持します。一般資料は最大16MiB、転送bufferは最大8件・担当2件、全体128MiB・担当32MiB、未実行bufferは10分です。本人に手動分割を頼みません。

kmad_remote_result status / cancel は元callId。通常は最新kmad_draft_listの平坦なexpectedのみ、固定は元fixedReadのみ。取消は確定分を戻しません。 / Use the original callId. Regular calls require only the fresh flat list expected, fixed reads only the original fixedRead. Cancellation cannot undo a commit.

書込みはremote.callId=operationId。追跡する読取りには先に別のremote.callIdを指定。kmad_operation_readのoperationIdは検索対象。REMOTE_PENDINGは効果未確定。対象と担当を確認し、両入力の混用・欠落やIDの推測を避け、1秒以上空けて照会。30秒で未完了なら保留を報告。固定対象喪失は本人が元Projectを再選択しRef再取得。
For writes use remote.callId=operationId. Preassign a separate remote.callId for tracked reads. The operationId in kmad_operation_read is a lookup key. Pending means unknown effect. Verify project and role. Never mix or omit both inputs or guess the ID. Poll at least 1 s apart, report pending at 30 s. If a fixed target is lost the Operator reselects the original Project for a new Ref.
配信後も本体・全ページを確認。切断・喪失でも再送せず、元operationIdで操作照会。committedのreceiptと結果Refの正本が一致すれば確定、明示not-executedのみ未実行。欠落・矛盾は不明のまま本人へ。Targetはファイル・期待SHA・復旧記録で確認。
Check the result and all pages. After disconnect or loss do not resend. Look up the original operationId. Match the committed receipt to the saved result Ref. Only explicit not-executed proves no execution. Escalate missing or conflicting evidence as unknown. For Target check file, expected SHA and recovery record.

25秒でremote-pending。HTTP切断や後続POSTの取消通知を、旧worker取消と解釈しません。共有受付のservice終了時は未完了workerへ取消を要求しますが、成立済み変更は戻しません。共有HTTPS再起動後は旧serviceの結果保持を引き継がないため、同じcallIdの結果が取得できなければfresh expectedで正本・既存receiptを再読します。結果不明のwriteを無条件再送しません。

memoはprocess内256件、各64KiB、完了後10分です。期限切れ・再起動によるRESULT_UNAVAILABLEは未実行証明ではありません。工程のread(operationId)やresultRefを確認し、不明ならUNKNOWNのまま本人確認へ戻ります。大きな正常writeは小さな確定receiptと参照を返し、本文はread/resolveで取得します。

大きなreadは既存readPage/readViewを優先し、またはremote.page={offset:0}を指定します。後続はviewDigestとnextOffsetを使用します。公開表示は最大256KiB UTF-8断片で、正本のrecordDigest/requestDigestとは別です。host所在を除去した後にページ化し、コードpathはTarget相対です。viewが変わればSTALE_VIEWで停止します。部分応答を全量取得と扱いません。

## 停止・復旧

[共通ガイドの失敗・停止・再開](CONNECT_AI.md#失敗停止再開)を参照してください。

<a id="independent-setup"></a>
<a id="source-setup"></a>
## ソースからの準備

[CONNECT_AI.mdのソースからの準備](CONNECT_AI.md#source-setup)へ移動しました。
